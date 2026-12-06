import json
import re
import logging
from django.shortcuts import render, get_object_or_404, redirect
from django.views import View
from django.views.generic import ListView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
from django.utils import timezone
from django.db.models import Q
from django.urls import reverse
from django.contrib import messages

from .models import Ticket
from events.models import Event, TicketType

logger = logging.getLogger(__name__)


# 1. ĐẶT VÉ (Booking Flow)

class EventBookingView(View):
    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        
        ticket_types = event.ticket_types.filter(remaining_quantity__gt=0).order_by('price')
        
        return render(request, 'bookings/booking_page.html', {
            'event': event,
            'ticket_types': ticket_types
        })

    def post(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        selected_items = []
        
        for key, value in request.POST.items():
            if key.startswith('ticket_qty_'):
                try:
                    t_id = key.split('ticket_qty_')[1]
                    qty = int(value)
                    
                    if qty > 0:
                        tt = TicketType.objects.get(pk=t_id)
                        if tt.remaining_quantity < qty:
                            messages.error(request, f"Vé '{tt.name}' chỉ còn {tt.remaining_quantity} vé.")
                            return redirect('bookings:create', event_id=event_id)
                        
                        selected_items.append(f"{t_id}-{qty}")
                except (ValueError, TicketType.DoesNotExist):
                    continue
        
        if not selected_items:
            messages.warning(request, "Vui lòng chọn số lượng vé.")
            return redirect('bookings:create', event_id=event_id)
            
        items_str = ",".join(selected_items)
        checkout_url = reverse('payments:checkout')
        return redirect(f"{checkout_url}?event_id={event_id}&items={items_str}")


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


# 2. SOÁT VÉ (Scanner Logic)

@login_required
def scanner_view(request):
    user_events = Event.objects.filter(
        Q(organizer=request.user) | Q(members__user=request.user)
    ).distinct().order_by('-start_time')
    
    return render(request, 'bookings/scanner.html', {
        'user_events': user_events
    })


@csrf_exempt
@require_POST
@login_required
def process_scan(request):
    try:
        data = json.loads(request.body)
        raw_code = str(data.get('ticket_code', '')).strip()
        
        scan_input = raw_code.rstrip('/').split('/')[-1] if '/' in raw_code else raw_code

        if not scan_input:
            return JsonResponse({'success': False, 'message': 'Mã vé rỗng.', 'error': 'No Input'})

        ticket = Ticket.objects.select_related('event', 'ticket_type', 'user').filter(ticket_code__iexact=scan_input).first()

        if not ticket:
            return JsonResponse({
                'success': False, 
                'message': f'❌ Không tìm thấy vé: {scan_input}',
                'error': 'Not Found'
            })

        is_organizer = (ticket.event.organizer == request.user)
        is_staff = ticket.event.members.filter(user=request.user).exists()
        
        if not (is_organizer or is_staff):
            return JsonResponse({
                'success': False, 
                'message': '🚫 Bạn không có quyền soát vé sự kiện này!', 
                'error': 'Unauthorized'
            })

        if ticket.status == 'CHECKED_IN' or ticket.is_used:
            time_str = ticket.checkin_at.strftime("%H:%M %d/%m") if ticket.checkin_at else "Trước đó"
            return JsonResponse({
                'success': False,
                'message': f'⚠️ VÉ ĐÃ SỬ DỤNG!<br>Lúc: {time_str}',
                'error': 'Duplicate'
            })
            
        if ticket.status == 'CANCELLED':
             return JsonResponse({
                 'success': False, 
                 'message': '⛔ VÉ ĐÃ BỊ HỦY!', 
                 'error': 'Cancelled'
             })

        ticket.is_used = True
        ticket.status = 'CHECKED_IN'
        ticket.checkin_at = timezone.now()
        ticket.save()

        customer_name = ticket.customer_name or (ticket.user.get_full_name() if ticket.user else "Khách vãng lai")

        return JsonResponse({
            'success': True,
            'message': 'Check-in thành công!',
            'customer': customer_name,
            'event_name': ticket.event.name,
            'seat': ticket.seat_number or 'Tự do',
            'type': ticket.ticket_type.name,
            'checkin_time': timezone.now().strftime("%H:%M:%S"),
            'ticket_code': ticket.ticket_code
        })

    except Exception as e:
        logger.error(f"[SCANNER ERROR] {e}")
        return JsonResponse({'success': False, 'message': 'Lỗi hệ thống', 'error': str(e)})