"""
« Mes collègues » : les étudiants de la même classe, assis dans une salle 3D.

Règles :
- uniquement la classe de l'étudiant (même niveau), comptes actifs ;
- un étudiant qui a choisi d'être invisible (préférence « matching_visible ») n'apparaît pas ;
- aucune note ni progression d'un camarade n'est montrée : seulement son profil
  public (nom, photo, compétences, centres d'intérêt) et les modules en commun,
  pour savoir avec qui échanger cours et ressources.
"""
from django.contrib.auth import get_user_model

from .models import Enrollment, StudyPair, UserPreferences, UserProfile
from .programs import PROGRAM_LABELS


def _initials(user):
    first = (user.first_name or user.username or "?")[:1]
    last = (user.last_name or "")[:1]
    return (first + last).upper()


def classmates_room(student):
    profile = getattr(student, "profile", None)
    level = getattr(profile, "academic_level", "") or ""
    User = get_user_model()
    peers = list(
        User.objects.filter(
            is_active=True,
            profile__role=UserProfile.Role.STUDENT,
            profile__academic_level=level,
        )
        .exclude(pk=student.pk)
        .exclude(preferences__matching_visible=False)
        .select_related("profile")
        .order_by("last_name", "first_name", "username")
    ) if level else []

    my_courses = dict(
        Enrollment.objects.filter(student=student).values_list("course_id", "course__code")
    )
    shared = {}
    for uid, cid in Enrollment.objects.filter(
        student__in=peers, course_id__in=my_courses
    ).values_list("student_id", "course_id"):
        shared.setdefault(uid, []).append(my_courses[cid])

    pairs = {}
    for pair in StudyPair.for_user(student).filter(
        status__in=[StudyPair.Status.PENDING, StudyPair.Status.ACCEPTED]
    ):
        pairs[pair.partner_of(student).pk] = pair
    closed = set(
        UserPreferences.objects.filter(user__in=peers, accept_pair_invites=False)
        .values_list("user_id", flat=True)
    )

    seats = []
    for peer in peers:
        p = peer.profile
        photo = getattr(p, "photo", None)
        common = sorted(shared.get(peer.pk, []))
        seats.append({
            "pk": peer.pk,
            "user": peer,
            "name": peer.get_full_name() or peer.username,
            "initials": _initials(peer),
            "photo_url": photo.url if photo else "",
            "skills": p.skill_list[:6],
            "interests": p.interest_list[:6],
            "common": common,
            "books": range(min(len(common), 8)),
            "pair": pairs.get(peer.pk),
            "accepts_pair": peer.pk not in closed,
        })
    return {
        "code": level,
        "label": PROGRAM_LABELS.get(level, level),
        "students": seats,
        "my_course_count": len(my_courses),
        "pair_count": sum(1 for s in seats if s["pair"]),
    }
