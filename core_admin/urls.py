from django.urls import path
from . import views

app_name = 'core_admin'

urlpatterns = [
    # Dashboard tổng quan
    path('', views.AdminDashboardView.as_view(), name='dashboard'),
    
    # Quản lý Sự kiện
    path('events/', views.EventManagementView.as_view(), name='event_list'),
    path('events/<uuid:event_id>/action/', views.EventActionView.as_view(), name='event_action'),
    path('events/<uuid:event_id>/review-update/', views.admin_review_update, name='review_update'),
    
    # Quản lý Người dùng
    path('users/', views.UserManagementView.as_view(), name='users'),
    path('users/<int:user_id>/action/', views.UserActionView.as_view(), name='user_action'),
    
    # Quản lý Tài chính (Duyệt rút tiền)
    path('finance/', views.FinanceView.as_view(), name='finance'),
    path('finance/<int:request_id>/action/', views.WithdrawalActionView.as_view(), name='payout_action'),
]