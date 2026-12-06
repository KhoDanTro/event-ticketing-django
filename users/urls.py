from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

app_name = 'users'

urlpatterns = [
    # Đăng ký
    path('register/', views.register, name='register'),
    
    # Đăng nhập
    # redirect_authenticated_user=True: Nếu đã login thì tự chuyển về trang chủ
    path('login/', auth_views.LoginView.as_view(
        template_name='users/login.html',
        redirect_authenticated_user=True
    ), name='login'),
    
    # Đăng xuất
    # Lưu ý: Django 5.0 yêu cầu Logout phải là POST request (đã xử lý trong base.html)
    path('logout/', auth_views.LogoutView.as_view(
        next_page='users:login'
    ), name='logout'),

    # Hồ sơ cá nhân
    path('profile/', views.OrganizerProfileView.as_view(), name='profile'),
]