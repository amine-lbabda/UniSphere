"""
Rendu Markdown sûr pour les réponses du tuteur IA (aucune dépendance).

Tout le texte est d'abord échappé ; seules quelques constructions sont
converties : titres, listes, citations, blocs et code en ligne, gras,
italique, liens http(s), tableaux simples. Les formules $…$ / $$…$$ sont
laissées telles quelles pour KaTeX (rendu côté navigateur).
"""

import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

_FENCE = re.compile(r"^```\s*([\w+-]*)\s*$")
_OL = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
_UL = re.compile(r"^\s*[-*•]\s+(.*)$")
_H = re.compile(r"^(#{1,4})\s+(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _inline(text: str) -> str:
    codes = []

    def keep_code(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"

    maths = []

    def keep_math(m):
        maths.append(m.group(0))
        return f"\x01{len(maths) - 1}\x01"

    text = re.sub(r"`([^`\n]+)`", keep_code, text)
    # Formules en ligne : protégées du gras/italique, rendues par KaTeX
    text = re.sub(r"\$[^$\n]+\$|\\\(.+?\\\)", keep_math, text)
    text = escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
        text,
    )
    text = re.sub(r"\x01(\d+)\x01", lambda m: escape(maths[int(m.group(1))]), text)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{escape(codes[int(m.group(1))])}</code>", text)


def render_markdown(source: str) -> str:
    lines = (source or "").replace("\r\n", "\n").split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append("<p>" + "<br>".join(_inline(p) for p in para) + "</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line.strip())
        if fence:
            flush()
            lang = fence.group(1)
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            label = f' data-lang="{escape(lang)}"' if lang else ""
            out.append(f"<pre{label}><code>{escape(chr(10).join(block))}</code></pre>")
            continue
        opener = "$$" if line.strip().startswith("$$") else "\\[" if line.strip().startswith("\\[") else ""
        if opener:
            closer = "$$" if opener == "$$" else "\\]"
            flush()
            block = [line]
            if not (line.strip().endswith(closer) and len(line.strip()) > 2):
                i += 1
                while i < len(lines):
                    block.append(lines[i])
                    if lines[i].strip().endswith(closer):
                        break
                    i += 1
            i += 1
            out.append('<div class="md-math">' + escape("\n".join(block)) + "</div>")
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        h = _H.match(line)
        if h:
            flush()
            level = min(len(h.group(1)) + 2, 6)  # # → h3 (la page a déjà ses titres)
            out.append(f"<h{level}>{_inline(h.group(2))}</h{level}>")
            i += 1
            continue
        if line.strip() in ("---", "***"):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if "|" in line and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            flush()
            head = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            html = "<div class=\"md-table\"><table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
            html += "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(html + "</tbody></table></div>")
            continue
        if line.lstrip().startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i].lstrip()[1:].strip())
                i += 1
            out.append("<blockquote>" + "<br>".join(_inline(q) for q in quote) + "</blockquote>")
            continue
        if _OL.match(line) or _UL.match(line):
            flush()
            ordered = bool(_OL.match(line))
            tag = "ol" if ordered else "ul"
            items = []
            while i < len(lines):
                m = (_OL if ordered else _UL).match(lines[i])
                if m:
                    items.append(m.group(2) if ordered else m.group(1))
                elif lines[i].startswith(("   ", "\t")) and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(it)}</li>" for it in items) + f"</{tag}>")
            continue
        para.append(line.strip())
        i += 1
    flush()
    return mark_safe("\n".join(out))
