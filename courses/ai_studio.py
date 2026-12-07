"""
Atelier IA — métier « Cours et ressources » :

* Tuteur IA : répond à n'importe quelle question de cours, à partir d'un texte,
  d'une capture (énoncé, exercice) ou d'un PDF (série, TD) ; trois modes
  pédagogiques (expliquer, résoudre pas à pas, guider par indices).
* Résumés : à partir d'un chapitre (ressources du chapitre, y compris le texte
  des PDF déposés) ou d'un fichier importé ; un même contenu structuré est
  ensuite affiché en carte mentale, fiche de révision, points clés ou PDF.

Sans clé LLM, rien n'est inventé : le tuteur le dit, et le résumé est
« extractif » (phrases réellement présentes dans la source).
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

from django.utils import timezone

from . import llm
from .ai_files import extract_pdf_text, fit_text

TUTOR_HOURLY_LIMIT = 40
SOURCE_LIMIT = 14000  # caractères envoyés au modèle (quotas gratuits)

# ─── Périmètre : ce que l'utilisateur peut utiliser ─────────────────────


def courses_for(user):
    from .models import Course, UserProfile
    from .roles import user_is_admin, user_is_teacher

    if user_is_admin(user):
        return Course.objects.all()
    if user_is_teacher(user):
        return Course.objects.filter(instructor=user)
    level = getattr(UserProfile.objects.filter(user=user).first(), "academic_level", "")
    return Course.objects.filter(
        enrollments__student=user, status=Course.Status.PUBLISHED, is_visible=True, level=level
    ).distinct()


def chapters_for(user):
    from .models import CourseChapter

    return CourseChapter.objects.filter(course__in=courses_for(user)).select_related("course").order_by(
        "course__code", "order", "id"
    )


# ─── Tuteur ─────────────────────────────────────────────────────────────

TUTOR_BASE = (
    "Tu es le tuteur IA d’UniSphere, une plateforme universitaire d’ingénierie (informatique, "
    "électromécanique, génie civil, mathématiques). Tu réponds en français, niveau licence/ingénieur, "
    "de façon exacte, structurée et bienveillante. Utilise du Markdown (titres courts, listes, "
    "blocs de code). Écris les formules en LaTeX entre $…$ (en ligne) ou $$…$$ (bloc). "
    "Si une pièce jointe est fournie (capture d’énoncé, PDF de série), appuie-toi d’abord dessus "
    "et cite le numéro de l’exercice traité. Si la question est ambiguë ou si l’énoncé est "
    "illisible, dis précisément ce qui manque. Ne prétends jamais avoir vu un contenu absent."
)

TUTOR_MODES = {
    "explain": (
        "Mode EXPLIQUER : explique la notion avec une intuition, une définition précise, "
        "un exemple travaillé court et les erreurs fréquentes."
    ),
    "solve": (
        "Mode RÉSOUDRE PAS À PAS : donne une solution complète, numérotée étape par étape, "
        "en justifiant chaque étape ; termine par le résultat final mis en évidence et une "
        "vérification rapide."
    ),
    "hint": (
        "Mode ME GUIDER : NE DONNE PAS la solution complète. Donne 2 à 4 indices progressifs, "
        "pose une question qui fait avancer l’étudiant, et indique quelle notion du cours revoir. "
        "Si l’étudiant propose une réponse, corrige-la sans tout refaire."
    ),
}


def tutor_quota_left(user) -> int:
    from .models import AiMessage

    since = timezone.now() - timedelta(hours=1)
    used = AiMessage.objects.filter(
        conversation__user=user, role=AiMessage.Role.USER, created_at__gte=since
    ).count()
    return max(0, TUTOR_HOURLY_LIMIT - used)


def _system_prompt(conversation, level_label: str) -> str:
    parts = [TUTOR_BASE, TUTOR_MODES.get(conversation.mode, TUTOR_MODES["explain"])]
    if level_label:
        parts.append(f"Niveau de l’utilisateur : {level_label}.")
    if conversation.course_id:
        ctx = llm.build_content_context(conversation.course, max_chars=5000)
        parts.append(
            "Module de référence (privilégie ses notions et son vocabulaire, sans t’y limiter "
            f"si la question le dépasse) :\n{ctx}"
        )
    return "\n\n".join(parts)


def _message_text(msg) -> str:
    text = msg.content or ""
    if msg.attachment_kind in ("pdf", "text") and msg.extracted_text:
        excerpt, cut = fit_text(msg.extracted_text, 9000)
        note = " (extraits)" if cut else ""
        text = f"{text}\n\n--- Contenu du fichier « {msg.attachment_name} »{note} ---\n{excerpt}"
    elif msg.attachment_kind == "image" and msg.role == "user" and not text:
        text = "Voici une capture : aide-moi avec cet énoncé."
    return text.strip()


def tutor_reply(conversation, new_message, *, image_url: str = "", level_label: str = "") -> tuple[str, str]:
    """
    Produit la réponse au dernier message. Renvoie (texte Markdown, moteur).
    moteur : llm | vision | offline | error.
    """
    if not llm.llm_configured():
        return _offline_reply(conversation, new_message), "offline"

    history = list(conversation.messages.exclude(pk=new_message.pk).order_by("-created_at", "-id")[:8])[::-1]
    messages = [{"role": "system", "content": _system_prompt(conversation, level_label)}]
    for m in history:
        content = _message_text(m)
        if m.attachment_kind == "image" and m.role == "user":
            content = f"[capture « {m.attachment_name} » envoyée plus tôt]\n{content}"
        if content:
            messages.append({"role": m.role, "content": content[:6000]})

    current = _message_text(new_message)
    if image_url:
        messages.append({"role": "user", "content": [
            {"type": "text", "text": current},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]})
        text = llm.chat_messages(messages, temperature=0.25, model=llm.vision_model())
        if text:
            return text, "vision"
        return (
            "Je n’ai pas pu lire cette capture avec le modèle d’IA configuré "
            f"({llm.vision_model()}). Envoyez l’énoncé en PDF ou recopiez-le en texte, "
            "et je vous aide tout de suite.",
            "error",
        )
    messages.append({"role": "user", "content": current})
    text = llm.chat_messages(messages, temperature=0.3)
    if text:
        return text, "llm"
    return (
        "Le service d’IA n’a pas répondu (quota atteint ou réseau). Réessayez dans un instant.",
        "error",
    )


def _offline_reply(conversation, new_message) -> str:
    lines = [
        "**Le tuteur IA n’est pas encore activé sur ce serveur** : aucune clé `OPENAI_API_KEY` "
        "n’est configurée (voir `.env.example` — Groq est gratuit).",
    ]
    if new_message.attachment_kind in ("pdf", "text"):
        if new_message.extracted_text:
            n = len(new_message.extracted_text.split())
            lines.append(f"Le fichier « {new_message.attachment_name} » a bien été lu ({n} mots).")
        else:
            lines.append(
                f"Le fichier « {new_message.attachment_name} » ne contient pas de texte lisible "
                "(PDF scanné ?) : une capture sera lue par le modèle multimodal une fois l’IA activée."
            )
    if conversation.course_id and new_message.content:
        from .smart_features import assistant_answer

        local = assistant_answer(conversation.course, new_message.content)
        lines.append("En attendant, voici ce que contient le module à ce sujet :\n\n" + local["answer"])
    return "\n\n".join(lines)


def conversation_title(text: str, attachment_name: str = "") -> str:
    base = re.sub(r"\s+", " ", text or "").strip() or (f"À propos de {attachment_name}" if attachment_name else "")
    return (base[:70] + "…") if len(base) > 70 else (base or "Nouvelle question")


# ─── Résumés ────────────────────────────────────────────────────────────

LENGTH_HINTS = {
    "short": "Résumé COURT : 3 sections maximum, 2 à 3 points chacune, 4 notions clés.",
    "standard": "Résumé STANDARD : 4 à 6 sections, 3 à 5 points chacune, 6 à 8 notions clés.",
    "detailed": "Résumé DÉTAILLÉ : 6 à 9 sections, 4 à 7 points chacune, 8 à 12 notions clés, formules et exemples.",
}

SUMMARY_SYSTEM = (
    "Tu es un enseignant qui rédige des supports de révision fidèles. Tu résumes UNIQUEMENT le "
    "contenu fourni, sans rien inventer ; si le contenu est maigre, le résumé est court. "
    "Réponds en JSON strict, en français, avec ce schéma : "
    '{"title": str, "overview": str (2 à 4 phrases), '
    '"sections": [{"title": str, "points": [str]}], '
    '"key_terms": [{"term": str, "definition": str}], '
    '"formulas": [str] (LaTeX sans $, vide si aucune), '
    '"review_questions": [str] (3 à 5 questions d’auto-évaluation), '
    '"mindmap": {"label": str, "children": [{"label": str, "children": [{"label": str}]}]} '
    "(3 niveaux maximum, libellés de 2 à 6 mots)}."
)


def chapter_source(chapter) -> tuple[str, str]:
    """Texte réel d'un chapitre : titre, résumé, ressources et texte des PDF déposés. → (texte, note)."""
    parts = [f"Module : {chapter.course.code} — {chapter.course.title}", f"Chapitre : {chapter.title}"]
    if chapter.summary:
        parts.append(f"Résumé existant :\n{chapter.summary}")
    pdfs_read = 0
    for r in chapter.resources.filter(is_visible=True).order_by("order", "id"):
        parts.append(f"Ressource « {r.title} » ({r.get_resource_type_display()})"
                     + (f" : {r.description}" if r.description else ""))
        if r.file and r.file.name.lower().endswith(".pdf"):
            try:
                with r.file.open("rb") as fh:
                    text, _ = extract_pdf_text(fh)
            except (OSError, ValueError):
                text = ""
            if text:
                pdfs_read += 1
                parts.append(f"Contenu du document « {r.title} » :\n{text}")
    note = f"{pdfs_read} document{'s' if pdfs_read != 1 else ''} PDF du chapitre lu{'s' if pdfs_read != 1 else ''}" if pdfs_read else ""
    return "\n\n".join(parts), note


def summarize(text: str, *, title: str, length: str = "standard", image_url: str = "") -> tuple[dict, str, str]:
    """Renvoie (données structurées, moteur, note de couverture)."""
    body, cut = fit_text(text, SOURCE_LIMIT)
    coverage = "Document long : le résumé s’appuie sur des extraits répartis sur tout le document." if cut else ""
    if llm.llm_configured():
        user = f"{LENGTH_HINTS.get(length, LENGTH_HINTS['standard'])}\nTitre de la source : {title}\n\n"
        if image_url:
            messages = [
                {"role": "system", "content": SUMMARY_SYSTEM},
                {"role": "user", "content": [
                    {"type": "text", "text": user + "Résume le contenu de cette image."},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ]},
            ]
            raw = llm.chat_messages(messages, temperature=0.2, model=llm.vision_model(), json_mode=True)
            engine = "vision"
        else:
            messages = [
                {"role": "system", "content": SUMMARY_SYSTEM},
                {"role": "user", "content": user + f"Contenu :\n{body}"},
            ]
            raw = llm.chat_messages(messages, temperature=0.2, json_mode=True)
            engine = "llm"
        data = normalize_summary(llm.parse_json_object(raw or "") or {}, title)
        if data["sections"]:
            return data, engine, coverage
    if not body.strip():
        return normalize_summary({}, title), "extractive", "Aucun texte exploitable dans la source."
    return extractive_summary(body, title, length), "extractive", coverage


def _s(value, limit=400) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _tree(node, depth=0):
    if not isinstance(node, dict):
        return {"label": _s(node, 80), "children": []}
    kids = node.get("children") or []
    return {
        "label": _s(node.get("label"), 80) or "—",
        "children": [_tree(k, depth + 1) for k in kids[:8]] if depth < 2 and isinstance(kids, list) else [],
    }


def normalize_summary(raw: dict, title: str) -> dict:
    """Valide et borne les données (le modèle peut renvoyer n'importe quoi)."""
    sections = []
    for sec in (raw.get("sections") or [])[:10]:
        if isinstance(sec, dict):
            pts = [_s(p) for p in (sec.get("points") or [])[:8] if _s(p)]
            if _s(sec.get("title")) or pts:
                sections.append({"title": _s(sec.get("title"), 120) or "Section", "points": pts})
    terms = [
        {"term": _s(t.get("term"), 80), "definition": _s(t.get("definition"), 300)}
        for t in (raw.get("key_terms") or [])[:14] if isinstance(t, dict) and _s(t.get("term"))
    ]
    data = {
        "title": _s(raw.get("title"), 160) or title,
        "overview": _s(raw.get("overview"), 900),
        "sections": sections,
        "key_terms": terms,
        "formulas": [_s(f, 200) for f in (raw.get("formulas") or [])[:10] if _s(f)],
        "review_questions": [_s(q, 240) for q in (raw.get("review_questions") or [])[:6] if _s(q)],
    }
    mind = raw.get("mindmap")
    data["mindmap"] = _tree(mind) if isinstance(mind, dict) and mind.get("children") else mindmap_from(data)
    return data


def mindmap_from(data: dict) -> dict:
    return {
        "label": data["title"][:60],
        "children": [
            {"label": sec["title"][:60], "children": [{"label": _short(p), "children": []} for p in sec["points"][:5]]}
            for sec in data["sections"][:8]
        ],
    }


def _short(text: str, words: int = 7) -> str:
    w = text.split()
    return " ".join(w[:words]) + ("…" if len(w) > words else "")


# ─── Résumé extractif (sans IA : uniquement des phrases de la source) ───

_STOP = set("""
a à au aux avec ce ces cet cette dans de des du elle en et est être il ils je la le les leur lui
mais me même mes moi mon ne nos notre nous on ou où par pas pour qu que qui sa se ses son sont sur
ta te tes toi ton tu un une vos votre vous y d l c j m n s t qu’ d’ l’ plus moins tout tous toute
toutes fait faire peut peuvent aussi ainsi donc car si comme entre sans sous chez the of and to in is
for on with as by an be this that are or from it at which can its not une des cela ceci très bien
chapitre partie section exercice exemple premier première dernier dernière deux trois sert servent
permet permettent utilise utilisé utilisée ensuite chaque elles leurs dont alors après avant
""".split())

_HEADING = re.compile(r"^\s*(?:(?:chapitre|partie|section)\s+\w+|\d+(?:\.\d+)*[.)]?\s+\S|[IVX]+[.)]\s+\S|[A-ZÉÈÀ][A-ZÉÈÀ0-9 '’\-]{3,60}$)", re.I)


def _words(text):
    return [w for w in re.findall(r"[a-zà-öø-ÿ0-9’']{3,}", text.lower()) if w not in _STOP]


def extractive_summary(text: str, title: str, length: str = "standard") -> dict:
    per_section = {"short": 2, "standard": 3, "detailed": 5}.get(length, 3)
    max_sections = {"short": 3, "standard": 5, "detailed": 8}.get(length, 5)

    # Découpage en sections : titres détectés, sinon blocs réguliers
    blocks, current = [], {"title": "", "lines": []}
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        is_md = s.startswith("#")
        if (is_md or (len(s) <= 70 and _HEADING.match(s) and "](" not in s)) and not s.endswith((".", ",", ";")):
            if current["lines"]:
                blocks.append(current)
            current = {"title": s.lstrip("#").strip().rstrip(":"), "lines": []}
        else:
            current["lines"].append(s)
    if current["lines"]:
        blocks.append(current)
    if len(blocks) <= 1:
        sentences = _sentences(text)
        n = max(1, min(max_sections, len(sentences) // 6 or 1))
        size = max(1, len(sentences) // n)
        blocks = [{"title": "", "lines": sentences[i * size:(i + 1) * size]} for i in range(n)]

    freq = Counter(_words(text))
    sections, used = [], set()
    for i, b in enumerate(blocks):
        sents = _sentences(" ".join(b["lines"]))
        if not sents:
            continue
        scored = sorted(range(len(sents)), key=lambda k: -sum(freq[w] for w in set(_words(sents[k]))) / (1 + len(_words(sents[k])) ** 0.5))
        keep = sorted(scored[:per_section])
        sec_title = b["title"] or _title_from(sents, freq, used) or f"Partie {i + 1}"
        if sec_title in used:
            sec_title = f"{sec_title} ({i + 1})"
        used.add(sec_title)
        sections.append({"title": sec_title[:120], "points": [sents[k][:400] for k in keep]})
    # Trop de sections : garder les plus fournies, dans l'ordre du document
    if len(sections) > max_sections:
        dense = sorted(range(len(sections)), key=lambda k: -sum(len(p) for p in sections[k]["points"]))[:max_sections]
        sections = [sections[k] for k in sorted(dense)]

    # Notions clés : mots fréquents du corps du texte (hors titres), définis par
    # la première phrase de la source qui les contient.
    body_sents = [x for b in blocks for x in _sentences(" ".join(b["lines"]))]
    body_freq = Counter(w for x in body_sents for w in _words(x)) or freq
    terms = []
    for word, _ in body_freq.most_common(60):
        if len(word) < 5 or word.isdigit():
            continue
        sent = next((x for x in body_sents if re.search(rf"\b{re.escape(word)}\b", x.lower())), "")
        if not sent:
            continue
        terms.append({"term": word, "definition": sent[:300]})
        if len(terms) >= {"short": 4, "standard": 6, "detailed": 10}.get(length, 6):
            break
    formulas = sorted({m.strip() for m in re.findall(r"[A-Za-z]\w*\s*=\s*[^=\n]{2,60}", text)})[:6]
    data = {
        "title": title,
        "overview": " ".join(sections[0]["points"][:2])[:600] if sections else "",
        "sections": sections,
        "key_terms": terms,
        "formulas": formulas,
        "review_questions": [],
    }
    data["mindmap"] = mindmap_from(data)
    return data


def _sentences(text):
    text = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?;])\s+(?=[A-ZÀ-Ý0-9«(])", text)
    return [p.strip() for p in parts if 25 <= len(p.strip()) <= 500]


def _title_from(sents, freq, used=()):
    """Titre d'une partie : ses mots les plus spécifiques (fréquents ici, rares ailleurs)."""
    local = Counter(w for s in sents for w in _words(s))
    if not local:
        return ""
    score = {w: n * n / freq[w] for w, n in local.items() if len(w) > 3}
    top = [w for w, _ in sorted(score.items(), key=lambda kv: -kv[1])[:3]]
    title = " · ".join(top).capitalize()
    return title if title not in used else ""


def summary_as_text(data: dict) -> str:
    """Version texte (pour publier comme résumé de chapitre)."""
    lines = []
    if data.get("overview"):
        lines += [data["overview"], ""]
    for sec in data.get("sections", []):
        lines.append(sec["title"])
        lines += [f"• {p}" for p in sec["points"]]
        lines.append("")
    if data.get("key_terms"):
        lines.append("Notions clés : " + " · ".join(t["term"] for t in data["key_terms"]))
    return "\n".join(lines).strip()


# ─── Export PDF ─────────────────────────────────────────────────────────


def summary_pdf(summary) -> bytes:
    import io
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    data = summary.data or {}
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=1.8 * cm, title=data.get("title") or summary.title, author="UniSphere — Atelier IA")
    ss = getSampleStyleSheet()
    ink = colors.HexColor("#0f172a")
    accent = colors.HexColor("#5b5ce2")
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=20, leading=24, textColor=ink, alignment=TA_LEFT, spaceAfter=4)
    meta = ParagraphStyle("meta", parent=ss["Normal"], fontSize=8.5, textColor=colors.HexColor("#64748b"), spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=13, textColor=accent, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=10, leading=14, textColor=ink)
    lead = ParagraphStyle("lead", parent=body, fontSize=10.5, leading=15, backColor=colors.HexColor("#eef2ff"),
                          borderPadding=8, spaceAfter=8)

    def p(text, style=body):
        return Paragraph(escape(text or ""), style)

    story = [p(data.get("title") or summary.title, h1)]
    src = f"Source : {summary.source_name} · {summary.get_length_display()} · " \
          f"{'généré par IA' if summary.engine in ('llm', 'vision') else 'résumé extractif (phrases de la source)'} · " \
          f"{timezone.localtime(summary.created_at):%d/%m/%Y}"
    story.append(p(src, meta))
    if data.get("overview"):
        story += [p(data["overview"], lead), Spacer(1, 4)]
    for sec in data.get("sections", []):
        story.append(p(sec["title"], h2))
        story.append(ListFlowable([ListItem(p(pt), leftIndent=10) for pt in sec["points"]],
                                  bulletType="bullet", start="•", leftIndent=12))
    if data.get("key_terms"):
        story.append(p("Notions clés", h2))
        rows = [[p(t["term"], ParagraphStyle("t", parent=body, fontName="Helvetica-Bold")), p(t["definition"])]
                for t in data["key_terms"]]
        table = Table(rows, colWidths=[4.2 * cm, None])
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)
    if data.get("formulas"):
        story.append(p("Formules", h2))
        story += [p(f, ParagraphStyle("f", parent=body, fontName="Courier")) for f in data["formulas"]]
    if data.get("review_questions"):
        story.append(p("Pour vérifier vos acquis", h2))
        story.append(ListFlowable([ListItem(p(q)) for q in data["review_questions"]], bulletType="1"))
    if data.get("mindmap", {}).get("children"):
        story.append(p("Plan (carte mentale)", h2))
        for branch in data["mindmap"]["children"]:
            story.append(p(f"» {branch['label']}", ParagraphStyle("b", parent=body, fontName="Helvetica-Bold")))
            for leaf in branch.get("children", []):
                story.append(p(f"    – {leaf['label']}"))
    doc.build(story)
    return buf.getvalue()
