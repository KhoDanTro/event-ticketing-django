from django.shortcuts import render, get_object_or_404, redirect
from django.views import View
from django.views.generic import CreateView, UpdateView, ListView, TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib import messages
from django.urls import reverse
from django.db import transaction
from django.db.models import Q, Sum
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import UploadedFile

# Import Models & Forms
from .models import Event, TicketType, EventMember, Category
from .forms import EventForm
from .services import EventSelectorService, EventLifecycleService

# Import Module Thanh toán (Xử lý trường hợp module chưa được cài đặt để tránh lỗi import)
try:
    from payments.models import PaymentTransaction, WithdrawalRequest, WalletTransaction
    from payments.services import BankingService
except ImportError:
    PaymentTransaction = None
    WithdrawalRequest = None
    WalletTransaction = None
    BankingService = None

User = get_user_model()

# 1. KHU VỰC PUBLIC (Khách hàng)

class HomeView(ListView):
    """
    Trang chủ: Hiển thị danh sách sự kiện công khai với bộ lọc.
    """
    model = Event
    template_name = 'events/home.html'
    context_object_name = 'events'
    paginate_by = 12

    def get_queryset(self):
        # Lấy danh sách sự kiện public (đang bán hoặc đã bán hết)
        queryset = EventSelectorService.get_public_events()

        # Bộ lọc tìm kiếm
        
        # 1. Tìm theo tên sự kiện
        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(name__icontains=search_query)

        # 2. Tìm theo danh mục
        category_id = self.request.GET.get('category')
        if category_id and category_id.isdigit():
            queryset = queryset.filter(category_id=category_id)

        # 3. Tìm theo địa điểm
        location_query = self.request.GET.get('location')
        if location_query:
            queryset = queryset.filter(
                Q(venue__name__icontains=location_query) | 
                Q(location__icontains=location_query)
            )
        
        return queryset

    def get_context_data(self, **kwargs):
        """Đưa thêm dữ liệu bộ lọc vào context để hiển thị trên giao diện"""
        context = super().get_context_data(**kwargs)
        context['categories'] = Category.objects.all()
        context['search_query'] = self.request.GET.get('q', '')
        # Lưu category hiện tại để highlight menu
        context['current_category'] = int(self.request.GET.get('category')) if self.request.GET.get('category') and self.request.GET.get('category').isdigit() else None
        return context


class EventDetailView(View):
    """
    Trang chi tiết sự kiện: Hiển thị thông tin và đặt vé.
    """
    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        
        # Lấy giá vé thấp nhất để hiển thị "Giá từ..."
        ticket_types = event.ticket_types.order_by('price')
        min_price = ticket_types.first().price if ticket_types.exists() else 0
        
        return render(request, 'events/event_detail.html', {
            'event': event,
            'min_price': min_price,
        })


# 2. KHU VỰC ORGANIZER (Ban tổ chức)

class MyEventsView(LoginRequiredMixin, TemplateView):
    """
    Dashboard: Danh sách các sự kiện của tôi.
    """
    template_name = 'events/my_events.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Service giúp phân loại sự kiện: Sắp tới, Nháp, Đã qua...
        grouped_events = EventSelectorService.get_user_events_grouped(self.request.user)
        context.update(grouped_events)
        return context


class EventCreateView(LoginRequiredMixin, CreateView):
    """
    Tạo sự kiện mới. Mặc định là bản nháp (DRAFT).
    """
    model = Event
    form_class = EventForm
    template_name = 'events/event_form_create.html'

    def form_valid(self, form):
        form.instance.organizer = self.request.user
        form.instance.status = Event.Status.DRAFT
        response = super().form_valid(form)
        
        # Tự động thêm người tạo vào danh sách thành viên quản lý
        EventMember.objects.create(
            event=self.object,
            user=self.request.user,
            role=EventMember.Role.ORGANIZER
        )
        return response

    def get_success_url(self):
        # Tạo xong chuyển hướng đến trang tạo vé
        return reverse('events:organizer_tickets', kwargs={'event_id': self.object.id})


class OrganizerCenterView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    """
    Trang quản lý chính (Dashboard sự kiện cụ thể).
    Xử lý: Cập nhật thông tin, Tạm ngưng bán, Hủy sự kiện.
    """
    model = Event
    form_class = EventForm
    template_name = 'events/organizer_center.html'
    pk_url_kwarg = 'event_id'

    def test_func(self):
        """Chỉ cho phép Organizer hoặc Staff truy cập"""
        event = self.get_object()
        return (event.organizer == self.request.user) or \
               (event.members.filter(user=self.request.user).exists())

    def handle_no_permission(self):
        return render(self.request, '403_forbidden.html', status=403)

    def form_valid(self, form):
        """
        Logic xử lý khi form được submit:
        1. Nếu sự kiện là NHÁP hoặc BỊ TỪ CHỐI: Cho phép sửa trực tiếp vào DB.
        2. Nếu sự kiện ĐANG BÁN hoặc CHỜ DUYỆT: Không sửa DB, lưu thay đổi vào JSON để Admin duyệt.
        """
        # Case 1: Sửa trực tiếp
        if str(self.object.status) == 'DRAFT' or str(self.object.status) == 'REJECTED':
            messages.success(self.request, "Cập nhật thông tin thành công!")
            return super().form_valid(form)

        # Case 2: Gửi duyệt thay đổi
        if not form.has_changed():
            return redirect(self.get_success_url())

        pending_data = {}
        for field in form.changed_data:
            value = form.cleaned_data[field]
            
            # QUAN TRỌNG: Bỏ qua file upload khi lưu vào JSON để tránh lỗi 'InMemoryUploadedFile not JSON serializable'
            if isinstance(value, UploadedFile):
                continue 
            
            # Serialize các kiểu dữ liệu đặc biệt (Date, UUID...)
            if hasattr(value, 'id'):
                value = value.id
            elif hasattr(value, 'isoformat'):
                value = value.isoformat()
            
            pending_data[field] = value

        if pending_data:
            # Merge với dữ liệu cũ đang chờ duyệt (nếu có)
            current_pending = self.object.pending_update_data or {}
            current_pending.update(pending_data)
            
            self.object.pending_update_data = current_pending
            self.object.has_pending_update = True
            
            # Chỉ update 2 trường này, KHÔNG save toàn bộ object
            self.object.save(update_fields=['pending_update_data', 'has_pending_update'])
            
            messages.info(self.request, "Thay đổi văn bản đã được gửi duyệt. (Lưu ý: Thay đổi về ảnh sẽ không được lưu trong chế độ này).")
            return redirect(self.get_success_url())
        
        return redirect(self.get_success_url())

    def post(self, request, *args, **kwargs):
        """Xử lý các nút bấm hành động (Action Buttons)"""
        self.object = self.get_object()
        action = request.POST.get('action')
        
        # Nếu không có action (là submit form sửa thông tin) -> chuyển cho form_valid
        if not action:
            return super().post(request, *args, **kwargs)

        service = EventLifecycleService(self.object)

        # Action: Tạm ngưng / Mở bán vé
        if action == 'toggle_sales':
            try:
                service.toggle_sales_status()
                status_msg = "đã tạm ngưng" if self.object.is_sales_paused else "đang mở bán"
                messages.success(request, f"Trạng thái bán vé: {status_msg}.")
            except Exception as e:
                messages.error(request, str(e))
            return redirect('events:organizer_center', event_id=self.object.id)

        # Action: Hủy sự kiện & Hoàn tiền tự động
        elif action == 'cancel_event':
            if self.object.status == Event.Status.CANCELED:
                messages.warning(request, "Sự kiện này đã bị hủy trước đó.")
                return redirect('events:organizer_center', event_id=self.object.id)

            if PaymentTransaction and BankingService:
                # Dùng transaction.atomic để đảm bảo an toàn dữ liệu tiền nong
                with transaction.atomic():
                    # 1. Đổi trạng thái sự kiện
                    service.cancel_event()

                    # 2. Tìm các giao dịch đã thanh toán
                    paid_orders = PaymentTransaction.objects.filter(
                        status='SUCCESS',
                        transaction_id__contains=f"EVENT:{self.object.id}"
                    )

                    refund_count = 0
                    total_refunded = 0

                    # 3. Hoàn tiền từng đơn
                    for order in paid_orders:
                        result = BankingService.process_refund(
                            order_id=order.order_id,
                            amount=order.amount,
                            customer_email=order.user.email if order.user else "Guest"
                        )

                        if result['success']:
                            order.status = 'REFUNDED'
                            order.save()
                            refund_count += 1
                            total_refunded += order.amount

                    msg = f"Đã hủy sự kiện. Hoàn tiền thành công cho {refund_count} đơn hàng ({total_refunded:,.0f}đ)."
                    messages.warning(request, msg)
            else:
                # Nếu không có module thanh toán, chỉ hủy sự kiện
                service.cancel_event()
                messages.warning(request, "Đã hủy sự kiện (Chưa tích hợp thanh toán).")
            
            return redirect('events:organizer_center', event_id=self.object.id)

        return super().post(request, *args, **kwargs)

    def get_success_url(self):
        return reverse('events:organizer_center', kwargs={'event_id': self.object.id})


class EventTicketTypesView(LoginRequiredMixin, View):
    """
    Quản lý Loại vé (Tạo/Sửa/Xóa vé)
    """
    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if event.organizer != request.user: 
            return render(request, '403_forbidden.html', status=403)
        
        ticket_types = event.ticket_types.all()
        return render(request, 'events/organizer/ticket_types.html', {
            'event': event,
            'ticket_types': ticket_types,
            'active_tab': 'tickets'
        })

    def post(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if event.organizer != request.user: 
            return render(request, '403_forbidden.html', status=403)

        # Xử lý tạo loại vé mới
        name = request.POST.get('name')
        price = request.POST.get('price')
        qty = request.POST.get('quantity')
        
        TicketType.objects.create(
            event=event, name=name, price=price, 
            total_quantity=qty, remaining_quantity=qty
        )
        messages.success(request, "Đã thêm loại vé thành công!")
        return redirect('events:organizer_tickets', event_id=event.id)


class EventSettingsView(LoginRequiredMixin, View):
    """
    Cài đặt nâng cao & Gửi yêu cầu duyệt (Publish)
    """
    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if event.organizer != request.user: 
            return render(request, '403_forbidden.html', status=403)
        
        return render(request, 'events/organizer/settings.html', {
            'event': event,
            'active_tab': 'settings'
        })
    
    def post(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        action = request.POST.get('action')
        service = EventLifecycleService(event)
        
        # Gửi duyệt: Chuyển DRAFT -> PENDING
        if action == 'publish':
            try:
                service.send_to_review()
                messages.success(request, "Đã gửi yêu cầu duyệt sự kiện! Vui lòng chờ Admin xác nhận.")
            except Exception as e:
                messages.error(request, str(e))
        
        # Hủy yêu cầu: Chuyển PENDING -> DRAFT
        elif action == 'unpublish':
            event.status = Event.Status.DRAFT
            event.save()
            messages.info(request, "Đã gỡ sự kiện về trạng thái Nháp.")
        
        return redirect('events:organizer_event_settings', event_id=event.id)


class EventStaffView(LoginRequiredMixin, View):
    """
    Quản lý nhân viên soát vé (Check-in Staff)
    """
    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if event.organizer != request.user: 
            return render(request, '403_forbidden.html', status=403)
        
        members = event.members.all().select_related('user')
        return render(request, 'events/organizer/staff.html', {
            'event': event,
            'members': members,
            'active_tab': 'staff'
        })

    def post(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if event.organizer != request.user: 
            return render(request, '403_forbidden.html', status=403)

        email_or_username = request.POST.get('email_or_username')
        role = request.POST.get('role')

        try:
            user_to_add = User.objects.get(
                Q(username=email_or_username) | Q(email=email_or_username)
            )
            if user_to_add == event.organizer:
                messages.warning(request, "Bạn đã là chủ sở hữu sự kiện này!")
            else:
                EventMember.objects.update_or_create(
                    event=event, user=user_to_add,
                    defaults={'role': role}
                )
                messages.success(request, f"Đã thêm {user_to_add.username} làm {role}!")

        except User.DoesNotExist:
            messages.error(request, "Không tìm thấy người dùng.")
        
        return redirect('events:organizer_staff', event_id=event.id)


class OrganizerFinanceView(LoginRequiredMixin, View):
    """
    Quản lý tài chính: Xem doanh thu và Rút tiền về ngân hàng
    """
    
    def _calculate_wallet(self, user):
        """Hàm helper tính toán số dư khả dụng"""
        if not PaymentTransaction:
            return 0, 0, 0, 0

        # Tổng doanh thu từ tất cả sự kiện của Organizer
        total_revenue = PaymentTransaction.objects.filter(
            status='SUCCESS',
            tickets__event__organizer=user 
        ).aggregate(Sum('amount'))['amount__sum'] or 0

        # Tổng tiền đã rút (Approved)
        withdrawn = WithdrawalRequest.objects.filter(
            user=user, status='APPROVED'
        ).aggregate(Sum('amount'))['amount__sum'] or 0
        
        # Tổng tiền đang chờ rút (Pending)
        pending = WithdrawalRequest.objects.filter(
            user=user, status='PENDING'
        ).aggregate(Sum('amount'))['amount__sum'] or 0
        
        # Tổng tiền hoàn lại (Refund)
        refund_income = WalletTransaction.objects.filter(
            user=user, transaction_type='REFUND'
        ).aggregate(Sum('amount'))['amount__sum'] or 0

        # Công thức: Số dư = (Thu + Hoàn) - Đã rút - Đang chờ rút
        available_balance = (total_revenue + refund_income) - withdrawn - pending
        
        return total_revenue, withdrawn, pending, available_balance

    def get(self, request):
        if not WithdrawalRequest:
            return render(request, 'events/organizer/finance.html', {'error': 'Payment module not loaded'})

        total_revenue, withdrawn, pending, available_balance = self._calculate_wallet(request.user)
        history = WithdrawalRequest.objects.filter(user=request.user).order_by('-created_at')

        return render(request, 'events/organizer/finance.html', {
            'total_revenue': total_revenue,
            'withdrawn': withdrawn,
            'pending': pending,
            'available_balance': available_balance,
            'history': history
        })

    def post(self, request):
        """Xử lý yêu cầu rút tiền"""
        if not WithdrawalRequest:
            return redirect('events:organizer_finance')

        try:
            amount = int(request.POST.get('amount', 0))
        except ValueError:
            amount = 0

        user = request.user
        _, _, _, available_balance = self._calculate_wallet(user)

        # Validate logic rút tiền
        if amount <= 0:
            messages.error(request, "Số tiền rút không hợp lệ.")
        elif amount > available_balance:
            messages.error(request, "Số dư khả dụng không đủ.")
        elif not user.bank_account_number:
            messages.error(request, "Vui lòng cập nhật thông tin ngân hàng trước.")
            return redirect('users:profile')
        else:
            # Tạo yêu cầu rút tiền
            bank_info = f"{user.bank_name} - {user.bank_account_number}"
            WithdrawalRequest.objects.create(user=user, amount=amount, bank_info=bank_info)
            messages.success(request, "Yêu cầu rút tiền đã được gửi.")
            
        return redirect('events:organizer_finance')