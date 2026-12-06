from django import template
from django.utils.safestring import mark_safe

from events.sanitize import clean_html

register = template.Library()


@register.filter(name="clean_html")
def clean_html_filter(value):
    """Hiển thị HTML mô tả sau khi làm sạch (lớp bảo vệ thứ hai, ngoài bước làm sạch khi lưu)."""
    return mark_safe(clean_html(value))
