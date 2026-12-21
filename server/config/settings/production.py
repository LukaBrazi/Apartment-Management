from .base import *  # noqa: F403
from .base import env

# General
# ------------------------------------------------------------------------------
DEBUG = False
SECRET_KEY = env("DJANGO_SECRET_KEY")
# Railway probes the healthcheck path with this ``Host``; without it the
# probe gets 400 and the deploy never becomes healthy.
ALLOWED_HOSTS = [*env.list("DJANGO_ALLOWED_HOSTS"), "healthcheck.railway.app"]

# Environment tag — see base.py and apps/common/seed/reset_scope.py.
# Production is the one tier where seed_demo --reset requires the explicit
# ALLOW_DEMO_RESET env opt-in; ENVIRONMENT=="production" is what flips the
# guard on.
ENVIRONMENT = "production"

CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS")

# Database — Railway provides DATABASE_URL automatically
# ------------------------------------------------------------------------------
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DATABASES["default"]["CONN_MAX_AGE"] = 60

# Cache — Railway provides REDIS_URL automatically
# ------------------------------------------------------------------------------
REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

# Celery — uses same Redis
# ------------------------------------------------------------------------------
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL

# Security
# ------------------------------------------------------------------------------
SECURE_SSL_REDIRECT = True
# Railway's internal healthcheck probe hits the container directly via
# plain HTTP (no X-Forwarded-Proto: https header). Without an exempt,
# Django's SecurityMiddleware would respond with a 301 to https:// and
# Railway would mark the deploy as "service unavailable" (non-2xx).
# Exempt the health endpoint so the probe gets 200/503 from our view.
# Note: the value is a list of UNANCHORED REGEX patterns matched against
# the path WITHOUT the leading slash.
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/?$"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# CORS — allow Vercel frontend
# ------------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS")

# Telegram — PR-14 multi-tenant bots
# ------------------------------------------------------------------------------
# Both of these are REQUIRED on prod. No defaults — a missing key fails the
# worker boot loud instead of silently breaking encryption / webhook setup.
TELEGRAM_BOT_ENCRYPTION_KEY = env("TELEGRAM_BOT_ENCRYPTION_KEY")
PLATFORM_PUBLIC_URL = env("PLATFORM_PUBLIC_URL", default="https://apartmentos.org")

# Storage — Cloudflare R2 (S3-compatible)
# ------------------------------------------------------------------------------
R2_BUCKET_NAME = env("R2_BUCKET_NAME")
R2_ENDPOINT_URL = env("R2_ENDPOINT_URL")  # https://<ACCOUNT_ID>.r2.cloudflarestorage.com
R2_ACCESS_KEY_ID = env("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = env("R2_SECRET_ACCESS_KEY")
R2_PUBLIC_URL = env("R2_PUBLIC_URL")  # https://pub-<hash>.r2.dev or custom domain

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
        "OPTIONS": {
            "bucket_name": R2_BUCKET_NAME,
            "endpoint_url": R2_ENDPOINT_URL,
            "access_key": R2_ACCESS_KEY_ID,
            "secret_key": R2_SECRET_ACCESS_KEY,
            "region_name": "auto",
            "location": "media",
            "file_overwrite": False,
            "querystring_auth": False,
            "custom_domain": R2_PUBLIC_URL.replace("https://", ""),
        },
    },
    "staticfiles": {
        "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
        "OPTIONS": {
            "bucket_name": R2_BUCKET_NAME,
            "endpoint_url": R2_ENDPOINT_URL,
            "access_key": R2_ACCESS_KEY_ID,
            "secret_key": R2_SECRET_ACCESS_KEY,
            "region_name": "auto",
            "location": "static",
            "file_overwrite": True,
            "querystring_auth": False,
            "custom_domain": R2_PUBLIC_URL.replace("https://", ""),
        },
    },
}

STATIC_URL = f"{R2_PUBLIC_URL}/static/"
MEDIA_URL = f"{R2_PUBLIC_URL}/media/"

STATICFILES_DIRS = []
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# Logging — JSON for aggregation (Railway logs, Logtail, etc.)
# ------------------------------------------------------------------------------
# Production-only override: dev/test/CI keep base.py's plain-text formatter
# so terminal output stays readable.  In prod every record is one JSON
# object per line, which is what `railway logs | jq` and any log shipper
# expect.  Renamed fields normalise the canonical names (`timestamp`,
# `level`, `logger`) so a future move to a different aggregator is a
# config flip, not a parser rewrite.
#
# `django.request` is pinned at WARNING — Django logs every 4xx as INFO
# by default which drowns the signal in noise once we have any traffic.
# Anything that genuinely needs a 4xx trace can flip this back at runtime
# via `LOGGING_OVERRIDE_*` env vars in a follow-up.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.jsonlogger.JsonFormatter",
            "format": "%(asctime)s %(name)s %(levelname)s %(message)s %(module)s %(funcName)s %(lineno)d",
            "rename_fields": {
                "asctime": "timestamp",
                "levelname": "level",
                "name": "logger",
            },
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        },
        # PR-9: Telegram error alerts. Handler-level=ERROR means 4xx
        # (logged at WARNING by django.request) is filtered out — only
        # genuine 5xx / unhandled exceptions reach the channel. The
        # handler itself no-ops if the bot token / chat_id env vars are
        # blank, so this LOGGING block is safe to leave on by default.
        "telegram_alerts": {
            "()": "apps.notifications.error_alerts.TelegramErrorHandler",
            "level": "ERROR",
        },
    },
    "root": {
        "level": "INFO",
        "handlers": ["console"],
    },
    "loggers": {
        "django": {
            "level": "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
        "django.request": {
            # Tame the 4xx noise — only log 5xx / unhandled exceptions.
            "level": "WARNING",
            # telegram_alerts attached only here (NOT to django/celery/apps)
            # so a stray ERROR-level log from random app code doesn't ping
            # the channel — only Django's own request-pipeline 5xx do.
            "handlers": ["console", "telegram_alerts"],
            "propagate": False,
        },
        "celery": {
            "level": "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
        "apps": {
            # All our code (apps.common, apps.users, …) routes through
            # this logger via `logging.getLogger(__name__)`.
            "level": "INFO",
            "handlers": ["console"],
            "propagate": False,
        },
    },
}


# Email — Resend HTTP API direct (PR-12) with SMTP fallback
# ------------------------------------------------------------------------------
# Top-level ``EMAIL_BACKEND`` stays on djcelery_email — every send goes
# through the Celery queue so the request thread never blocks on the
# upstream provider.  The worker then resolves ``CELERY_EMAIL_BACKEND``
# (below) to actually deliver.
#
# Why we swapped: Railway egress can't establish a clean TCP handshake
# to ``smtp.resend.com:587`` (or :465) — every send timed out.  Resend's
# HTTP API (``POST https://api.resend.com/emails``) doesn't share that
# pathway and works first try.
#
# Why direct SDK instead of django-anymail: see the docstring of
# ``apps/common/email_backends.py``.  TL;DR: one file (~120 LOC) of
# fully-tested mapping code is a smaller dependency surface than the
# anymail wrapper — and we never used the multi-provider abstraction
# anymail offers.
#
# When ``RESEND_API_KEY`` env var is set on the Worker (and Web, for
# consistency) → our custom ResendEmailBackend handles the send.  When
# it's blank → we fall back to the legacy SMTP env vars so a half-
# deployed environment (e.g. CEO ships PR-12, then sets the key minutes
# later in Railway dashboard) keeps booting and just queues mail until
# the key lands.
EMAIL_BACKEND = "djcelery_email.backends.CeleryEmailBackend"
RESEND_API_KEY = env.str("RESEND_API_KEY", default="")

if RESEND_API_KEY:
    # Direct Resend SDK via custom backend in apps.common.email_backends.
    # djcelery_email continues to provide async dispatch via Celery —
    # only the underlying backend changes.
    CELERY_EMAIL_BACKEND = "apps.common.email_backends.ResendEmailBackend"
else:
    # Legacy SMTP fallback — kept so a missing env var doesn't fail
    # boot.  All four EMAIL_HOST / USER / PASSWORD / PORT vars are
    # required when this branch is taken.
    CELERY_EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST")
    EMAIL_PORT = env.int("EMAIL_PORT", default=587)
    EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
    EMAIL_HOST_USER = env("EMAIL_HOST_USER")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="noreply@apartmentos.org")
