from django.urls import path
from . import views

app_name = 'events'

urlpatterns = [
    # 1. PUBLIC ZONE (Dành cho Khách hàng)
    path('', views.HomeView.as_view(), name='home'),
    path('event/<uuid:event_id>/', views.EventDetailView.as_view(), name='event_detail'),

    # 2. ORGANIZER ZONE (Dành cho Ban tổ chức)
    
    # Quản lý chung
    path('my-events/', views.MyEventsView.as_view(), name='my_events'),
    path('organizer/create/', views.EventCreateView.as_view(), name='event_create'),
    path('organizer/finance/', views.OrganizerFinanceView.as_view(), name='organizer_finance'),

    # Dashboard Quản lý Chi tiết Sự kiện (Theo Event ID)
    
    # Tab 1: Thông tin chung (Tổng quan)
    path('organizer/event/<uuid:event_id>/', views.OrganizerCenterView.as_view(), name='organizer_center'),
    path('organizer/event/<uuid:event_id>/edit/', views.OrganizerCenterView.as_view(), name='event_update'),
    
    # Tab 2: Quản lý Vé & Sơ đồ
    path('organizer/event/<uuid:event_id>/tickets/', views.EventTicketTypesView.as_view(), name='organizer_tickets'),

    # Tab 3: Cài đặt & Gửi duyệt
    path('organizer/event/<uuid:event_id>/settings/', views.EventSettingsView.as_view(), name='organizer_event_settings'),
    
    # Tab 4: Quản lý Nhân sự (Staff)
    path('organizer/event/<uuid:event_id>/staff/', views.EventStaffView.as_view(), name='organizer_staff'),
]