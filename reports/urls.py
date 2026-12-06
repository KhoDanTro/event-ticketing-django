from django.urls import path

from . import views

app_name = 'reports'

urlpatterns = [
    # Dashboard báo cáo doanh thu & hiệu quả sự kiện (Dành cho Organizer)
    path('event/<uuid:event_id>/', views.OrganizerReportView.as_view(), name='event_dashboard'),
]
