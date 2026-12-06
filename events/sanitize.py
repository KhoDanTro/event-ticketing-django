"""Làm sạch HTML do người dùng nhập (mô tả sự kiện) trước khi lưu và hiển thị.

Chỉ giữ một danh sách thẻ định dạng an toàn; mọi script, thuộc tính on*,
link javascript: đều bị loại. Dùng thư viện nh3 (bản Python của ammonia).
"""
import nh3

ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li",
    "h2", "h3", "h4", "blockquote", "a", "img", "span", "hr",
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "width", "height"},
}


def clean_html(value: str | None) -> str:
    if not value:
        return ""
    return nh3.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    )
