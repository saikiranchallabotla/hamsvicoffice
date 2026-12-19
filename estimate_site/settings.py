from pathlib import Path
import os
import sys
from dotenv import load_dotenv

# Increase recursion limit for Python 3.14 compatibility with Django templates
sys.setrecursionlimit(5000)

# Load environment variables from .env file
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# ==============================================================================
# SENTRY ERROR TRACKING
# ==============================================================================
# Activates only if SENTRY_DSN is set in the environment. Safe to commit.
SENTRY_DSN = os.getenv('SENTRY_DSN', '').strip()
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration()],
        environment=os.getenv('SENTRY_ENVIRONMENT', 'production'),
        release=os.getenv('SENTRY_RELEASE', None),
        traces_sample_rate=float(os.getenv('SENTRY_TRACES_SAMPLE_RATE', '0.05')),
        send_default_pii=True,
    )


# ==============================================================================
# SECURITY SETTINGS (ENVIRONMENT-BASED)
# ==============================================================================

# Secret key - MUST be set via DJANGO_SECRET_KEY in any non-local environment.
# A fallback dev key is only allowed when DJANGO_ENV=local is set explicitly.
# Previously DEBUG=True alone was enough to fall back — which meant a single
# misconfigured DEBUG flag in production would silently boot the app on a
# publicly-known key, breaking every signed cookie and CSRF/session token.
_dev_secret_key = 'django-insecure-dev-only-key-not-for-production'
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
DJANGO_ENV = os.getenv('DJANGO_ENV', '').strip().lower()

# Debug mode - defaults to True for local development convenience
# Set DEBUG=False explicitly in production
DEBUG = os.getenv('DEBUG', 'True').lower() in ('true', '1', 'yes')

# Validate SECRET_KEY: only the explicit DJANGO_ENV=local marker can unlock
# the insecure fallback. DEBUG is no longer sufficient on its own.
if not SECRET_KEY:
    if DJANGO_ENV == 'local':
        SECRET_KEY = _dev_secret_key
        import warnings
        warnings.warn(
            "Using insecure development secret key (DJANGO_ENV=local). "
            "Set DJANGO_SECRET_KEY before deploying anywhere else.",
            RuntimeWarning
        )
    else:
        raise ValueError(
            "DJANGO_SECRET_KEY environment variable is required. "
            "Set DJANGO_ENV=local to use a development fallback. "
            "Generate one with: python -c \"from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())\""
        )

ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

# CSRF trusted origins - required for Django 4.0+ with HTTPS
# Auto-derived from ALLOWED_HOSTS; extend via CSRF_TRUSTED_ORIGINS env var (comma-separated)
_csrf_extra = os.getenv('CSRF_TRUSTED_ORIGINS', '')
CSRF_TRUSTED_ORIGINS = [
    f'https://{host}' for host in ALLOWED_HOSTS
    if host not in ('*', 'localhost', '127.0.0.1')
]
if _csrf_extra:
    CSRF_TRUSTED_ORIGINS += [o.strip() for o in _csrf_extra.split(',') if o.strip()]

# ==============================================================================
# HTTPS/SSL SECURITY (Production only)
# ==============================================================================
if not DEBUG:
    # Force HTTPS - set SECURE_SSL_REDIRECT=False when behind ALB/nginx that terminates SSL
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'True') == 'True'
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

    # Secure cookies - enable by default in production
    _use_https = os.getenv('USE_HTTPS', 'True') == 'True'
    SESSION_COOKIE_SECURE = _use_https
    CSRF_COOKIE_SECURE = _use_https

    # HSTS - only enable when using HTTPS
    if _use_https:
        SECURE_HSTS_SECONDS = 31536000  # 1 year
        SECURE_HSTS_INCLUDE_SUBDOMAINS = True
        SECURE_HSTS_PRELOAD = True
    
    # Additional security headers
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = 'DENY'


# ==============================================================================
# APPLICATION CONFIGURATION
# ==============================================================================

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party apps
    'storages',  # django-storages for S3/DO Spaces
    'django_celery_beat',  # Celery beat scheduler (optional)

    # Local apps
    'core',
    'accounts',  # User accounts, OTP auth, profiles, sessions
    'subscriptions',  # Module subscriptions, payments, invoices
    'datasets',  # Admin-managed SSR data, versioning, imports
    'support',  # Help center, FAQs, tickets, announcements
    'admin_panel',  # Custom admin panel for SaaS management
]


MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # Serve static files
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'core.xlsx_values.XlsxCachedValuesMiddleware',  # Store formula results so phone viewers show correct numbers
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'core.middleware.OrganizationMiddleware',
    
    # Session & Subscription Middleware
    'accounts.middleware.SessionTrackingMiddleware',
    'accounts.middleware.ConcurrentSessionCheckMiddleware',  # Check if session was kicked
    'subscriptions.middleware.SubscriptionCacheMiddleware',
    'subscriptions.middleware.ModuleAccessMiddleware',
    'subscriptions.middleware.UsageTrackingMiddleware',
    'core.spa_middleware.SPAMiddleware',  # SPA content extraction (must be last)
]

# Maximum concurrent sessions per user (like Netflix/Prime)
# User will be logged out from oldest device when limit exceeded
MAX_CONCURRENT_SESSIONS = 1

ROOT_URLCONF = 'estimate_site.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],  # For 404.html, 500.html, etc.
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'estimate_site.wsgi.application'


# ==============================================================================
# DATABASE CONFIGURATION
# ==============================================================================
# Supports DATABASE_URL (Railway/Heroku), individual vars, or SQLite

DATABASE_URL = os.getenv('DATABASE_URL', '')
DB_ENGINE = os.getenv('DB_ENGINE', 'sqlite3')

if DATABASE_URL:
    # Railway, Heroku, Render - auto-configure from DATABASE_URL
    try:
        import dj_database_url
        DATABASES = {
            'default': dj_database_url.config(
                default=DATABASE_URL,
                conn_max_age=600,
                conn_health_checks=True,
            )
        }
    except ImportError:
        raise ImportError(
            "dj-database-url is required when DATABASE_URL is set. "
            "Install it with: pip install dj-database-url"
        )
elif DB_ENGINE == 'postgresql':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DB_NAME', 'hamsvic'),
            'USER': os.getenv('DB_USER', 'postgres'),
            'PASSWORD': os.getenv('DB_PASSWORD', ''),
            'HOST': os.getenv('DB_HOST', 'localhost'),
            'PORT': os.getenv('DB_PORT', '5432'),
            'ATOMIC_REQUESTS': True,
            'CONN_MAX_AGE': 600,  # Reuse connections for 10 minutes
            'OPTIONS': {
                'sslmode': os.getenv('DB_SSL_MODE', 'prefer'),
            },
        }
    }
else:
    # Default: SQLite for local development
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }


# ==============================================================================
# FILE STORAGE CONFIGURATION
# ==============================================================================
# Local storage for development, S3/R2/DO Spaces for production
# 
# ⚠️ IMPORTANT: Without cloud storage, user uploads are LOST on each redeploy!
# Set STORAGE_TYPE=s3 or STORAGE_TYPE=r2 in Railway environment variables.

STORAGE_TYPE = os.getenv('STORAGE_TYPE', 'local')

# These are always required: collectstatic needs STATIC_ROOT as a local staging dir,
# and MEDIA_ROOT is the fallback for any local file operations.
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

if STORAGE_TYPE in ('s3', 'r2'):
    # AWS S3, Cloudflare R2, or DigitalOcean Spaces (all S3-compatible)
    _s3_key = os.getenv('AWS_ACCESS_KEY_ID', '')
    _s3_secret = os.getenv('AWS_SECRET_ACCESS_KEY', '')
    _s3_bucket = os.getenv('AWS_STORAGE_BUCKET_NAME', 'hamsvic')
    _s3_region = os.getenv('AWS_S3_REGION_NAME', 'us-east-1')
    _s3_endpoint = os.getenv('AWS_S3_ENDPOINT_URL', None)

    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
            "OPTIONS": {
                "access_key": _s3_key,
                "secret_key": _s3_secret,
                "bucket_name": _s3_bucket,
                "region_name": _s3_region,
                "endpoint_url": _s3_endpoint,
                "default_acl": "private",  # Media files are private - use signed URLs
                "file_overwrite": False,
                "querystring_auth": True,   # Signed URLs for private media files
                "querystring_expire": 3600,  # URLs valid for 1 hour
            }
        },
        "staticfiles": {
            "BACKEND": "storages.backends.s3boto3.S3StaticStorage",
            "OPTIONS": {
                "access_key": _s3_key,
                "secret_key": _s3_secret,
                "bucket_name": _s3_bucket,
                "region_name": _s3_region,
                "endpoint_url": _s3_endpoint,
                "default_acl": "public-read",
                "querystring_auth": False,  # Static files are public - no signed URLs
            }
        },
    }
    AWS_S3_SIGNATURE_VERSION = 's3v4'
    # Derive STATIC_URL and MEDIA_URL from bucket config so {% static %} tags work
    if _s3_endpoint:
        # R2 / DO Spaces / custom endpoint
        STATIC_URL = f'{_s3_endpoint}/{_s3_bucket}/static/'
        MEDIA_URL = f'{_s3_endpoint}/{_s3_bucket}/media/'
    else:
        STATIC_URL = f'https://{_s3_bucket}.s3.{_s3_region}.amazonaws.com/static/'
        MEDIA_URL = f'https://{_s3_bucket}.s3.{_s3_region}.amazonaws.com/media/'
else:
    # Local file storage (development) + WhiteNoise for production
    # Use simple static files storage in development, WhiteNoise in production
    if DEBUG:
        STORAGES = {
            "default": {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
            },
            "staticfiles": {
                "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
            },
        }
    else:
        STORAGES = {
            "default": {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
            },
            "staticfiles": {
                "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
            },
        }


# ==============================================================================
# CELERY CONFIGURATION
# ==============================================================================

# For development: Run tasks synchronously without needing Redis/RabbitMQ
# Set to False in production when you have a proper Celery worker setup
CELERY_TASK_ALWAYS_EAGER = os.getenv('CELERY_TASK_ALWAYS_EAGER', 'True').lower() == 'true'
CELERY_TASK_EAGER_PROPAGATES = True  # Propagate exceptions in eager mode

# Celery broker (message queue) - only needed when CELERY_TASK_ALWAYS_EAGER is False
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0')
# Celery result backend (task results storage)
CELERY_RESULT_BACKEND = os.getenv('CELERY_RESULT_BACKEND', 'redis://localhost:6379/1')

# Celery configuration
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60  # 30 minutes hard limit
CELERY_TASK_SOFT_TIME_LIMIT = 25 * 60  # 25 minutes soft limit (for graceful shutdown)

# Task routes (optional: specify which workers handle which tasks)
CELERY_TASK_ROUTES = {
    'core.tasks.process_excel_upload': {'queue': 'excel_processing'},
    'core.tasks.generate_bill': {'queue': 'excel_processing'},
    'core.tasks.generate_workslip': {'queue': 'excel_processing'},
}


# ==============================================================================
# CACHE & SESSION CONFIGURATION
# ==============================================================================

# Use local memory cache for development (no Redis required)
# Switch to Redis in production by setting REDIS_URL environment variable
# 
# IMPORTANT: In production, REDIS_URL MUST be set for best performance!
# Without Redis, OTPs are stored in database cache (slower but reliable)
#
# For AWS deployment, set up ElastiCache Redis or use a managed Redis service
REDIS_URL = os.getenv('REDIS_URL', '')

if REDIS_URL:
    # Production with Redis: Use Redis - OTPs persist across restarts, fast
    CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': REDIS_URL,
            'OPTIONS': {
                'CLIENT_CLASS': 'django_redis.client.DefaultClient',
                'CONNECTION_POOL_KWARGS': {'max_connections': 50},
                'SOCKET_CONNECT_TIMEOUT': 5,
                'SOCKET_TIMEOUT': 5,
            }
        }
    }
elif not DEBUG:
    # Production without Redis: Use database cache (slower but reliable)
    # OTPs will be stored in django_cache table
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
            'LOCATION': 'django_cache',
        }
    }
else:
    # Development: Use local memory cache (OK for single-instance dev)
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'unique-snowflake',
        }
    }

# Use Redis for sessions when available, fall back to database
if REDIS_URL:
    SESSION_ENGINE = 'django.contrib.sessions.backends.cache'
    SESSION_CACHE_ALIAS = 'default'
else:
    SESSION_ENGINE = 'django.contrib.sessions.backends.db'

# Session settings - keep users logged in
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30  # 30 days
SESSION_SAVE_EVERY_REQUEST = False  # Don't write session on every request (saves DB/Redis writes)
SESSION_EXPIRE_AT_BROWSER_CLOSE = False  # Don't expire when browser closes


# ==============================================================================
# PASSWORD VALIDATION
# ==============================================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# ==============================================================================
# INTERNATIONALIZATION
# ==============================================================================

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'  # IST timezone
USE_I18N = True
USE_TZ = True


# ==============================================================================
# LOGGING CONFIGURATION
# ==============================================================================

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {asctime} {message}',
            'style': '{',
        },
    },
    'filters': {
        'require_debug_true': {
            '()': 'django.utils.log.RequireDebugTrue',
        },
    },
    'handlers': {
        'console': {
            'level': 'INFO' if not DEBUG else 'DEBUG',
            'class': 'logging.StreamHandler',
            'formatter': 'verbose' if not DEBUG else 'simple',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO',
        },
        'celery': {
            'handlers': ['console'],
            'level': 'INFO',
        },
        'core': {
            'handlers': ['console'],
            'level': 'DEBUG' if DEBUG else 'INFO',
        },
        'accounts': {
            'handlers': ['console'],
            'level': 'INFO',
        },
    },
}

# Add file logging only in development (EB uses CloudWatch via stdout)
if DEBUG:
    LOGS_DIR = BASE_DIR / 'logs'
    LOGS_DIR.mkdir(exist_ok=True)
    LOGGING['handlers']['file'] = {
        'level': 'INFO',
        'class': 'logging.FileHandler',
        'filename': LOGS_DIR / 'django.log',
        'formatter': 'verbose',
    }
    for logger_name in LOGGING['loggers']:
        LOGGING['loggers'][logger_name]['handlers'].append('file')


# ==============================================================================
# DEFAULT PRIMARY KEY
# ==============================================================================

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ==============================================================================
# AUTHENTICATION SETTINGS
# ==============================================================================

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/accounts/login/'


# ==============================================================================
# MODULE ACCESS CONFIGURATION
# ==============================================================================

# URL patterns that require specific module subscriptions
MODULE_PROTECTED_URLS = {
    'new_estimate': [
        r'^/datas/',
        r'^/groups/',
        r'^/items/',
        r'^/fetch-item/',
        r'^/projects/',
    ],
    'temp_works': [
        r'^/tempworks/',
        r'^/temp-groups/',
        r'^/temp-items/',
        r'^/temp-rate/',
    ],
    'workslip': [
        r'^/workslip/',
    ],
    'bill': [
        r'^/bill/',
    ],
    'self_formatted': [
        r'^/self-formatted/',
    ],
    'amc': [
        r'^/amc/',
    ],
}

# URLs exempt from module access checks
MODULE_EXEMPT_URLS = [
    r'^/accounts/',
    r'^/admin/',
    r'^/static/',
    r'^/media/',
    r'^/$',
    r'^/api/auth/',
    r'^/pricing/',
    r'^/help/',
    r'^/support/',
    r'^/dashboard/',
    r'^/my-subscription/',
    r'^/profile/',
    r'^/subscriptions/',  # Allow access to subscription/trial pages
]

# URLs that track usage (for metered billing)
USAGE_TRACKED_URLS = [
    (r'^/workslip/$', 'workslip', 'POST'),
    (r'^/bill/$', 'bill', 'POST'),
    (r'^/self-formatted/use/$', 'self_formatted', 'POST'),
]


# ==============================================================================
# RAZORPAY PAYMENT GATEWAY
# ==============================================================================

RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', '')
RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', '')
RAZORPAY_WEBHOOK_SECRET = os.getenv('RAZORPAY_WEBHOOK_SECRET', '')


# ==============================================================================
# OTP CHANNEL CONFIGURATION
# ==============================================================================
#
# Controls which channel is used to deliver login OTPs.
#
#   'email'  — OTP sent to user's registered email  (CURRENT — default)
#   'sms'    — OTP sent to user's registered phone  (FUTURE — when SMS is ready)
#
# To migrate to SMS OTPs:
#   1. Ensure all/most users have a phone number saved (check UserProfile.phone)
#   2. Set FAST2SMS_API_KEY (or your SMS provider key) in environment
#   3. Change OTP_CHANNEL to 'sms' below (or set env var OTP_CHANNEL=sms)
#   4. Users without a phone will still get OTP via email as fallback
#
OTP_CHANNEL = os.getenv('OTP_CHANNEL', 'email')  # 'email' or 'sms'


# ==============================================================================
# FAST2SMS CONFIGURATION (for OTP via SMS)
# ==============================================================================

FAST2SMS_API_KEY = os.getenv('FAST2SMS_API_KEY', '')


# ==============================================================================
# EMAIL CONFIGURATION
# ==============================================================================

EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Hamsvic <noreply@hamsvic.com>')
# Gmail only delivers reliably when the "From" address is the Gmail account
# that logs in. Sending "from" another domain (e.g. noreply@hamsvic.com, which
# has no SPF/DKIM records) gets mail rejected or sent to spam.
if 'gmail.com' in EMAIL_HOST and EMAIL_HOST_USER and EMAIL_HOST_USER.lower() not in DEFAULT_FROM_EMAIL.lower():
    DEFAULT_FROM_EMAIL = f'Hamsvic <{EMAIL_HOST_USER}>'
# Give up on a slow mail server after this many seconds instead of hanging
# the sign-up/login page.
EMAIL_TIMEOUT = int(os.getenv('EMAIL_TIMEOUT', '15'))
