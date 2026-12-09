"""
Recommandations personnalisées de l'étudiant (Digital Student Desk).

Moteur à règles explicables : chaque conseil part d'une donnée réellement
enregistrée pour cet étudiant, dans les modules de SA classe (tentatives de
quiz, documents ouverts, rendus, prérequis) et dit pourquoi il est proposé.
Sans activité ni contenu publié, la liste est vide : rien n'est inventé.

Ordre de priorité :
  1. quiz échoué            → retravailler le chapitre + s'entraîner (IA) ;
  2. prérequis insuffisant  → consolider le module requis ;
  3. module presque terminé → finir pour obtenir le certificat ;
  4. module en cours        → document suivant dans l'ordre du cours ;
  5. quiz pas encore tenté  → après lecture du chapitre ;
  6. module jamais ouvert   → commencer par le premier document.
"""
from django.urls import reverse


def _chapter_url(course, chapter):
    base = reverse("courses:front_detail", args=[course.slug])
    return f"{base}#chapter-{chapter.pk}" if chapter else base


def _resource_url(resource):
    return reverse("courses:student_resource_open", args=[resource.pk])


def personal_recommendations(user, course_cards, limit=6):
    """
    course_cards : [{"course": Course, "progress": dict}] comme au tableau de bord.
    Retourne (recommandations, profil) ; profil = points forts / à renforcer.
    """
    from .models import QuizAttempt
    from .smart_features import prerequisites_status
    from .views import _student_visible_resources

    profile = getattr(user, "profile", None)
    program = getattr(profile, "academic_level", "")
    recs = []
    seen_keys = set()

    def add(key, **item):
        if key in seen_keys:
            return
        seen_keys.add(key)
        recs.append(item)

    course_scores = []
    for card in course_cards:
        course, prog = card["course"], card["progress"]
        quizzes = [q for q in course.quizzes.all() if q.is_published and not q.is_practice]
        best = {}
        for a in QuizAttempt.objects.filter(student=user, quiz__in=quizzes).order_by("-score"):
            best.setdefault(a.quiz_id, a)
        if best:
            course_scores.append((course, round(sum(a.score for a in best.values()) / len(best))))

        # 1. Quiz échoués : on renvoie au chapitre du quiz.
        for quiz in quizzes:
            attempt = best.get(quiz.pk)
            if attempt and not attempt.passed:
                add(
                    f"fail-{quiz.pk}", priority=1, kind="retry", icon="result", tone="danger",
                    title=f"Retravailler « {quiz.chapter.title if quiz.chapter else quiz.title} »",
                    reason=(f"Meilleur score {round(attempt.score)} % au quiz « {quiz.title} » "
                            f"(seuil {quiz.passing_score} %)."),
                    course=course, url=_chapter_url(course, quiz.chapter), cta="Revoir le chapitre",
                    practice_url=reverse("courses:student_generate_practice_quiz", args=[course.slug]),
                    practice_chapter=quiz.chapter.pk if quiz.chapter else "",
                    retry_url=reverse("courses:front_quiz_take", args=[quiz.pk]),
                )

        # 2. Prérequis insuffisants.
        status = prerequisites_status(user, course)
        for req in status.get("missing", []):
            add(
                f"prereq-{course.pk}-{req.pk}", priority=2, kind="prereq", icon="milestone", tone="warning",
                title=f"Consolider {req.code} avant {course.code}",
                reason=f"« {req.title} » est un prérequis de « {course.title} » et vos évaluations y sont sous 60 %.",
                course=req, url=reverse("courses:front_detail", args=[req.slug]), cta="Ouvrir le prérequis",
            )

        if not prog.get("measurable"):
            continue
        percent = prog["percent"]
        remaining = prog["items_total"] - prog["items_done"]
        resources = _student_visible_resources(course, program)
        opened = prog.get("opened_ids", set())
        next_resource = next((r for r in resources if r.pk not in opened), None)

        # 3. Presque terminé.
        if 70 <= percent < 100:
            add(
                f"finish-{course.pk}", priority=3, kind="finish", icon="certificate", tone="success",
                title=f"Terminer {course.code} — plus que {remaining} élément{'s' if remaining > 1 else ''}",
                reason=f"Vous êtes à {percent} % : finissez le module pour débloquer le certificat.",
                course=course,
                url=_resource_url(next_resource) if next_resource else reverse("courses:front_detail", args=[course.slug]),
                cta="Continuer",
            )
        # 4. En cours : document suivant dans l'ordre pédagogique.
        elif 0 < percent < 70 and next_resource:
            chapter = next_resource.chapter
            add(
                f"next-{course.pk}", priority=4, kind="next", icon="document", tone="info",
                title=f"Lire « {next_resource.title} »",
                reason=(f"Document suivant de {course.code}"
                        f"{' · ' + chapter.title if chapter else ''} — vous êtes à {percent} %."),
                course=course, url=_resource_url(next_resource), cta="Ouvrir",
            )
        # 6. Jamais commencé.
        elif percent == 0 and next_resource:
            add(
                f"start-{course.pk}", priority=6, kind="start", icon="book", tone="neutral",
                title=f"Commencer {course.code}",
                reason=f"Aucun document ouvert dans « {course.title} » ; premier document : « {next_resource.title} ».",
                course=course, url=_resource_url(next_resource), cta="Commencer",
            )

        # 5. Quiz jamais tenté dont le chapitre a été lu.
        for quiz in quizzes:
            if quiz.pk in best:
                continue
            chap_res = [r.pk for r in resources if quiz.chapter_id and r.chapter_id == quiz.chapter_id]
            if chap_res and all(pk in opened for pk in chap_res):
                add(
                    f"quiz-{quiz.pk}", priority=5, kind="quiz", icon="quiz", tone="violet",
                    title=f"Passer le quiz « {quiz.title} »",
                    reason=f"Vous avez lu tout le chapitre « {quiz.chapter.title} » : vérifiez vos acquis.",
                    course=course, url=reverse("courses:front_quiz_take", args=[quiz.pk]), cta="Commencer le quiz",
                )

    recs.sort(key=lambda r: r["priority"])

    course_scores.sort(key=lambda x: x[1], reverse=True)
    learner = {
        "strong": [c for c in course_scores if c[1] >= 75][:2],
        "weak": [c for c in reversed(course_scores) if c[1] < 60][:2],
        "assessed": len(course_scores),
    }
    return recs[:limit], learner
