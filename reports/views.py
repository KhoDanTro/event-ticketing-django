import json
from django.shortcuts import render, get_object_or_404
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum
from django.db.models.functions import TruncDate
from django.core.exceptions import PermissionDenied

# Import Models
from events.models import Event

# Xử lý trường hợp app payments chưa được cài đặt
try:
    from payments.models import PaymentTransaction
except ImportError:
    PaymentTransaction = None

class OrganizerReportView(LoginRequiredMixin, View):
    """
    View hiển thị báo cáo thống kê doanh thu và vé cho Organizer.
    """
    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        
        # Kiểm tra quyền sở hữu sự kiện
        if event.organizer != request.user:
            return render(request, '403_forbidden.html', status=403)

        # 1. Thống kê vé
        # Lưu ý: Cần đảm bảo model Ticket có related_name='tickets'
        total_tickets = event.tickets.count() 
        checked_in_tickets = event.tickets.filter(status='CHECKED_IN').count() # Hoặc filter(is_used=True) tùy model
        
        # 2. Tính toán doanh thu
        total_revenue = 0
        dates = []
        revenues = []

        if PaymentTransaction:
            # Lọc các giao dịch thành công liên quan đến event_id
            # Lưu ý: Do ta lưu event_id trong transaction_id dạng metadata "EVENT:UUID"
            revenue_qs = PaymentTransaction.objects.filter(
                status='SUCCESS', 
                transaction_id__contains=f"EVENT:{event.id}"
            )
            
            # Tính tổng doanh thu toàn thời gian
            agg_data = revenue_qs.aggregate(total=Sum('amount'))
            total_revenue = agg_data['total'] or 0

            # Tính doanh thu theo ngày để vẽ biểu đồ
            daily_stats = revenue_qs.annotate(
                date=TruncDate('created_at')
            ).values('date').annotate(
                daily_revenue=Sum('amount')
            ).order_by('date')

            # Chuẩn bị dữ liệu cho Chart.js
            dates = [item['date'].strftime('%d/%m') for item in daily_stats]
            revenues = [float(item['daily_revenue']) for item in daily_stats]

        # 3. Tính tỷ lệ Check-in (tránh lỗi chia cho 0)
        checkin_rate = 0
        if total_tickets > 0:
            checkin_rate = round((checked_in_tickets / total_tickets * 100), 1)

        context = {
            'event': event,
            'stats': {
                'total_revenue': total_revenue,
                'total_tickets': total_tickets,
                'checked_in': checked_in_tickets,
                'checkin_rate': checkin_rate
            },
            # Serialize dữ liệu biểu đồ sang JSON string để template dùng
            'chart_labels': json.dumps(dates),
            'chart_data': json.dumps(revenues),
        }
        
        return render(request, 'reports/report.html', context)