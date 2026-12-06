import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# Đường dẫn gốc của dự án
BASE_DIR = Path(__file__).resolve().parent.parent

# Đọc biến môi trường từ file .env (nếu có). Xem .env.example.
load_dotenv(BASE_DIR / '.env')


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name, default=''):
    return [x.strip() for x in os.getenv(name, default).split(',') if x.strip()]


# Bảo mật
DEBUG = env_bool('DJANGO_DEBUG', False)

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Thiếu DJANGO_SECRET_KEY (bắt buộc khi DJANGO_DEBUG=0).")
    SECRET_KEY = 'dev-only-insecure-key-do-not-use-in-production'

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1' if DEBUG else '')
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS')

# Địa chỉ gốc của site, dùng để tạo link trả về cho cổng thanh toán
SITE_URL = os.getenv('SITE_URL', 'http://127.0.0.1:8000')

# Danh sách ứng dụng
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',

    'django_cleanup.apps.CleanupConfig',

    'users',
    'events',
    'reports',
    'core_admin',
    'payments',
    'bookings',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],  # 403.html, 404.html dùng chung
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

WSGI_APPLICATION = 'config.wsgi.application'

# Cơ sở dữ liệu
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / os.getenv('SQLITE_PATH', 'db.sqlite3'),
    }
}

# Người dùng và xác thực
AUTH_USER_MODEL = 'users.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'events:home'
LOGOUT_REDIRECT_URL = 'login'

# Ngôn ngữ và múi giờ
LANGUAGE_CODE = 'vi'
TIME_ZONE = 'Asia/Ho_Chi_Minh'
USE_I18N = True
USE_TZ = True
FORMAT_MODULE_PATH = ['config.formats']  # nhóm hàng nghìn bằng dấu chấm

# File tĩnh và file người dùng tải lên
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Giới hạn kích thước request (ảnh poster/banner)
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# Cổng thanh toán (sandbox). Mọi khóa đọc từ biến môi trường, không ghi vào mã nguồn.
PAYMENT_GATEWAYS = {
    'vnpay': {
        'TMN_CODE': os.getenv('VNPAY_TMN_CODE', ''),
        'HASH_SECRET': os.getenv('VNPAY_HASH_SECRET', ''),
        'URL': os.getenv('VNPAY_URL', 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'),
    },
    'zalopay': {
        'APP_ID': int(os.getenv('ZALOPAY_APP_ID', '0') or 0),
        'KEY1': os.getenv('ZALOPAY_KEY1', ''),
        'KEY2': os.getenv('ZALOPAY_KEY2', ''),
        'ENDPOINT': os.getenv('ZALOPAY_ENDPOINT', 'https://sb-openapi.zalopay.vn/v2/create'),
    },
    'stripe': {
        'SECRET_KEY': os.getenv('STRIPE_SECRET_KEY', ''),
        'WEBHOOK_SECRET': os.getenv('STRIPE_WEBHOOK_SECRET', ''),
    },
}

# Bảo mật khi chạy thật (DEBUG tắt)
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool('DJANGO_SECURE_SSL_REDIRECT', True)
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.getenv('DJANGO_HSTS_SECONDS', '3600'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True

# Ghi log ra console
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'simple': {'format': '[{levelname}] {name}: {message}', 'style': '{'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'}},
    'root': {'handlers': ['console'], 'level': os.getenv('DJANGO_LOG_LEVEL', 'INFO')},
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
