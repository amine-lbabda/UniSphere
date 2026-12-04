"""
Page module « livre académique » : chapitres dans l'ordre pédagogique, chaque
élément (document, quiz, série) avec son état réel pour l'étudiant, et
l'élément suivant à faire. Utilisé par la page module et l'aperçu enseignant.
"""

import re

from django.urls import reverse
from django.utils import timezone

from .models import Certificate, ExerciseSubmission


_VIDEO_EXT = {"mp4", "webm", "ogg", "ogv", "m4v", "mov"}
_IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp", "svg"}
_YOUTUBE = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/)|youtu\.be/)([\w-]{11})")
_VIMEO = re.compile(r"vimeo\.com/(?:video/)?(\d+)")


def _ext(name):
    name = (name or "").split("?", 1)[0].lower()
    return name.rsplit(".", 1)[-1] if "." in name.rsplit("/", 1)[-1] else ""


def resource_viewer(r):
    """
    Comment lire la ressource dans la page module, sans changer de page.
    kind : youtube · vimeo · video · pdf · image · none (format non lisible
    par le navigateur : pptx, docx, page web… → ouverture dans un onglet).
    """
    if r.file:
        ext = _ext(r.file.name)
        src = reverse("courses:resource_file", args=[r.pk])
        if ext == "pdf":
            return {"kind": "pdf", "src": src, "ext": ext}
        if ext in _VIDEO_EXT:
            return {"kind": "video", "src": src, "ext": ext}
        if ext in _IMAGE_EXT:
            return {"kind": "image", "src": src, "ext": ext}
        return {"kind": "none", "src": "", "ext": ext}
    url = r.url or ""
    m = _YOUTUBE.search(url)
    if m:
        return {"kind": "youtube", "src": f"https://www.youtube-nocookie.com/embed/{m.group(1)}", "ext": ""}
    m = _VIMEO.search(url)
    if m:
        return {"kind": "vimeo", "src": f"https://player.vimeo.com/video/{m.group(1)}", "ext": ""}
    ext = _ext(url)
    if ext == "pdf":
        return {"kind": "pdf", "src": url, "ext": ext, "remote": True}
    if ext in _VIDEO_EXT:
        return {"kind": "video", "src": url, "ext": ext}
    if ext in _IMAGE_EXT:
        return {"kind": "image", "src": url, "ext": ext}
    return {"kind": "none", "src": "", "ext": ext}


def _resource_item(r, opened_ids, track):
    if track:
        url = reverse("courses:student_resource_open", args=[r.pk])
    else:
        url = r.file.url if r.file else r.url
    return {
        "kind": "resource", "obj": r, "url": url, "external": True,
        "done": r.pk in opened_ids,
        "label": r.title,
        "viewer": resource_viewer(r),
        "seen_url": reverse("courses:student_resource_seen", args=[r.pk]) if track else "",
    }


def _quiz_item(q, attempt, track):
    passed = bool(attempt and attempt.passed)
    if passed:
        status, tone = f"Réussi · {attempt.score:.0f} %", "done"
    elif attempt:
        status, tone = f"À retravailler · {attempt.score:.0f} %", "warn"
    else:
        status, tone = "À faire", "todo"
    return {
        "kind": "quiz", "obj": q, "done": passed, "attempt": attempt,
        "status": status, "tone": tone, "label": q.title,
        "url": reverse("courses:front_quiz_take", args=[q.pk]) if track else "",
        "overdue": bool(q.due_date and q.due_date < timezone.now() and not passed),
    }


def _series_item(s, submission, track):
    st = submission.status if submission else None
    done = st in (ExerciseSubmission.Status.SUBMITTED, ExerciseSubmission.Status.GRADED)
    if st == ExerciseSubmission.Status.GRADED and submission.score is not None:
        status, tone = f"Corrigée · {submission.score:g}/{s.max_score}", "done"
    elif done:
        status, tone = "Rendue", "done"
    elif st == ExerciseSubmission.Status.RETURNED:
        status, tone = "À retravailler", "warn"
    elif st == ExerciseSubmission.Status.DRAFT:
        status, tone = "Brouillon", "todo"
    else:
        status, tone = "À rendre", "todo"
    return {
        "kind": "series", "obj": s, "done": done, "submission": submission,
        "status": status, "tone": tone, "label": s.title,
        "url": reverse("courses:student_series_detail", args=[s.pk]) if track else "",
        "overdue": bool(s.due_date and s.due_date < timezone.now() and not done),
    }


def build_module_book(course, user, *, resources, quizzes, series, latest_attempts,
                      submissions, opened_ids, track):
    """
    resources / quizzes / series : déjà filtrés pour ce que voit l'étudiant.
    track : True pour un étudiant (liens suivis, états), False pour l'aperçu.
    """
    chapters = list(course.chapters.order_by("order", "id"))
    known = {c.pk for c in chapters}
    by_ch = {c.pk: [] for c in chapters}
    loose = []

    def place(chapter_id, item):
        (by_ch[chapter_id] if chapter_id in known else loose).append(item)

    for r in resources:
        place(r.chapter_id, _resource_item(r, opened_ids, track))
    for q in quizzes:
        place(q.chapter_id, _quiz_item(q, latest_attempts.get(q.pk), track))
    for s in series:
        place(s.chapter_id, _series_item(s, submissions.get(s.pk), track))

    # Dans un chapitre : documents d'abord, puis quiz, puis séries (étudier, puis valider)
    order = {"resource": 0, "quiz": 1, "series": 2}
    level = getattr(getattr(user, "profile", None), "academic_level", "") or course.level
    blocks = []
    for index, ch in enumerate(chapters, start=1):
        items = sorted(by_ch[ch.pk], key=lambda i: order[i["kind"]])
        done = sum(1 for i in items if i["done"])
        if not items:
            state = "empty"
        elif done == len(items):
            state = "done"
        elif done:
            state = "current"
        else:
            state = "todo"
        blocks.append({
            "index": index, "chapter": ch, "title": ch.title,
            "summary": ch.summary_for_level(level) or ch.summary,
            "items": items, "done": done, "total": len(items), "state": state,
        })
    if loose:
        items = sorted(loose, key=lambda i: order[i["kind"]])
        done = sum(1 for i in items if i["done"])
        blocks.append({
            "index": None, "chapter": None, "title": "Autres contenus du module", "summary": "",
            "items": items, "done": done, "total": len(items),
            "state": "done" if done == len(items) else ("current" if done else "todo"),
        })

    # Un chapitre « en cours » à la fois : le premier non terminé
    first_open = next((b for b in blocks if b["state"] in ("todo", "current")), None)
    if first_open and first_open["state"] == "todo" and track:
        first_open["state"] = "current"

    next_item = None
    if track:
        for b in blocks:
            nxt = next((i for i in b["items"] if not i["done"]), None)
            if nxt:
                next_item = {**nxt, "chapter_title": b["title"]}
                break

    certificate = None
    if track and user and user.is_authenticated:
        certificate = Certificate.objects.filter(student=user, course=course).first()

    upcoming = sorted(
        [i for b in blocks for i in b["items"]
         if i["kind"] in ("quiz", "series") and not i["done"]
         and i["obj"].due_date and i["obj"].due_date >= timezone.now()],
        key=lambda i: i["obj"].due_date,
    )
    return {
        "chapters": blocks,
        "next_item": next_item,
        "certificate": certificate,
        "upcoming": upcoming,
        "has_content": any(b["items"] for b in blocks),
    }
