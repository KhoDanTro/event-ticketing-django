"""Cấu hình riêng cho chạy test: không cần file .env, không chuyển hướng HTTPS."""
import os

os.environ.setdefault('DJANGO_DEBUG', '1')
os.environ.setdefault('DJANGO_SECRET_KEY', 'test-secret-key-not-for-production')

from .settings import *  # noqa: E402,F401,F403

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # test nhanh hơn
MEDIA_ROOT = BASE_DIR / '.test_media'  # noqa: F405
SITE_URL = 'http://testserver'
PAYMENT_GATEWAYS = {
    'vnpay': {'TMN_CODE': 'TESTCODE', 'HASH_SECRET': 'vnpay-test-secret', 'URL': 'https://sandbox.example/vpcpay'},
    'zalopay': {'APP_ID': 2553, 'KEY1': 'zalo-key1', 'KEY2': 'zalo-key2', 'ENDPOINT': 'https://sandbox.example/zalo'},
    'stripe': {'SECRET_KEY': 'sk_test_dummy', 'WEBHOOK_SECRET': 'whsec_test'},
}
import logging  # noqa: E402

logging.disable(logging.CRITICAL)  # tắt log khi chạy test cho gọn output
