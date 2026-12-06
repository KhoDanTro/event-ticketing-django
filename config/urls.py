from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views

urlpatterns = [
    # Trang quản trị mặc định của Django
    path('admin/', admin.site.urls),

    # Ứng dụng Sự kiện (Trang chủ)
    path('', include('events.urls')),

    # Ứng dụng Quản lý người dùng
    path('users/', include('users.urls')),
    path('auth/', include('users.urls')),

    # Hệ thống xác thực (Đăng nhập / Đăng xuất)
    path('login/', auth_views.LoginView.as_view(template_name='users/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),

    # Ứng dụng Đặt vé
    path('bookings/', include('bookings.urls')),

    # Ứng dụng Thanh toán
    path('payments/', include('payments.urls')),

    # Ứng dụng Báo cáo và Thống kê
    path('reports/', include('reports.urls')),

    # Cổng quản trị viên (Custom Admin Portal)
    path('portal/', include('core_admin.urls')),

    # Trình soạn thảo văn bản CKEditor
    path('ckeditor/', include('ckeditor_uploader.urls')),
]

# Cấu hình phục vụ file Media (Ảnh upload) trong môi trường Debug
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)