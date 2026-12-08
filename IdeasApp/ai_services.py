import json

import requests
from django.conf import settings

from courses import llm


def _ask(system, user, json_format=False, temperature=0.2):
    """Interroge le modèle de langage de la plateforme.

    1) l'API compatible OpenAI configurée dans .env (Groq par défaut, comme le
       reste de UniSphere) ;
    2) sinon, ou si l'API ne répond pas, le serveur Ollama local.
    Lève une exception si aucun des deux ne répond.
    """
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    text = llm.chat_messages(messages, temperature=temperature, json_mode=json_format)
    if not text:
        text = _ask_ollama(messages, json_format, temperature)
    if json_format:
        data = llm.parse_json_object(text)
        if data is None:
            raise ValueError("Réponse JSON invalide du modèle")
        return json.dumps(data, ensure_ascii=False)
    return text.strip()


_ollama_resolved = {}


def _ollama_model():
    """Modèle Ollama à utiliser : celui des réglages s'il est installé, sinon une
    autre version du même modèle (ex. llama3.2:latest), sinon le premier installé."""
    wanted = settings.OLLAMA_MODEL
    if wanted in _ollama_resolved:
        return _ollama_resolved[wanted]
    base_url = settings.OLLAMA_URL.rsplit("/api/", 1)[0]
    resp = requests.get(f"{base_url}/api/tags", timeout=5)
    resp.raise_for_status()
    names = [m["name"] for m in resp.json().get("models", [])]
    if not names:
        raise RuntimeError("Aucun modèle Ollama installé (ollama pull llama3.2)")
    family = wanted.split(":")[0]
    chosen = wanted if wanted in names else next(
        (n for n in names if n.split(":")[0] == family), names[0]
    )
    _ollama_resolved[wanted] = chosen
    return chosen


def _ask_ollama(messages, json_format, temperature):
    payload = {
        "model": _ollama_model(),
        "stream": False,
        "options": {"temperature": temperature},
        "messages": messages,
    }
    if json_format:
        payload["format"] = "json"
    resp = requests.post(settings.OLLAMA_URL, json=payload, timeout=120)
    resp.raise_for_status()
    return resp.json()["message"]["content"].strip()


def correct_text(text):
    system = (
        "Tu es un correcteur. Corrige l'orthographe, la grammaire, les accords "
        "et la ponctuation du texte, dans sa langue d'origine. Ne change ni le "
        "sens, ni le ton, ni la structure. Réponds uniquement avec le texte "
        "corrigé, sans commentaire ni guillemets."
    )
    return _ask(system, text)


def correct_title(title, context=""):
    system = (
        "Tu es un correcteur. Corrige l'orthographe et la grammaire de ce titre, "
        "dans sa langue d'origine. Garde-le court, ne rajoute pas de point final "
        "et ne change pas son sens. Les titres sont souvent écrits vite : "
        "interprète les mots abrégés ou mal écrits selon le contexte fourni "
        "(par exemple « sall » peut être « salle »). "
        "Réponds uniquement avec le titre corrigé, sans guillemets ni commentaire."
    )
    user = title
    if context:
        user = f"Contexte (texte de l'idée) : {context}\n\nTitre à corriger : {title}"
    return _ask(system, user).strip().strip('"«»“”').rstrip('.')


def generate_idea(idea_type, theme):
    label = "suggestion" if idea_type == "suggestion" else "réclamation"
    system = (
        f"Tu aides un étudiant à rédiger une {label} adressée à l'administration "
        "de son université. Écris en français correct, sur un ton poli et "
        "respectueux, clair et concret. Le contenu fait 3 à 5 phrases "
        "(60 à 120 mots). N'invente ni nom, ni date, ni chiffre. "
        'Réponds uniquement avec un objet JSON de la forme '
        '{"title": "...", "content": "..."}. Le titre est court (moins de 10 mots).'
    )
    raw = _ask(system, f"Thème : {theme}", json_format=True)
    data = json.loads(raw)
    title = str(data.get("title", "")).strip()
    content = str(data.get("content", "")).strip()
    if not content:
        raise ValueError("Contenu vide")
    return {"title": title[:200], "content": content}



def detect_inappropriate_words(texts):
    """texts : dict {'title': ..., 'content': ...}
    Retourne un dict {'title': bool, 'content': bool} (True = inapproprié)."""
    system = (
        "Tu es un modérateur de contenu pour une plateforme universitaire. "
        "Pour chaque champ reçu, indique si le texte contient des mots grossiers, "
        "injurieux, vulgaires ou obscènes, dans n'importe quelle langue (français, "
        "anglais, arabe ou dialecte tunisien écrit en lettres latines), y compris "
        "déformés : fautes volontaires, lettres répétées, remplacées ou séparées "
        "(par exemple « shitt », « m3rde », « fuuuck », « con.nard »). "
        "Une critique ou une plainte polie, même sévère, n'est PAS inappropriée. "
        "Réponds uniquement avec un objet JSON ayant exactement les mêmes clés que "
        "celles reçues, avec pour valeur true (inapproprié) ou false. "
        'Exemple : {"title": false, "content": true}'
    )
    raw = _ask(
        system,
        json.dumps(texts, ensure_ascii=False),
        json_format=True,
        temperature=0,
    )
    data = json.loads(raw)
    return {key: str(data.get(key)).lower() == "true" for key in texts}