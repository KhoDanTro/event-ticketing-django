import io

import qrcode
import qrcode.image.svg
from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def qr_svg(data, size=128):
    """Sinh mã QR dạng SVG ngay ở server (không gửi mã vé cho dịch vụ bên ngoài, không cần JS)."""
    img = qrcode.make(str(data), image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode()
    svg = svg[svg.index("<svg"):]  # bỏ dòng khai báo XML
    svg = svg.replace("<svg ", f'<svg width="{int(size)}" height="{int(size)}" role="img" aria-label="Mã QR vé" ', 1)
    return mark_safe(svg)
