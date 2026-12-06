# Định dạng số kiểu Việt Nam: 1.250.000 (Django mặc định cho "vi" không nhóm hàng nghìn)
from django.conf.locale.vi.formats import *  # noqa: F401,F403

THOUSAND_SEPARATOR = "."
DECIMAL_SEPARATOR = ","
NUMBER_GROUPING = 3
