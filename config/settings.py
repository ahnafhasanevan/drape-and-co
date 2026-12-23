import os
from datetime import timedelta
from pathlib import Path

from django.conf import global_settings

from .static_headers import add_static_headers

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
INSTALLED_APPS = [
    "apps.shop_admin.apps.ShopAdminConfig", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "apps.accounts.apps.AccountsConfig", "apps.catalog", "apps.cart.apps.CartConfig",
    "apps.orders", "apps.messaging",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.accounts.middleware.ShopSessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "apps.cart.context_processors.cart_badge",
        "apps.messaging.context_processors.message_counters",
        "apps.catalog.context_processors.collection_navigation",
    ]},
}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql", "NAME": "drape", "USER": "drape",
    "PASSWORD": os.environ["POSTGRES_PASSWORD"], "HOST": os.environ.get("DB_HOST", "db"),
    "PORT": os.environ.get("DB_PORT", "5432"),
}}
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        # Channels waits five seconds for an idle queue before polling it again.
        "CONFIG": {"hosts": [{"address": REDIS_URL, "socket_connect_timeout": 2, "socket_timeout": 10}]},
    },
}

PAYMENT_MODE = os.environ.get("PAYMENT_MODE", "simulator")
SSL_STORE_ID = os.environ.get("SSL_STORE_ID", "")
SSL_STORE_PASSWORD = os.environ.get("SSL_STORE_PASSWORD", "")
SSL_CALLBACK_ORIGIN = os.environ.get("SSL_CALLBACK_ORIGIN", "").rstrip("/")
# An unpaid order holds its stock for this long. Each retry starts a new window.
UNPAID_ORDER_WINDOW = timedelta(minutes=max(1, int(os.environ.get("UNPAID_ORDER_MINUTES", "30"))))
# A customer already on the SSLCOMMERZ page gets this much longer to finish paying.
GATEWAY_GRACE = timedelta(minutes=15)

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.ThrottledModelBackend"]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:profile"
ARGON2 = "django.contrib.auth.hashers.Argon2PasswordHasher"
PASSWORD_HASHERS = [ARGON2, *[h for h in global_settings.PASSWORD_HASHERS if h != ARGON2]]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"} for name in (
        "UserAttributeSimilarityValidator", "MinimumLengthValidator",
        "CommonPasswordValidator", "NumericPasswordValidator",
    )
]
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "mailpit"
EMAIL_PORT = 1025
EMAIL_TIMEOUT = 5
DEFAULT_FROM_EMAIL = "Drape & Co. <shop@localhost>"
# The worker has no web request to take the address from, so links in order emails use this.
SHOP_ORIGIN = "https://localhost"
PASSWORD_RESET_TIMEOUT = 3600

LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
WHITENOISE_ADD_HEADERS_FUNCTION = add_static_headers
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Only the loopback-bound Caddy proxy is published by Compose.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
TRUST_CLIENT_IP_HEADER = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
# The admin tab has its own login. Keep form tokens and flash messages with
# the session that created them, even when both tabs are open on localhost.
ADMIN_COOKIE_PATH = "/admin/"
ADMIN_SESSION_COOKIE_NAME = "admin_sessionid"
CSRF_USE_SESSIONS = True
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
