"""Phân quyền theo từng sự kiện.

Ba mức:
  - owner : người tạo sự kiện (hủy sự kiện, quản lý nhân sự)
  - manage: owner + đồng tổ chức (sửa thông tin, loại vé, gửi duyệt, xem báo cáo)
  - scan  : manage + nhân viên check-in (chỉ soát vé)
"""
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from .models import Event

CHECKS = {
    "owner": Event.is_owner,
    "manage": Event.can_manage,
    "scan": Event.can_scan,
}


def get_event_or_403(user, event_id, access="manage"):
    event = get_object_or_404(Event, pk=event_id)
    if not CHECKS[access](event, user):
        raise PermissionDenied("Bạn không có quyền với sự kiện này.")
    return event


class EventAccessMixin(LoginRequiredMixin):
    """Nạp self.event từ URL và kiểm tra quyền trước khi vào view."""
    access = "manage"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.event = get_event_or_403(request.user, kwargs["event_id"], self.access)
        return super().dispatch(request, *args, **kwargs)
