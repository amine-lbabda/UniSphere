"""Outils de reconnaissance faciale (comparaison des signatures de 128 valeurs)."""

import json
import math

from django.conf import settings

DESCRIPTOR_SIZE = 128
SAME_FACE_MAX_DISTANCE = 0.6  # distance max d'une capture au visage moyen
MIN_GOOD_SAMPLES = 3


def threshold():
    return getattr(settings, "FACE_MATCH_THRESHOLD", 0.5)


def parse_descriptor(raw):
    """Valide un vecteur de 128 nombres finis ; renvoie une liste de float ou None."""
    if not isinstance(raw, list) or len(raw) != DESCRIPTOR_SIZE:
        return None
    try:
        vec = [float(x) for x in raw]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) and -2 < x < 2 for x in vec):
        return None
    return vec


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def mean(vectors):
    return [sum(col) / len(vectors) for col in zip(*vectors)]


class FaceError(ValueError):
    pass


def build_enrollment(raw_descriptors, exclude_user=None):
    """
    Transforme 3 captures en une signature moyenne.
    Lève FaceError si les captures sont invalides, incohérentes,
    ou si ce visage est déjà associé à un autre compte.
    """
    if isinstance(raw_descriptors, str):
        try:
            raw_descriptors = json.loads(raw_descriptors or "[]")
        except json.JSONDecodeError:
            raw_descriptors = []
    samples = [parse_descriptor(d) for d in (raw_descriptors or [])][:10]
    samples = [s for s in samples if s]
    if len(samples) < MIN_GOOD_SAMPLES:
        raise FaceError("Trois captures valides de votre visage sont nécessaires.")

    # Robuste : la référence est la capture « la plus typique » (médoïde,
    # la plus proche de toutes les autres). Les captures ratées (flou,
    # mauvais cadrage…) sont écartées au lieu de tout refuser.
    medoid = min(samples, key=lambda a: sum(distance(a, b) for b in samples))
    good = [s for s in samples if distance(s, medoid) <= SAME_FACE_MAX_DISTANCE]
    if len(good) < MIN_GOOD_SAMPLES:
        raise FaceError(
            "Captures trop différentes. Restez immobile, de face, seul(e) dans le cadre, "
            "avec la lumière devant vous (pas derrière), puis recommencez."
        )
    samples = good
    signature = mean(samples)

    from .models import UserProfile

    others = UserProfile.objects.exclude(face_descriptor=None)
    if exclude_user is not None:
        others = others.exclude(user=exclude_user)
    for other in others.only("face_descriptor"):
        if distance(signature, other.face_descriptor) <= threshold():
            raise FaceError("Ce visage est déjà associé à un autre compte UniSphere.")
    return signature
