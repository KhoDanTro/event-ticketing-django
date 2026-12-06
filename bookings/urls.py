from django.urls import path
from . import views

app_name = 'bookings'

urlpatterns = [
    # Đường dẫn dành cho khách hàng
    path(
        'booking/<uuid:event_id>/', 
        views.EventBookingView.as_view(), 
        name='create'
    ),
    path(
        'my-tickets/', 
        views.CustomerTicketListView.as_view(), 
        name='customer_tickets'
    ),

    # Đường dẫn dành cho nhân viên và ban tổ chức
    path(
        'scanner/', 
        views.scanner_view, 
        name='scanner'
    ),

    # Các API xử lý AJAX
    path(
        'api/process-scan/', 
        views.process_scan, 
        name='process_scan'
    ),
]