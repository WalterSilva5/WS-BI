"""Configuração do WS-BI por variáveis de ambiente (12-factor)."""

from __future__ import annotations

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent


def _carregar_dotenv(caminho: Path) -> None:
    """Carrega um .env simples (KEY=valor) sem sobrescrever variáveis já definidas."""
    if not caminho.is_file():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave = chave.strip()
        valor = valor.strip().strip('"').strip("'")
        if chave and chave not in os.environ:
            os.environ[chave] = valor


_carregar_dotenv(BASE_DIR / ".env")


def env(nome: str, padrao: str = "") -> str:
    return os.environ.get(nome, padrao).strip()


def env_bool(nome: str, padrao: bool = False) -> bool:
    valor = os.environ.get(nome)
    if valor is None or valor.strip() == "":
        return padrao
    return valor.strip().lower() in {"1", "true", "yes", "on", "sim"}


def env_list(nome: str, padrao: str = "") -> list[str]:
    return [item.strip() for item in env(nome, padrao).split(",") if item.strip()]


AMBIENTE = env("DJANGO_ENV", "development").lower()
PRODUCAO = AMBIENTE == "production"

DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if PRODUCAO:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY é obrigatória quando DJANGO_ENV=production.")
    # Chave efêmera apenas para desenvolvimento/testes; sessões expiram ao reiniciar.
    SECRET_KEY = get_random_secret_key()

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# ---------------------------------------------------------------------------
# Aplicações
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "accounts",
    "vendas",
    "relatorios",
    "integracoes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.RequestContextMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "core.urls"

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
                "core.context_processors.configuracao",
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"
ASGI_APPLICATION = "core.asgi.application"

# ---------------------------------------------------------------------------
# Banco de dados
# ---------------------------------------------------------------------------
DATABASE_URL = env("DATABASE_URL")
if PRODUCAO and not DATABASE_URL:
    raise ImproperlyConfigured("DATABASE_URL é obrigatória quando DJANGO_ENV=production.")
if not DATABASE_URL:
    DATABASE_URL = f"sqlite:///{BASE_DIR / 'db.sqlite3'}"

if PRODUCAO and DATABASE_URL.startswith("sqlite"):
    raise ImproperlyConfigured(
        "SQLite não é permitido em produção; use PostgreSQL via DATABASE_URL."
    )

DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=int(env("DJANGO_CONN_MAX_AGE", "60" if PRODUCAO else "0")),
        conn_health_checks=True,
    )
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Internacionalização / fuso
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Arquivos estáticos
# ---------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if PRODUCAO
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        )
    },
}

# ---------------------------------------------------------------------------
# Autenticação, sessão e segurança
# ---------------------------------------------------------------------------
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env_bool("DJANGO_SESSION_COOKIE_SECURE", PRODUCAO)
SESSION_COOKIE_AGE = int(env("DJANGO_SESSION_COOKIE_AGE", "28800"))
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = env_bool("DJANGO_CSRF_COOKIE_SECURE", PRODUCAO)
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", PRODUCAO)
SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "31536000" if PRODUCAO else "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = PRODUCAO
SECURE_HSTS_PRELOAD = PRODUCAO
if env_bool("DJANGO_TRUST_PROXY_HEADER", PRODUCAO):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------------------------------------------------------
# Cache (rate limit de login; troque por Redis em escala horizontal)
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "wsbi-cache",
    }
}

# ---------------------------------------------------------------------------
# Logging JSON e observabilidade
# ---------------------------------------------------------------------------
LOG_LEVEL = env("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "core.logging.JsonFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        },
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "django.server": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "wsbi": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}

SENTRY_DSN = env("SENTRY_DSN")
SENTRY_ENVIRONMENT = env("SENTRY_ENVIRONMENT", AMBIENTE)
SENTRY_TRACES_SAMPLE_RATE = float(env("SENTRY_TRACES_SAMPLE_RATE", "0.0"))
if SENTRY_DSN:
    from core.observability import init_sentry

    init_sentry(SENTRY_DSN, SENTRY_ENVIRONMENT, SENTRY_TRACES_SAMPLE_RATE)

# ---------------------------------------------------------------------------
# Configurações de negócio do WS-BI
# ---------------------------------------------------------------------------
WSBI_VERSAO = "1.0.0"
WSBI_DASHBOARD_POLLING_SECONDS = max(0, int(env("WSBI_DASHBOARD_POLLING_SECONDS", "300")))
WSBI_RELATORIO_MAX_DIAS = max(1, int(env("WSBI_RELATORIO_MAX_DIAS", "366")))
WSBI_FILIAL_FONTE_CONFIGURADA = env_bool("WSBI_FILIAL_FONTE_CONFIGURADA", False)

WSBI_ULTIMO_PEDIDO_URL = env("WSBI_ULTIMO_PEDIDO_URL")
WSBI_ULTIMO_PEDIDO_TIMEOUT = max(0.1, float(env("WSBI_ULTIMO_PEDIDO_TIMEOUT", "2.0")))
WSBI_ULTIMO_PEDIDO_RETRIES = max(0, int(env("WSBI_ULTIMO_PEDIDO_RETRIES", "1")))
WSBI_ULTIMO_PEDIDO_BACKOFF = max(0.0, float(env("WSBI_ULTIMO_PEDIDO_BACKOFF", "0.2")))
WSBI_ULTIMO_PEDIDO_TOKEN = env("WSBI_ULTIMO_PEDIDO_TOKEN")

WSBI_ATALHOS = [
    {
        "chave": "polibras",
        "nome": env("WSBI_ATALHO_POLIBRAS_NOME", "Portal Polibras"),
        "url": env("WSBI_ATALHO_POLIBRAS_URL"),
        "icone": "img/polibras.png",
        "descricao": "Portal corporativo Polibras",
    },
    {
        "chave": "sitef",
        "nome": env("WSBI_ATALHO_SITEF_NOME", "Sitef — Conciliação"),
        "url": env("WSBI_ATALHO_SITEF_URL"),
        "icone": "img/sitef.png",
        "descricao": "Portal de conciliação Sitef",
    },
]

WSBI_LEGADO_DATABASE_URL = env("WSBI_LEGADO_DATABASE_URL")
WSBI_LEGADO_TIMEOUT = max(1, int(env("WSBI_LEGADO_TIMEOUT", "10")))

WSBI_LOGIN_MAX_TENTATIVAS = max(1, int(env("WSBI_LOGIN_MAX_TENTATIVAS", "5")))
WSBI_LOGIN_JANELA_SEGUNDOS = max(1, int(env("WSBI_LOGIN_JANELA_SEGUNDOS", "300")))
WSBI_LOGIN_BLOQUEIO_SEGUNDOS = max(1, int(env("WSBI_LOGIN_BLOQUEIO_SEGUNDOS", "300")))
