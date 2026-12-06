from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.views import View

from events.permissions import EventAccessMixin
from payments.models import OrderItem, PaymentTransaction


def event_report(event):
    """Số liệu báo cáo của một sự kiện (dùng cho trang báo cáo và test)."""
    paid = PaymentTransaction.objects.filter(event=event, status=PaymentTransaction.Status.SUCCESS)
    tickets = event.tickets.exclude(status='CANCELLED')
    total_tickets = tickets.count()
    checked_in = tickets.filter(status='CHECKED_IN').count()

    daily = (paid.annotate(day=TruncDate('paid_at'))
             .values('day').annotate(revenue=Sum('amount')).order_by('day'))

    # Doanh thu theo loại vé = sum(quantity * unit_price), tính trong Python cho gọn và dễ kiểm tra
    type_rows = {}
    for item in OrderItem.objects.filter(order__in=paid).select_related('ticket_type'):
        row = type_rows.setdefault(item.ticket_type_id, {
            'name': item.ticket_type.name,
            'capacity': item.ticket_type.total_quantity,
            'sold': 0, 'revenue': 0,
        })
        row['sold'] += item.quantity
        row['revenue'] += int(item.quantity * item.unit_price)
    for row in type_rows.values():
        row['sell_through'] = round(row['sold'] / row['capacity'] * 100, 1) if row['capacity'] else 0

    orders = PaymentTransaction.objects.filter(event=event).aggregate(
        total=Count('id'),
        success=Count('id', filter=Q(status=PaymentTransaction.Status.SUCCESS)),
    )

    return {
        'total_revenue': int(paid.aggregate(s=Sum('amount'))['s'] or 0),
        'total_tickets': total_tickets,
        'checked_in': checked_in,
        'checkin_rate': round(checked_in / total_tickets * 100, 1) if total_tickets else 0,
        'orders_total': orders['total'],
        'conversion_rate': round(orders['success'] / orders['total'] * 100, 1) if orders['total'] else 0,
        'labels': [d['day'].strftime('%d/%m') for d in daily if d['day']],
        'values': [int(d['revenue']) for d in daily if d['day']],
        'by_type': sorted(type_rows.values(), key=lambda r: -r['revenue']),
    }


class OrganizerReportView(EventAccessMixin, View):
    """Báo cáo doanh thu, vé, check-in cho ban tổ chức (quyền manage)."""
    access = 'manage'

    def get(self, request, event_id):
        data = event_report(self.event)
        return render(request, 'reports/report.html', {
            'event': self.event,
            'stats': data,
            # Truyền list trực tiếp cho json_script (trước đây json.dumps hai lần làm hỏng biểu đồ)
            'chart_labels': data['labels'],
            'chart_data': data['values'],
        })
