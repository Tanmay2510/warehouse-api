"""Django settings for the warehouse API.

All environment-specific values come from environment variables; see .env.example.
"""
import logging
import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

from config.env import cors_origins, database_config, env_bool, env_list

BASE_DIR = Path(__file__).resolve().parent.parent
ENV = os.environ

# --- Core -------------------------------------------------------------------

DEBUG = env_bool(ENV, "DJANGO_DEBUG", False)

# Hosted deployments use DATABASE_URL; local evaluation uses SQLite.
IS_HOSTED = bool((ENV.get("DATABASE_URL") or "").strip())

SECRET_KEY = (ENV.get("DJANGO_SECRET_KEY") or "").strip()
if not SECRET_KEY:
    if IS_HOSTED and not DEBUG:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DATABASE_URL is used.")
    # Local only: an ephemeral key, so nothing secret is committed. Issued JWTs
    # stop being valid when the process restarts, which is acceptable locally.
    SECRET_KEY = get_random_secret_key()
    logging.getLogger(__name__).warning(
        "DJANGO_SECRET_KEY not set; using an ephemeral key (local use only)."
    )

ALLOWED_HOSTS = env_list(ENV, "DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
# Render injects the service's public hostname; accept it without hard-coding it.
if ENV.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(ENV["RENDER_EXTERNAL_HOSTNAME"])

# --- Applications -----------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "core",
    "accounts",
    "warehouse",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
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
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Database ---------------------------------------------------------------

DATABASES = {"default": database_config(ENV, BASE_DIR)}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Auth -------------------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"

# scrypt (memory-hard, stdlib-backed) as the default: Django 6.1's PBKDF2 default
# (1.5M iterations) measured ~2.4 s per hash locally, i.e. ~3 s per login.
# PBKDF2 stays listed so any existing hashes still verify and get upgraded on login.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.ScryptPasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "accounts.validators.PasswordShapeValidator"},
]

# --- REST framework / JWT ---------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        # Applied to the login endpoint only. Generous enough for an E2E suite that
        # logs in per test from one IP; still slows password guessing.
        "login": ENV.get("LOGIN_THROTTLE_RATE", "60/minute"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=12),
    "UPDATE_LAST_LOGIN": True,
    # Each refresh returns a new refresh token and blacklists the old one, so
    # logout, deactivation and password resets can revoke every refresh token.
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# --- CORS / security ---------------------------------------------------------

# The UI sends the JWT in the Authorization header, so no cookies cross origins.
CORS_ALLOWED_ORIGINS = cors_origins(ENV)
CSRF_TRUSTED_ORIGINS = env_list(ENV, "CSRF_TRUSTED_ORIGINS")

if IS_HOSTED:
    # Hosting providers terminate TLS at their proxy.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    # The platform's health check may call over plain HTTP inside its network.
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]
    # Short HSTS, no subdomains/preload: *.onrender.com is a shared parent domain.
    SECURE_HSTS_SECONDS = 86400

# Deliberate: HSTS subdomains/preload would be wrong on a shared provider domain.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

# --- I18N / static -----------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": ENV.get("DJANGO_LOG_LEVEL", "INFO")},
}
