import json
import logging
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from events.models import Event
from payments.services import MAX_PER_TICKET_TYPE

from .models import Ticket

logger = logging.getLogger(__name__)


# 1. ĐẶT VÉ

class EventBookingView(View):
    def _get_event(self, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if not event.is_public:
            raise Http404("Sự kiện không tồn tại.")
        return event

    def get(self, request, event_id):
        event = self._get_event(event_id)
        return render(request, 'bookings/booking_page.html', {
            'event': event,
            'on_sale': event.is_on_sale,
            'max_per_type': MAX_PER_TICKET_TYPE,
            'ticket_types': event.ticket_types.filter(remaining_quantity__gt=0).order_by('price'),
        })

    def post(self, request, event_id):
        event = self._get_event(event_id)
        if not event.is_on_sale:
            messages.error(request, "Sự kiện hiện không mở bán vé.")
            return redirect('bookings:create', event_id=event_id)

        valid_ids = {str(pk) for pk in event.ticket_types.values_list('id', flat=True)}
        selected = []
        for key, value in request.POST.items():
            if not key.startswith('ticket_qty_'):
                continue
            t_id = key.removeprefix('ticket_qty_')
            try:
                qty = int(value)
            except ValueError:
                continue
            if t_id in valid_ids and qty > 0:
                selected.append(f"{t_id}-{qty}")

        if not selected:
            messages.warning(request, "Vui lòng chọn số lượng vé.")
            return redirect('bookings:create', event_id=event_id)

        # Kiểm tra chi tiết (tồn vé, giới hạn) nằm ở OrderService, chạy lại ở trang checkout
        query = urlencode({'event_id': str(event.id), 'items': ",".join(selected)})
        return redirect(f"{reverse('payments:checkout')}?{query}")


class CustomerTicketListView(LoginRequiredMixin, ListView):
    model = Ticket
    template_name = 'bookings/customer_tickets.html'
    context_object_name = 'tickets'
    paginate_by = 10

    def get_queryset(self):
        return Ticket.objects.filter(
            Q(user=self.request.user) | Q(order__user=self.request.user)
        ).select_related('event', 'ticket_type').order_by('-created_at')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['page_title'] = "Vé của tôi"
        return ctx


# 2. SOÁT VÉ

@login_required
def scanner_view(request):
    user_events = Event.objects.filter(
        Q(organizer=request.user) | Q(members__user=request.user)
    ).distinct().order_by('-start_time')
    return render(request, 'bookings/scanner.html', {'user_events': user_events})


def _scan_reply(success, message, error=None, **extra):
    return JsonResponse({'success': success, 'message': message, 'error': error, **extra})


@login_required
@require_POST
def process_scan(request):
    """API soát vé. Bật CSRF (JS gửi X-CSRFToken); khóa dòng vé để không check-in hai lần."""
    try:
        data = json.loads(request.body)
    except ValueError:
        return _scan_reply(False, 'Dữ liệu không hợp lệ.', 'Bad Request')

    raw_code = str(data.get('ticket_code', '')).strip()
    code = raw_code.rstrip('/').split('/')[-1]
    if not code:
        return _scan_reply(False, 'Mã vé rỗng.', 'No Input')

    with transaction.atomic():
        ticket = (Ticket.objects.select_for_update()
                  .select_related('event', 'ticket_type', 'user')
                  .filter(ticket_code__iexact=code).first())

        if ticket is None:
            # escape: nội dung QR do người ngoài tạo, không được chèn thẳng vào HTML
            return _scan_reply(False, f'❌ Không tìm thấy vé: {escape(code[:64])}', 'Not Found')

        if not ticket.event.can_scan(request.user):
            return _scan_reply(False, '🚫 Bạn không có quyền soát vé sự kiện này!', 'Unauthorized')

        if ticket.status == 'CHECKED_IN':
            when = timezone.localtime(ticket.checkin_at).strftime("%H:%M %d/%m") if ticket.checkin_at else "trước đó"
            return _scan_reply(False, f'⚠️ VÉ ĐÃ SỬ DỤNG!<br>Lúc: {when}', 'Duplicate')

        if ticket.status != 'PAID':
            return _scan_reply(False, '⛔ VÉ KHÔNG HỢP LỆ (đã hủy hoặc chưa thanh toán)!', 'Invalid')

        ticket.status = 'CHECKED_IN'
        ticket.checkin_at = timezone.now()
        ticket.save(update_fields=['status', 'checkin_at', 'updated_at'])

    customer = ticket.customer_name or (ticket.user.get_full_name() if ticket.user else "Khách vãng lai")
    return _scan_reply(
        True, 'Check-in thành công!',
        customer=escape(customer),
        event_name=escape(ticket.event.name),
        seat=escape(ticket.seat_number or 'Tự do'),
        type=escape(ticket.ticket_type.name if ticket.ticket_type else ''),
        checkin_time=timezone.localtime(ticket.checkin_at).strftime("%H:%M:%S"),
        ticket_code=ticket.ticket_code,
    )
