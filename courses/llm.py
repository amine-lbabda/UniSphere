"""OpenAI-compatible LLM client for UniSphere content generation."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings


def llm_configured() -> bool:
    return bool(getattr(settings, "OPENAI_API_KEY", "").strip())


def build_content_context(course, chapter=None, *, max_chars: int = 6000) -> str:
    """Extract course/chapter pedagogical text for prompts."""
    parts = [
        f"Module: {course.code} — {course.title}",
        f"Niveau: {course.get_level_display()}",
        f"Description: {(course.description or course.short_description or '')[:800]}",
    ]
    if chapter:
        parts.append(f"Chapitre cible: {chapter.title}")
        if chapter.summary:
            parts.append(f"Résumé chapitre: {chapter.summary[:1000]}")
        resources = course.resources.filter(chapter=chapter).order_by("order", "id")
    else:
        for ch in course.chapters.order_by("order", "id")[:8]:
            line = f"- Chapitre: {ch.title}"
            if ch.summary:
                line += f" | {ch.summary[:220]}"
            parts.append(line)
        resources = course.resources.order_by("order", "id")

    parts.append("Ressources pédagogiques:")
    for r in resources[:20]:
        blob = f"- [{r.get_resource_type_display()}] {r.title}"
        if r.description:
            blob += f": {r.description[:280]}"
        parts.append(blob)

    text = "\n".join(parts)
    return text[:max_chars]


def chat_text(system: str, user: str, *, temperature: float = 0.3) -> str | None:
    """Free-form chat completion (assistant pédagogique). Returns text or None."""
    if not llm_configured():
        return None
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    body = _chat_completions(messages, temperature=temperature, json_mode=False)
    if body is None:
        return None
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    text = (content or "").strip()
    return text or None


def chat_json(system: str, user: str, *, temperature: float = 0.4) -> dict[str, Any] | None:
    """
    Call chat completions expecting a JSON object.
    Returns parsed dict or None on failure / missing key.
    Tries JSON mode first, then retries without response_format (free APIs vary).
    """
    if not llm_configured():
        return None

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    body = _chat_completions(messages, temperature=temperature, json_mode=True)
    if body is None:
        body = _chat_completions(messages, temperature=temperature, json_mode=False)
    if body is None:
        return None

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None

    return _parse_json_object(content)


def vision_model() -> str:
    """
    Modèle utilisé quand un message contient une image (capture d'énoncé…).
    OPENAI_VISION_MODEL l'impose ; sinon, sur Groq, un modèle multimodal gratuit,
    ailleurs le modèle principal.
    """
    explicit = getattr(settings, "OPENAI_VISION_MODEL", "").strip()
    if explicit:
        return explicit
    if "groq.com" in settings.OPENAI_BASE_URL:
        return "meta-llama/llama-4-scout-17b-16e-instruct"
    return settings.OPENAI_MODEL


def chat_messages(messages: list[dict[str, Any]], *, temperature: float = 0.3,
                  model: str | None = None, json_mode: bool = False) -> str | None:
    """
    Conversation complète (historique, contenu multimodal). Renvoie le texte
    de la réponse ou None (clé absente, erreur API — détail dans chat_json.last_error).
    """
    if not llm_configured():
        return None
    body = _chat_completions(messages, temperature=temperature, json_mode=json_mode, model=model)
    if body is None and json_mode:
        body = _chat_completions(messages, temperature=temperature, json_mode=False, model=model)
    if body is None:
        return None
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    text = (content or "").strip()
    return text or None


def last_error() -> str:
    return getattr(chat_json, "last_error", "") or ""


def _request_headers() -> dict[str, str]:
    """
    Cloudflare (error 1010) often blocks the default Python-urllib User-Agent.
    Mimic a normal API client signature.
    """
    return {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        "User-Agent": "UniSphere-LMS/1.0 (OpenAI-compatible; +https://localhost)",
    }


def _chat_completions(
    messages: list[dict[str, Any]],
    *,
    temperature: float,
    json_mode: bool,
    model: str | None = None,
) -> dict[str, Any] | None:
    payload: dict[str, Any] = {
        "model": model or settings.OPENAI_MODEL,
        "temperature": temperature,
        "messages": messages,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    url = f"{settings.OPENAI_BASE_URL}/chat/completions"
    headers = _request_headers()
    data = json.dumps(payload).encode("utf-8")

    # Prefer requests if installed (better TLS / headers handling)
    try:
        import requests  # type: ignore

        try:
            resp = requests.post(url, headers=headers, data=data, timeout=90)
            if resp.status_code >= 400:
                chat_json.last_error = (  # type: ignore[attr-defined]
                    f"HTTP {resp.status_code}: {resp.text[:500]}"
                )
                return None
            return resp.json()
        except requests.RequestException as exc:
            chat_json.last_error = str(exc)  # type: ignore[attr-defined]
            return None
    except ImportError:
        pass

    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            err_body = str(exc)
        chat_json.last_error = f"HTTP {exc.code}: {err_body}"  # type: ignore[attr-defined]
        return None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        chat_json.last_error = str(exc)  # type: ignore[attr-defined]
        return None


def parse_json_object(content: str) -> dict[str, Any] | None:
    return _parse_json_object(content)


def _parse_json_object(content: str) -> dict[str, Any] | None:
    if not content:
        return None
    content = content.strip()
    try:
        data = json.loads(content)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", content)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


QUIZ_SYSTEM = (
    "Tu es un pédagogue universitaire exigeant. "
    "Génère un quiz QCM précis, ancré UNIQUEMENT dans le contenu fourni. "
    "Chaque question doit vérifier une notion concrète du cours (pas de questions vagues). "
    "Réponds en JSON strict avec ce schéma: "
    '{"title": str, "description": str, "questions": ['
    '{"text": str, "choices": [{"text": str, "is_correct": bool}]} ]}. '
    "Exactement 4 choix par question, une seule réponse correcte. "
    "Langue: français."
)

SERIES_SYSTEM = (
    "Tu es un enseignant qui conçoit une série d’exercices de chapitre. "
    "Les exercices doivent être progressifs, spécifiques au contenu, et demandent "
    "une production écrite / schéma / code / analyse que l’étudiant peut rendre "
    "(texte, PDF, image). "
    "Réponds en JSON strict: "
    '{"title": str, "instructions": str, "max_score": int, "items": ['
    '{"title": str, "prompt": str, "hints": str, "max_points": int}]}. '
    "3 à 5 exercices. Langue: français."
)


def generate_quiz_payload(course, chapter=None, *, n_questions: int = 5, practice: bool = False):
    ctx = build_content_context(course, chapter)
    mode = (
        "Quiz d’ENTRAÎNEMENT pour l’étudiant (feedback formatif, niveau adapté)."
        if practice
        else "Quiz OFFICIEL à valider par l’enseignant avant publication."
    )
    user = (
        f"{mode}\nNombre de questions: {n_questions}\n\n"
        f"Contenu du cours:\n{ctx}\n\n"
        "Produis des questions précises qui aident l’étudiant à progresser "
        "sur les notions manquantes du chapitre/module."
    )
    return chat_json(QUIZ_SYSTEM, user)


def generate_series_payload(course, chapter, *, n_items: int = 4):
    ctx = build_content_context(course, chapter)
    user = (
        f"Chapitre: {chapter.title}\nNombre d’exercices: {n_items}\n\n"
        f"Contenu:\n{ctx}\n\n"
        "Chaque exercice doit indiquer clairement ce que l’étudiant doit produire "
        "et comment s’améliorer."
    )
    return chat_json(SERIES_SYSTEM, user)


ASSISTANT_SYSTEM = (
    "Tu es l’assistant pédagogique UniSphere. "
    "Tu aides un étudiant à comprendre UN module précis. "
    "Base ta réponse UNIQUEMENT sur le contexte du cours fourni "
    "(description, chapitres, résumés, ressources). "
    "Si le contexte est partiel, explique clairement avec ce qui est disponible "
    "et indique quoi ouvrir ensuite (ressource / chapitre / quiz). "
    "Sois précis, structuré, en français, niveau licence. "
    "Pour une demande de résumé de chapitre : produis un vrai résumé pédagogique "
    "à partir des titres/descriptions/résumés fournis. "
    "N’invente pas de faits hors contexte ; si une info manque, dis-le brièvement "
    "puis propose la meilleure piste d’apprentissage."
)


def assistant_reply(course, question: str, *, level_code: str = "") -> str | None:
    """LLM answer grounded in course content. Returns None if LLM unavailable."""
    from .programs import PROGRAM_LABELS

    ctx = build_content_context(course, max_chars=7000)
    level_label = PROGRAM_LABELS.get(level_code, level_code or course.level)
    user = (
        f"Niveau étudiant: {level_label}\n"
        f"Module: {course.code} — {course.title}\n\n"
        f"Contexte du cours:\n{ctx}\n\n"
        f"Question de l’étudiant:\n{question.strip()}\n\n"
        "Réponds de façon utile et concrète pour l’aider à avancer."
    )
    return chat_text(ASSISTANT_SYSTEM, user, temperature=0.35)
