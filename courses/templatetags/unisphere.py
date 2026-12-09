"""
Tags du design system UniSphere.

    {% load unisphere %}
    {% icon "book" %}                         icône décorative
    {% icon "bell" label="Notifications" %}   icône porteuse de sens
    {{ course.code|subject_family }}           motif de couverture du livre
    {{ course|dept_slot }}                     couleur du dos (0–3)
    {{ r.resource_type|resource_icon }}        glyphe du document
    {{ r.resource_type|resource_verb }}        verbe d'action (Ouvrir, Regarder…)
    {{ n.kind|note_icon }}                     icône de la note
"""

import re

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

from ..programs import DEPARTMENT_SLUGS

register = template.Library()


@register.simple_tag
def icon(name, label="", css=""):
    href = f"{static('img/icons.svg')}#{name}"
    classes = f"us-ico {css}".strip()
    if label:
        return format_html(
            '<svg class="{}" role="img" aria-label="{}" focusable="false"><use href="{}"></use></svg>',
            classes, label, href,
        )
    return format_html(
        '<svg class="{}" aria-hidden="true" focusable="false"><use href="{}"></use></svg>',
        classes, href,
    )


# Préfixe du code module → famille visuelle de la couverture.
# Règle fixe et déterministe : aucune donnée inventée.
_FAMILIES = [
    (("IA",), "neural"),
    (("INF", "DAS", "SYS", "SSA", "FIN", "ALG", "PRJ", "PFE"), "grid"),
    (("MAT", "ACT"), "formula"),
    (("EM", "MEC", "AIR", "OGI"), "mechanic"),
    (("GC",), "structure"),
]


@register.filter
def subject_family(code):
    letters = re.match(r"[A-Za-z]+", code or "")
    prefix = letters.group(0).upper() if letters else ""
    for prefixes, family in _FAMILIES:
        if prefix.startswith(prefixes):
            return family
    return "plain"


@register.filter
def dept_slot(course):
    """Position fixe du département (palette catégorielle validée)."""
    slug = getattr(getattr(course, "category", None), "slug", "") or ""
    return DEPARTMENT_SLUGS.index(slug) if slug in DEPARTMENT_SLUGS else 0


_RESOURCE_ICONS = {
    "pdf": "pdf",
    "video": "video",
    "link": "link",
    "document": "document",
    "presentation": "presentation",
    "exercise": "exercise",
}
_RESOURCE_VERBS = {"video": "Regarder", "pdf": "Lire", "presentation": "Voir"}


@register.filter
def resource_icon(resource_type):
    return _RESOURCE_ICONS.get(resource_type or "", "document")


@register.filter
def resource_verb(resource_type):
    return _RESOURCE_VERBS.get(resource_type or "", "Ouvrir")


_NOTE_ICONS = {
    "module": "module",
    "resource": "document",
    "quiz": "quiz",
    "exercise": "exercise",
    "deadline": "deadline",
    "result": "result",
    "milestone": "milestone",
    "announcement": "announcement",
    "message": "chat",
}


@register.filter
def note_icon(kind):
    return _NOTE_ICONS.get(kind or "", "info")


@register.filter
def seconds_clock(value):
    """82 → « 1:22 » (durée d’un message vocal)."""
    try:
        total = int(value)
    except (TypeError, ValueError):
        return "—"
    return f"{total // 60}:{total % 60:02d}"


_FILE_ICONS = {
    "pdf": "pdf", "ppt": "presentation", "pptx": "presentation", "odp": "presentation", "key": "presentation",
    "mp4": "video", "mov": "video", "webm": "video",
    "py": "exercise", "ipynb": "exercise", "java": "exercise", "c": "exercise", "cpp": "exercise", "sql": "exercise",
}


@register.filter
def file_icon(ext):
    return _FILE_ICONS.get((ext or "").lower(), "document")


@register.simple_tag
def llm_ready():
    """Vrai si un modèle de langage est configuré (clé présente) — jamais la clé elle-même."""
    from courses.llm import llm_configured

    return llm_configured()


@register.inclusion_tag("partials/overview/band.html", takes_context=True)
def overview(context, space):
    """Bande « vue d'ensemble » commune, en haut des tableaux de bord : {% overview "student" %}."""
    from ..overview import build_overview

    request = context.get("request")
    user = getattr(request, "user", None)
    return {"ov": build_overview(user, space) if user is not None else None}


@register.filter
def ai_markdown(text):
    """Réponse du tuteur IA (Markdown) → HTML sûr."""
    from ..ai_markdown import render_markdown

    return render_markdown(text)


@register.filter
def monogram(value):
    """Deux lettres pour un objet visuel : « Club Robotique » -> « CR »."""
    words = [w for w in str(value or "").replace("-", " ").split() if w[:1].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()
