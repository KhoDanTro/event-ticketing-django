import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.views.generic import ListView
from django.contrib.auth.mixins import UserPassesTestMixin, LoginRequiredMixin
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.db.models import Sum, Q
from django.db import models, transaction
from django.utils.dateparse import parse_datetime
from django.conf import settings

# Import Models
from users.models import User
from events.models import Event
from payments.models import WithdrawalRequest, WalletTransaction
from payments.services import BankingService

# Xử lý import an toàn cho PaymentTransaction
try:
    from payments.models import PaymentTransaction
except ImportError:
    PaymentTransaction = None

logger = logging.getLogger(__name__)


# BASE VIEW & MIXINS

class AdminBaseView(LoginRequiredMixin, UserPassesTestMixin):
    """Base View kiểm tra quyền Admin/Staff cho toàn bộ Admin Panel"""
    def test_func(self):
        return self.request.user.is_active and self.request.user.is_staff


# 1. DASHBOARD & THỐNG KÊ

class AdminDashboardView(AdminBaseView, View):
    def get(self, request):
        # Tính tổng doanh thu
        total_revenue = 0
        if PaymentTransaction:
            total_revenue = PaymentTransaction.objects.filter(status='SUCCESS').aggregate(Sum('amount'))['amount__sum'] or 0

        stats = {
            'total_users': User.objects.count(),
            'total_events': Event.objects.count(),
            'pending_events': Event.objects.filter(status='PENDING').count(),
            'total_revenue': total_revenue,
        }
        
        pending_approvals = Event.objects.filter(status='PENDING').select_related('organizer').order_by('created_at')[:5]
        pending_withdrawals = WithdrawalRequest.objects.filter(status='PENDING').count()

        return render(request, 'core_admin/dashboard.html', {
            'stats': stats,
            'pending_approvals': pending_approvals,
            'pending_withdrawals': pending_withdrawals,
            'active_tab': 'dashboard'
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

        if action == 'approve':
            event.status = 'PUBLISHED'
            event.save()
            messages.success(request, f"Đã duyệt sự kiện: {event.name}")

        elif action == 'reject':
            event.status = 'DRAFT'  # Trả về nháp để sửa lại
            event.save()
            messages.warning(request, f"Đã từ chối sự kiện: {event.name}")

        elif action == 'delete':
            self._handle_delete_event(request, event)

        return redirect('core_admin:event_list')

    def _handle_delete_event(self, request, event):
        """Xử lý logic xóa sự kiện: Hoàn tiền nếu có, hoặc xóa vĩnh viễn"""
        if not PaymentTransaction:
            event.delete()
            return

        # Tìm các đơn hàng đã thanh toán
        paid_orders = PaymentTransaction.objects.filter(
            status='SUCCESS',
            transaction_id__contains=f"EVENT:{event.id}"
        )

        # Nếu không có giao dịch thì xóa luôn
        if not paid_orders.exists():
            event.delete()
            messages.success(request, f"Đã xóa vĩnh viễn sự kiện: {event.name}")
            return

        # Nếu có giao dịch thì Hoàn tiền (Transaction Atomic)
        try:
            with transaction.atomic():
                refund_count = 0
                total_refunded = 0
                
                logger.info(f"[ADMIN] Deleting event {event.id}. Processing refunds for {paid_orders.count()} orders.")

                for order in paid_orders:
                    customer_email = order.user.email if order.user else "Guest"
                    
                    # Gọi Banking Service
                    result = BankingService.process_refund(
                        order_id=order.order_id,
                        amount=order.amount,
                        customer_email=customer_email
                    )

                    if result.get('success'):
                        order.status = 'REFUNDED'
                        order.save()
                        refund_count += 1
                        total_refunded += order.amount

                # Cập nhật trạng thái sự kiện thành CANCELED thay vì xóa
                event.status = 'CANCELED'
                event.is_sales_paused = True
                event.save()

                messages.error(request, f"⚠️ Đã hủy sự kiện. Hệ thống tự động hoàn tiền cho {refund_count} khách hàng (Tổng: {total_refunded:,.0f}đ).")
        except Exception as e:
            logger.error(f"Error deleting event: {e}")
            messages.error(request, "Lỗi hệ thống khi hoàn tiền. Vui lòng kiểm tra log.")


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
        w_req = get_object_or_404(WithdrawalRequest, pk=request_id)
        action = request.POST.get('action')
        redirect_url = request.META.get('HTTP_REFERER') or 'core_admin:finance'

        if w_req.status != 'PENDING':
            messages.warning(request, "Yêu cầu này đã được xử lý trước đó.")
            return redirect(redirect_url)

        try:
            if action == 'approve':
                self._approve_withdrawal(request, w_req)
            elif action == 'reject':
                w_req.status = 'REJECTED'
                w_req.save()
                messages.info(request, "Đã từ chối yêu cầu rút tiền.")
        except Exception as e:
            logger.error(f"Withdrawal Error: {e}")
            messages.error(request, "Có lỗi xảy ra khi xử lý giao dịch.")

        return redirect(redirect_url)

    def _approve_withdrawal(self, request, w_req):
        # Gọi Banking Service giả lập
        result = BankingService.process_payout(
            bank_info=w_req.bank_info,
            amount=w_req.amount,
            organizer_name=w_req.user.username
        )

        if result['success']:
            with transaction.atomic():
                # Cập nhật trạng thái Request
                w_req.status = 'APPROVED'
                w_req.save()

                # Ghi log vào Wallet Transaction để trừ tiền ví
                WalletTransaction.objects.create(
                    user=w_req.user,
                    amount= -w_req.amount,  # Số âm thể hiện tiền ra
                    transaction_type='WITHDRAWAL',
                    description=f"Rút tiền về NH (Ref: {result.get('ref_code')})"
                )
            messages.success(request, f"✅ Đã duyệt chi {w_req.amount:,.0f}đ thành công.")
        else:
            messages.error(request, "Lỗi kết nối ngân hàng. Vui lòng thử lại.")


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
                        if hasattr(event, field_name):
                            model_field = Event._meta.get_field(field_name)
                            # Nếu là ForeignKey, gán vào field_id
                            if isinstance(model_field, models.ForeignKey):
                                setattr(event, f"{field_name}_id", value)
                            else:
                                setattr(event, field_name, value)
                    
                    event.pending_update_data = None
                    event.has_pending_update = False
                    event.save()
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
        if callable(old_val): old_val = old_val()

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
                if dt: display_val = dt.strftime("%H:%M %d/%m/%Y")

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