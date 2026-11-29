import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv

#carrega env
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.getenv("SECRET_KEY")

DEBUG = os.getenv("DEBUG", "False") == "True"

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "django_celery_beat",
    "usuarios",
    "empresas",
    "equipamentos",
    "ordens_servico",
    "manutencao",
    "notificacoes.apps.NotificacoesConfig",
    "risco",
]

AUTH_USER_MODEL = "usuarios.Usuario"

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "usuarios.backends.EmailBackend",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ──── Configuração do Banco de Dados ───────────────────────────────────────────────
DB_ENGINE = os.getenv("DB_ENGINE", "django.db.backends.sqlite3")

DATABASES = {
    "default": {
        # SQLite por padrão; para PostgreSQL defina DB_ENGINE (e DB_NAME/USER/PASSWORD/HOST/PORT) no .env.
        "ENGINE": DB_ENGINE,
        "NAME": os.getenv("DB_NAME", BASE_DIR / "db.sqlite3"),
    }
}

if DB_ENGINE != "django.db.backends.sqlite3":
    DATABASES["default"].update(
        {
            "USER": os.getenv("DB_USER", ""),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    )

# ──── Validação de senhas ───────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ─── Django REST Framework ────────────────────────────────────────────────────
REST_FRAMEWORK = {
    # Define JWT como método de autenticação padrão
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    # Por padrão, todas as rotas exigem autenticação
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    # Sem throttle global: só as views com throttle_scope usam estas taxas
    # (hoje, o preview da triagem por IA, para respeitar a cota do Gemini).
    "DEFAULT_THROTTLE_RATES": {
        "triagem_ia": os.getenv("TRIAGEM_IA_THROTTLE_RATE", "5/min"),
        "diagnostico_ia": os.getenv("DIAGNOSTICO_IA_THROTTLE_RATE", "5/min"),
        "diagnostico_setor_ia": os.getenv("DIAGNOSTICO_SETOR_IA_THROTTLE_RATE", "5/min"),
    },
}

# ─── Triagem por IA (Gemini) ──────────────────────────────────────────────────
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "30"))
GEMINI_MAX_RETRIES = int(os.getenv("GEMINI_MAX_RETRIES", "2"))

# ─── Manutenções preventivas ──────────────────────────────────────────────────
# Dias apos a data prevista em que a preventiva concluida ainda conta "no prazo".
PREVENTIVA_TOLERANCIA_DIAS = int(os.getenv("PREVENTIVA_TOLERANCIA_DIAS", "3"))
# Com quantos dias de antecedencia os admins sao avisados de que um plano vence.
PREVENTIVA_AVISO_DIAS = int(os.getenv("PREVENTIVA_AVISO_DIAS", "3"))

# ─── Modelo de risco de falha (scikit-learn) ──────────────────────────────────
# Um arquivo .joblib (+ relatório .json) por empresa; fora do Git.
RISCO_MODELOS_DIR = os.getenv("RISCO_MODELOS_DIR", str(BASE_DIR / "modelos_risco"))

# ─── Configuração do JWT ──────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "UPDATE_LAST_LOGIN": True,
    "BLACKLIST_AFTER_ROTATION": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id_usuario",
    "USER_ID_CLAIM": "user_id", 
}

# ─── CORS ─────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")

# ─── Configurações do Celery ──────────────────────────────────────────────────
CELERY_BROKER_URL = 'redis://localhost:6379/0'  # ou talvez memory? n sei
CELERY_RESULT_BACKEND = 'redis://localhost:6379/0'
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'America/Sao_Paulo'
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60
