import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.views import View
from django.views.generic import ListView

from bookings.models import Ticket
from events.forms import EventForm
from events.models import Event
from events.services import EventLifecycleService
from payments.models import PaymentTransaction, WalletTransaction, WithdrawalRequest
from payments.services import BankingService, cancel_event_and_refund
from users.models import User

# Chỉ những trường có trong form sửa sự kiện mới được áp dụng từ dữ liệu chờ duyệt
REVIEWABLE_FIELDS = set(EventForm.Meta.fields)

logger = logging.getLogger(__name__)


# BASE VIEW & MIXINS

class AdminBaseView(LoginRequiredMixin, UserPassesTestMixin):
    """Base View kiểm tra quyền Admin/Staff cho toàn bộ Admin Panel"""
    def test_func(self):
        return self.request.user.is_active and self.request.user.is_staff


# 1. DASHBOARD & THỐNG KÊ

class AdminDashboardView(AdminBaseView, View):
    def get(self, request):
        stats = {
            'total_revenue': PaymentTransaction.objects.filter(
                status=PaymentTransaction.Status.SUCCESS).aggregate(s=Sum('amount'))['s'] or 0,
            'active_events_count': Event.objects.filter(status=Event.Status.PUBLISHED).count(),
            'tickets_sold': Ticket.objects.exclude(status='CANCELLED').count(),
            'total_users': User.objects.count(),
        }
        return render(request, 'core_admin/dashboard.html', {
            'stats': stats,
            'recent_events': Event.objects.select_related('organizer').order_by('-created_at')[:5],
            'pending_approvals': Event.objects.filter(status=Event.Status.PENDING).order_by('created_at')[:5],
            'pending_withdrawals': WithdrawalRequest.objects.filter(status=WithdrawalRequest.Status.PENDING).count(),
            'active_tab': 'dashboard',
        })


# 2. QUẢN TRỊ SỰ KIỆN

class EventManagementView(AdminBaseView, ListView):
    model = Event
    template_name = 'core_admin/event_list.html'
    context_object_name = 'events'
    paginate_by = 20

    def get_queryset(self):
        filter_status = self.request.GET.get('status')
        qs = Event.objects.select_related('organizer').order_by('-created_at')
        if filter_status:
            qs = qs.filter(status=filter_status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['active_tab'] = 'events'

        # SỬA LỖI TẠI ĐÂY: Trả về QuerySet thay vì int
        ctx['pending_updates'] = Event.objects.filter(has_pending_update=True).select_related('organizer')

        # Nếu cần đếm số lượng để hiện badge, thêm biến riêng
        ctx['pending_updates_count'] = ctx['pending_updates'].count()

        return ctx

class EventActionView(AdminBaseView, View):
    def post(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        action = request.POST.get('action')
        service = EventLifecycleService(event)
        try:
            if action == 'approve':
                service.approve_publish(request.user)
                messages.success(request, f"Đã duyệt sự kiện: {event.name}")
            elif action == 'reject':
                service.reject_to_draft()
                messages.warning(request, f"Đã từ chối sự kiện: {event.name}")
            elif action == 'delete':
                self._handle_delete_event(request, event)
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        return redirect('core_admin:event_list')

    def _handle_delete_event(self, request, event):
        """Chưa có đơn nào thì xóa hẳn; đã có đơn thì hủy sự kiện và hoàn tiền."""
        if not event.orders.exists():
            name = event.name
            event.delete()
            messages.success(request, f"Đã xóa vĩnh viễn sự kiện: {name}")
            return
        count, total = cancel_event_and_refund(event)
        messages.warning(request, f"Sự kiện đã có đơn hàng nên được hủy thay vì xóa. "
                                  f"Hoàn tiền {count} đơn (tổng {total:,.0f}đ).")


# 3. QUẢN TRỊ NGƯỜI DÙNG

class UserManagementView(AdminBaseView, ListView):
    model = User
    template_name = 'core_admin/user_list.html'
    context_object_name = 'users'
    paginate_by = 20

    def get_queryset(self):
        q = self.request.GET.get('q')
        qs = User.objects.all().order_by('-date_joined')
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['active_tab'] = 'users'
        return ctx

class UserActionView(AdminBaseView, View):
    def post(self, request, user_id):
        user = get_object_or_404(User, pk=user_id)
        action = request.POST.get('action')

        if action == 'toggle_active':
            # Không cho phép tự khóa chính mình
            if user == request.user:
                messages.error(request, "Không thể tự khóa tài khoản Admin của chính mình!")
            else:
                user.is_active = not user.is_active
                user.save()
                status_msg = "Mở khóa" if user.is_active else "Đã khóa"
                messages.info(request, f"{status_msg} tài khoản {user.username}")

        return redirect('core_admin:users')


# 4. QUẢN TRỊ TÀI CHÍNH

class FinanceView(AdminBaseView, ListView):
    model = WithdrawalRequest
    template_name = 'core_admin/finance.html'
    context_object_name = 'requests'
    paginate_by = 20
    ordering = ['-created_at']

    def get_queryset(self):
        # Eager loading 'user' để tránh N+1 query
        return WithdrawalRequest.objects.select_related('user').order_by('-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_tab'] = 'finance'
        context['total_payout'] = WithdrawalRequest.objects.filter(status='APPROVED').aggregate(Sum('amount'))['amount__sum'] or 0
        context['pending_count'] = WithdrawalRequest.objects.filter(status='PENDING').count()
        return context

class WithdrawalActionView(AdminBaseView, View):
    """View xử lý Duyệt/Từ chối rút tiền"""

    def post(self, request, request_id):
        action = request.POST.get('action')
        try:
            with transaction.atomic():
                # Khóa dòng để hai admin bấm duyệt cùng lúc không chi tiền hai lần
                w_req = get_object_or_404(WithdrawalRequest.objects.select_for_update(), pk=request_id)
                if w_req.status != WithdrawalRequest.Status.PENDING:
                    messages.warning(request, "Yêu cầu này đã được xử lý trước đó.")
                elif action == 'approve':
                    self._approve_withdrawal(request, w_req)
                elif action == 'reject':
                    w_req.status = WithdrawalRequest.Status.REJECTED
                    w_req.save()
                    messages.info(request, "Đã từ chối yêu cầu rút tiền.")
        except Exception:
            logger.exception("Lỗi xử lý rút tiền %s", request_id)
            messages.error(request, "Có lỗi xảy ra khi xử lý giao dịch.")
        return redirect('core_admin:finance')

    def _approve_withdrawal(self, request, w_req):
        # Gọi Banking Service giả lập
        result = BankingService.process_payout(
            bank_info=w_req.bank_info,
            amount=w_req.amount,
            organizer_name=w_req.user.username
        )

        if not result['success']:
            messages.error(request, "Lỗi kết nối ngân hàng. Vui lòng thử lại.")
            return
        # Hàm này chạy bên trong transaction.atomic của post()
        w_req.status = WithdrawalRequest.Status.APPROVED
        w_req.save()
        WalletTransaction.objects.create(
            user=w_req.user,
            amount=-w_req.amount,  # số âm = tiền ra
            transaction_type=WalletTransaction.Type.WITHDRAWAL,
            description=f"Rút tiền về NH (Ref: {result.get('ref_code')})",
        )
        messages.success(request, f"✅ Đã duyệt chi {w_req.amount:,.0f}đ thành công.")


# 5. DUYỆT CẬP NHẬT THÔNG TIN

@staff_member_required
def admin_review_update(request, event_id):
    event = get_object_or_404(Event, pk=event_id)

    if not event.has_pending_update:
        messages.warning(request, "Sự kiện này không có thay đổi nào chờ duyệt.")
        return redirect('core_admin:event_list')

    new_data = event.pending_update_data or {}

    # XỬ LÝ POST (DUYỆT/HỦY)
    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'approve':
            try:
                with transaction.atomic():
                    for field_name, value in new_data.items():
                        if field_name in REVIEWABLE_FIELDS:
                            model_field = Event._meta.get_field(field_name)
                            # Nếu là ForeignKey, gán vào field_id
                            if isinstance(model_field, models.ForeignKey):
                                setattr(event, f"{field_name}_id", value)
                            else:
                                setattr(event, field_name, value)

                    event.pending_update_data = None
                    event.has_pending_update = False
                    event.save()  # Event.save() làm sạch HTML mô tả
                messages.success(request, "Đã chấp thuận cập nhật thông tin!")
            except Exception as e:
                logger.error(f"Error approving update: {e}")
                messages.error(request, "Lỗi khi cập nhật dữ liệu.")

        elif action == 'reject':
            event.pending_update_data = None
            event.has_pending_update = False
            event.save()
            messages.info(request, "Đã từ chối yêu cầu thay đổi.")

        return redirect('core_admin:event_list')

    # CHUẨN BỊ DỮ LIỆU HIỂN THỊ
    comparison_list = []

    for field_name, new_val in new_data.items():
        # Lấy giá trị CŨ
        old_val = getattr(event, field_name, "N/A")
        if callable(old_val):
            old_val = old_val()

        # Format giá trị MỚI
        display_val = new_val

        try:
            field_object = Event._meta.get_field(field_name)

            # Format ForeignKey (Lấy tên thay vì ID)
            if isinstance(field_object, models.ForeignKey) and new_val:
                related_model = field_object.related_model
                try:
                    obj = related_model.objects.get(pk=new_val)
                    display_val = str(obj)
                except related_model.DoesNotExist:
                    display_val = f"ID: {new_val} (Không tìm thấy)"

            # Format DateTime
            elif isinstance(field_object, models.DateTimeField) and isinstance(new_val, str):
                dt = parse_datetime(new_val)
                if dt:
                    display_val = dt.strftime("%H:%M %d/%m/%Y")

        except Exception:
            pass

        comparison_list.append({
            'field': field_name,
            'old': old_val,
            'new': display_val
        })

    return render(request, 'core_admin/review_update.html', {
        'event': event,
        'comparison_list': comparison_list,
    })
