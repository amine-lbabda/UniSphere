import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no extra dependency). Does not override existing env vars."""
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("'").strip('"')
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


_load_dotenv(BASE_DIR / ".env")

SECRET_KEY = "django-insecure-o49aw26#-i101c9q5tuf&3f&%hkx=u+%%-r8h&@ycy1%f!(d8y"

DEBUG = True

ALLOWED_HOSTS = ["*"]

# LLM (OpenAI-compatible). Leave OPENAI_API_KEY empty to use heuristic fallback.
# Free default: Groq — see .env.example
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.environ.get(
    "OPENAI_BASE_URL", "https://api.groq.com/openai/v1"
).rstrip("/")
OPENAI_MODEL = (
    os.environ.get("OPENAI_MODEL", "openai/gpt-oss-20b").strip()
    or "openai/gpt-oss-20b"
)

# Modèle multimodal pour les captures envoyées au tuteur IA (facultatif).
OPENAI_VISION_MODEL = os.environ.get("OPENAI_VISION_MODEL", "").strip()

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "courses",
    "ClubsApp",
    "EventsApp",
    'IdeasApp',
    'collaboration.apps.CollaborationConfig',
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "courses.middleware.ActivityTrackingMiddleware",
    "courses.middleware.ImpersonationGuardMiddleware",
]

ROOT_URLCONF = "edu_platform.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.media",
                "courses.context_processors.notifications",
                "courses.context_processors.shell",
                "courses.context_processors.assistant",
                "courses.context_processors.ui_preferences",
                "courses.context_processors.impersonation",
                "collaboration.context_processors.group_notifications",
            ],
        },
    },
]

WSGI_APPLICATION = "edu_platform.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Tunis"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "courses:role_home"
LOGOUT_REDIRECT_URL = "courses:front_home"

AUTHENTICATION_BACKENDS = [
    "courses.backends.UniSphereBackend",
]


# ─── Fichier .env (identifiants email — jamais commité, voir .env.example) ──
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _value = _line.split("=", 1)
            os.environ.setdefault(_key.strip(), _value.strip().strip('"').strip("'"))

# ─── Emails (mot de passe oublié) ─────────────────────────
# Par défaut, les emails s'affichent dans le terminal (développement).
# Pour un envoi réel via Gmail, définir les variables d'environnement :
#   EMAIL_HOST_USER=adresse@gmail.com
#   EMAIL_HOST_PASSWORD=<mot de passe d'application Gmail>
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
# Les valeurs d'exemple de .env.example ne comptent pas comme une configuration.
EMAIL_PLACEHOLDERS = {"votre.adresse@gmail.com", "xxxxxxxxxxxxxxxx", "identifiant_smtp@smtp-brevo.com", "cle_smtp_brevo"}
if EMAIL_HOST_USER in EMAIL_PLACEHOLDERS or EMAIL_HOST_PASSWORD in EMAIL_PLACEHOLDERS:
    EMAIL_HOST_USER = EMAIL_HOST_PASSWORD = ""
if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com")
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_USE_TLS = True
    # Adresse affichée comme expéditeur (doit être autorisée par le fournisseur).
    DEFAULT_FROM_EMAIL = f"UniSphere <{os.environ.get('EMAIL_FROM') or EMAIL_HOST_USER}>"
    EMAIL_TIMEOUT = 20
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    DEFAULT_FROM_EMAIL = "UniSphere <no-reply@unisphere.local>"

PASSWORD_RESET_TIMEOUT = 60 * 60  # lien valable 1 heure

# ─── Connexion par reconnaissance faciale ────────────────
FACE_MATCH_THRESHOLD = 0.55  # distance euclidienne max (plus bas = plus strict)
FACE_MAX_FAILURES = 5  # tentatives échouées avant blocage temporaire
FACE_LOCK_MINUTES = 15
FACE_REQUIRED_AT_SIGNUP = False  # Face ID facultatif à l'inscription (activable ensuite depuis le profil)


# Journal des envois d'emails dans le terminal du serveur.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"unisphere.mail": {"handlers": ["console"], "level": "INFO"}},
}

# Adresse utilisée dans les liens des emails :
# - https://unisphere.example.com : adresse fixe (site déployé, tunnel ngrok…) ;
# - auto : IP actuelle du PC sur le Wi-Fi, recalculée à chaque envoi (suit les
#   changements de réseau ; lancer « runserver 0.0.0.0:8000 » pour les autres PC) ;
# - vide : adresse du navigateur, avec 127.0.0.1 remplacé par localhost.
SITE_URL = os.environ.get("SITE_URL", "")

LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "")
LIVEKIT_API_KEY = os.environ.get("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.environ.get("LIVEKIT_API_SECRET", "")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")


