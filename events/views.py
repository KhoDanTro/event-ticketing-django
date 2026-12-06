from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from payments.models import PaymentTransaction, WalletTransaction, WithdrawalRequest
from payments.services import cancel_event_and_refund

from .forms import EventForm, TicketTypeForm
from .models import Category, Event, EventMember
from .permissions import EventAccessMixin
from .services import EventLifecycleService, EventSelectorService

User = get_user_model()


# 1. KHU VỰC PUBLIC (Khách hàng)

class HomeView(ListView):
    """Trang chủ: danh sách sự kiện đang mở bán, có lọc theo tên, danh mục, địa điểm."""
    model = Event
    template_name = 'events/home.html'
    context_object_name = 'events'
    paginate_by = 12

    def get_queryset(self):
        queryset = EventSelectorService.get_public_events().select_related('venue', 'category')

        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(name__icontains=search_query)

        category_id = self.request.GET.get('category')
        if category_id and category_id.isdigit():
            queryset = queryset.filter(category_id=category_id)

        location_query = self.request.GET.get('location')
        if location_query:
            queryset = queryset.filter(
                Q(venue__name__icontains=location_query) |
                Q(location__icontains=location_query)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categories'] = Category.objects.all()
        context['search_query'] = self.request.GET.get('q', '')
        category = self.request.GET.get('category', '')
        context['current_category'] = int(category) if category.isdigit() else None
        return context


class EventDetailView(View):
    """Trang chi tiết. Sự kiện nháp/chờ duyệt/đã hủy chỉ ban tổ chức xem được."""

    def get(self, request, event_id):
        event = get_object_or_404(Event.objects.select_related('venue', 'category'), pk=event_id)
        if not event.is_public and not event.can_manage(request.user):
            raise Http404("Sự kiện không tồn tại.")
        ticket_types = event.ticket_types.order_by('price')
        first = ticket_types.first()
        return render(request, 'events/event_detail.html', {
            'event': event,
            'min_price': first.price if first else 0,
        })


# 2. KHU VỰC ORGANIZER (Ban tổ chức)

class MyEventsView(LoginRequiredMixin, TemplateView):
    template_name = 'events/my_events.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(EventSelectorService.get_user_events_grouped(self.request.user))
        return context


class EventCreateView(LoginRequiredMixin, CreateView):
    """Tạo sự kiện mới, mặc định là bản nháp."""
    model = Event
    form_class = EventForm
    template_name = 'events/event_form_create.html'

    @transaction.atomic
    def form_valid(self, form):
        form.instance.organizer = self.request.user
        form.instance.status = Event.Status.DRAFT
        response = super().form_valid(form)
        EventMember.objects.create(event=self.object, user=self.request.user, role=EventMember.Role.ORGANIZER)
        return response

    def get_success_url(self):
        return reverse('events:organizer_tickets', kwargs={'event_id': self.object.id})


class OrganizerCenterView(EventAccessMixin, UpdateView):
    """
    Trang quản lý sự kiện: sửa thông tin, tạm ngưng bán, hủy sự kiện.
    Sửa thông tin cần quyền manage; hủy sự kiện chỉ chủ sự kiện.
    """
    access = 'manage'
    model = Event
    form_class = EventForm
    template_name = 'events/organizer_center.html'
    pk_url_kwarg = 'event_id'

    def get_object(self, queryset=None):
        return self.event

    def form_valid(self, form):
        # Nháp: sửa thẳng vào DB
        if self.object.status == Event.Status.DRAFT:
            messages.success(self.request, "Cập nhật thông tin thành công!")
            return super().form_valid(form)

        # Đã gửi duyệt / đang bán: lưu thay đổi chữ vào JSON để admin duyệt
        pending_data = {}
        for field in form.changed_data:
            value = form.cleaned_data[field]
            if isinstance(value, UploadedFile):
                continue  # ảnh không lưu được dạng JSON
            if hasattr(value, 'pk'):
                value = value.pk
            elif hasattr(value, 'isoformat'):
                value = value.isoformat()
            pending_data[field] = value

        if pending_data:
            event = Event.objects.get(pk=self.object.pk)  # bản gốc, không lấy bản form đã gán dữ liệu
            event.pending_update_data = {**(event.pending_update_data or {}), **pending_data}
            event.has_pending_update = True
            event.save(update_fields=['pending_update_data', 'has_pending_update'])
            messages.info(self.request, "Thay đổi đã được gửi admin duyệt. (Ảnh mới không được lưu ở chế độ này.)")
        return redirect(self.get_success_url())

    def post(self, request, *args, **kwargs):
        self.object = self.event
        action = request.POST.get('action')
        if not action:
            return super().post(request, *args, **kwargs)

        service = EventLifecycleService(self.event)
        if action == 'toggle_sales':
            try:
                service.toggle_sales_status()
                state = "đã tạm ngưng" if self.event.is_sales_paused else "đang mở bán"
                messages.success(request, f"Trạng thái bán vé: {state}.")
            except ValidationError as exc:
                messages.error(request, exc.messages[0])

        elif action == 'cancel_event':
            if not self.event.is_owner(request.user):
                messages.error(request, "Chỉ chủ sự kiện mới được hủy sự kiện.")
            elif self.event.status == Event.Status.CANCELED:
                messages.warning(request, "Sự kiện này đã bị hủy trước đó.")
            else:
                try:
                    count, total = cancel_event_and_refund(self.event)
                    messages.warning(request, f"Đã hủy sự kiện. Hoàn tiền {count} đơn ({total:,.0f}đ).")
                except ValidationError as exc:
                    messages.error(request, exc.messages[0])

        return redirect('events:organizer_center', event_id=self.event.id)

    def get_success_url(self):
        return reverse('events:organizer_center', kwargs={'event_id': self.event.id})


class EventTicketTypesView(EventAccessMixin, View):
    """Quản lý loại vé."""
    access = 'manage'

    def get(self, request, event_id):
        return render(request, 'events/organizer/ticket_types.html', {
            'event': self.event,
            'ticket_types': self.event.ticket_types.order_by('price'),
            'active_tab': 'tickets',
        })

    def post(self, request, event_id):
        if self.event.status in (Event.Status.CANCELED, Event.Status.COMPLETED):
            messages.error(request, "Không thể thêm loại vé cho sự kiện đã kết thúc hoặc đã hủy.")
            return redirect('events:organizer_tickets', event_id=self.event.id)
        form = TicketTypeForm(request.POST)
        if form.is_valid():
            form.save(event=self.event)
            messages.success(request, "Đã thêm loại vé thành công!")
        else:
            errors = "; ".join(f"{form.fields[f].label or f}: {e[0]}" for f, e in form.errors.items())
            messages.error(request, f"Không thêm được loại vé. {errors}")
        return redirect('events:organizer_tickets', event_id=self.event.id)


class EventSettingsView(EventAccessMixin, View):
    """Gửi duyệt / rút yêu cầu duyệt."""
    access = 'manage'

    def get(self, request, event_id):
        return render(request, 'events/organizer/settings.html', {
            'event': self.event,
            'active_tab': 'settings',
        })

    def post(self, request, event_id):
        action = request.POST.get('action')
        service = EventLifecycleService(self.event)
        try:
            if action == 'publish':
                service.send_to_review()
                messages.success(request, "Đã gửi yêu cầu duyệt sự kiện! Vui lòng chờ Admin xác nhận.")
            elif action in ('cancel', 'unpublish'):
                service.withdraw_review()
                messages.info(request, "Đã rút yêu cầu duyệt, sự kiện trở về trạng thái Nháp.")
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        return redirect('events:organizer_event_settings', event_id=self.event.id)


class EventStaffView(EventAccessMixin, View):
    """Quản lý nhân sự sự kiện. Chỉ chủ sự kiện được thêm/xóa thành viên."""
    access = 'owner'

    def get(self, request, event_id):
        return render(request, 'events/organizer/staff.html', {
            'event': self.event,
            'members': self.event.members.exclude(user=self.event.organizer).select_related('user'),
            'active_tab': 'staff',
        })

    def post(self, request, event_id):
        action = request.POST.get('action', 'add_member')
        if action == 'remove_member':
            deleted, _ = self.event.members.filter(pk=request.POST.get('member_id')).exclude(
                user=self.event.organizer).delete()
            if deleted:
                messages.success(request, "Đã xóa thành viên.")
            return redirect('events:organizer_staff', event_id=self.event.id)

        role = request.POST.get('role')
        if role not in EventMember.Role.values:
            messages.error(request, "Vai trò không hợp lệ.")
            return redirect('events:organizer_staff', event_id=self.event.id)

        key = (request.POST.get('email_or_username') or '').strip()
        user_to_add = User.objects.filter(Q(username=key) | Q(email__iexact=key)).first() if key else None
        if user_to_add is None:
            messages.error(request, "Không tìm thấy người dùng.")
        elif user_to_add == self.event.organizer:
            messages.warning(request, "Bạn đã là chủ sở hữu sự kiện này!")
        else:
            EventMember.objects.update_or_create(event=self.event, user=user_to_add, defaults={'role': role})
            messages.success(request, f"Đã thêm {user_to_add.username} với vai trò {EventMember.Role(role).label}.")
        return redirect('events:organizer_staff', event_id=self.event.id)


class OrganizerFinanceView(LoginRequiredMixin, View):
    """Ví của ban tổ chức: doanh thu, đã rút, đang chờ rút, số dư khả dụng."""

    @staticmethod
    def calculate_wallet(user):
        def total(qs):
            return qs.aggregate(s=Sum('amount'))['s'] or 0

        # Lọc theo khóa ngoại event của đơn: mỗi đơn chỉ được cộng một lần
        revenue = total(PaymentTransaction.objects.filter(
            status=PaymentTransaction.Status.SUCCESS, event__organizer=user))
        withdrawn = total(WithdrawalRequest.objects.filter(user=user, status=WithdrawalRequest.Status.APPROVED))
        pending = total(WithdrawalRequest.objects.filter(user=user, status=WithdrawalRequest.Status.PENDING))
        refunds = total(WalletTransaction.objects.filter(user=user, transaction_type=WalletTransaction.Type.REFUND))
        available = revenue + refunds - withdrawn - pending
        return revenue, withdrawn, pending, available

    def get(self, request):
        revenue, withdrawn, pending, available = self.calculate_wallet(request.user)
        return render(request, 'events/organizer/finance.html', {
            'total_revenue': revenue,
            'withdrawn': withdrawn,
            'pending': pending,
            'available_balance': available,
            'history': WithdrawalRequest.objects.filter(user=request.user).order_by('-created_at'),
        })

    def post(self, request):
        try:
            amount = int(request.POST.get('amount', 0))
        except (TypeError, ValueError):
            amount = 0

        user = request.user
        if not user.bank_account_number:
            messages.error(request, "Vui lòng cập nhật thông tin ngân hàng trước.")
            return redirect('users:profile')

        with transaction.atomic():
            # Khóa dòng user để hai yêu cầu rút cùng lúc không vượt số dư
            User.objects.select_for_update().get(pk=user.pk)
            available = self.calculate_wallet(user)[3]
            if amount <= 0:
                messages.error(request, "Số tiền rút không hợp lệ.")
            elif amount > available:
                messages.error(request, "Số dư khả dụng không đủ.")
            else:
                WithdrawalRequest.objects.create(
                    user=user, amount=amount, bank_info=f"{user.bank_name} - {user.bank_account_number}")
                messages.success(request, "Yêu cầu rút tiền đã được gửi.")
        return redirect('events:organizer_finance')
