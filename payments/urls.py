from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = 'payments'

urlpatterns = [
    # 1. Điều hướng gốc: Chuyển về trang chủ nếu vào /payments/
    path('', RedirectView.as_view(pattern_name='events:home'), name='payments_root'),

    # 2. Các trang giao diện người dùng
    path('checkout/', views.CheckoutView.as_view(), name='checkout'),
    path('success/', views.PaymentSuccessView.as_view(), name='payment_success'),
    path('cancel/', views.PaymentCancelView.as_view(), name='payment_cancel'),
    path('error/', views.PaymentErrorView.as_view(), name='payment_error'),

    # 3. API nội bộ (Frontend gọi để lấy link thanh toán)
    path('api/create/', views.create_payment, name='create_payment'),

    # 4. Webhook nhận phản hồi từ cổng thanh toán
    path('webhook/zalopay/', views.zalopay_callback, name='zalopay_webhook'),
    path('webhook/stripe/', views.stripe_webhook, name='stripe_webhook'),
    path('webhook/vnpay/', views.vnpay_ipn, name='vnpay_ipn'),
]
