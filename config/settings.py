import os
from pathlib import Path

# Đường dẫn gốc của dự án
BASE_DIR = Path(__file__).resolve().parent.parent

# Cấu hình bảo mật
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'dev-only-insecure-key-change-me')

# Chế độ Debug (Tắt khi chạy thực tế)
DEBUG = os.getenv('DJANGO_DEBUG', '1') == '1'

ALLOWED_HOSTS = [h for h in os.getenv('DJANGO_ALLOWED_HOSTS', '').split(',') if h]

# Danh sách ứng dụng được cài đặt
INSTALLED_APPS = [
    # Ứng dụng mặc định của Django
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',

    # Thư viện bên thứ 3
    'ckeditor',
    'ckeditor_uploader',
    'django_cleanup.apps.CleanupConfig',

    # Ứng dụng nội bộ
    'users',
    'events',
    'reports',
    'core_admin',
    'payments',
    'bookings',
]

# Cấu hình Middleware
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

# Cấu hình giao diện (Template)
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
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

# Cấu hình Cơ sở dữ liệu
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Cấu hình User và Xác thực
AUTH_USER_MODEL = 'users.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Cấu hình đường dẫn đăng nhập
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'events:home'
LOGOUT_REDIRECT_URL = 'login'

# Cấu hình Quốc tế hóa (Ngôn ngữ và Giờ)
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Cấu hình Static Files (CSS, JS, Images hệ thống)
STATIC_URL = 'static/'
STATICFILES_DIRS = [
    BASE_DIR / "static",
]

# Cấu hình Media Files (Ảnh do người dùng upload)
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Cấu hình cổng thanh toán MoMo
MOMO_CONFIG = {
    'API_KEY': os.getenv('MOMO_API_KEY', 'default_key'),
    'SECRET_KEY': os.getenv('MOMO_SECRET_KEY', 'default_secret'),
    'PARTNER_CODE': 'MOMO_PARTNER'
}

# Cấu hình cổng thanh toán Stripe
STRIPE_CONFIG = {
    'API_KEY': os.getenv('STRIPE_API_KEY', ''),
    'SECRET_KEY': os.getenv('STRIPE_SECRET_KEY', ''),
}

# Cấu hình CKEditor (Soạn thảo văn bản)
CKEDITOR_UPLOAD_PATH = "uploads/"

CKEDITOR_CONFIGS = {
    'default': {
        'toolbar': 'full',
        'height': 500,
        'width': '100%',
    },
}

# Cấu hình mặc định cho khóa chính
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'