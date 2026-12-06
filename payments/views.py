import json
import logging
import uuid

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from bookings.models import Ticket
from events.models import Event

from .gateways import PaymentError, detect_provider, get_gateway
from .models import PaymentTransaction
from .services import OrderError, OrderService

logger = logging.getLogger(__name__)


# Giao diện người dùng

class CheckoutView(LoginRequiredMixin, View):
    """Trang xác nhận giỏ vé và chọn cổng thanh toán. Giá luôn lấy lại từ DB."""

    def get(self, request):
        event_id = request.GET.get("event_id", "")
        items_str = request.GET.get("items", "")
        event = Event.objects.filter(pk=event_id).first() if _is_uuid(event_id) else None
        if event is None:
            return _error(request, "Không tìm thấy sự kiện.", status=404)
        try:
            lines = OrderService.validate_cart(event, items_str)
        except OrderError as exc:
            return _error(request, str(exc))
        cart_items = [{
            "name": line.ticket_type.name,
            "price": line.ticket_type.price,
            "quantity": line.quantity,
            "subtotal": line.subtotal,
        } for line in lines]
        return render(request, "payments/checkout.html", {
            "event": event,
            "cart_items": cart_items,
            "seats_str": items_str,
            "total_amount": sum(line.subtotal for line in lines),
        })


class PaymentSuccessView(View):
    """
    Cổng thanh toán chuyển khách về đây. Chỉ phát vé khi chữ ký hợp lệ và cổng
    báo đã thanh toán; tham số tự gõ trên URL không có tác dụng.
    """

    def get(self, request):
        provider = detect_provider(request.GET)
        if provider is None:
            return _error(request, "Không tìm thấy mã tham chiếu giao dịch.")

        result = get_gateway(provider).verify_return(request.GET)
        if not result.valid:
            logger.warning("Chữ ký không hợp lệ ở trang success (%s): %s", provider, dict(request.GET))
            return _error(request, "Không xác thực được giao dịch.", status=400)

        order = OrderService.confirm_payment(result)
        if order is None:
            return _error(request, "Không tìm thấy đơn hàng trong hệ thống.", status=404)

        if order.status == PaymentTransaction.Status.SUCCESS:
            tickets = Ticket.objects.filter(order=order).select_related("ticket_type")
            return render(request, "payments/success.html",
                          {"order": order, "event": order.event, "tickets": tickets})
        if order.status == PaymentTransaction.Status.REFUNDED:
            return _error(request, order.note or "Đơn đã được hoàn tiền.")
        return render(request, "payments/cancel.html", {"order": order})


class PaymentCancelView(View):
    def get(self, request):
        return render(request, "payments/cancel.html")


class PaymentErrorView(View):
    def get(self, request):
        # Không hiển thị thông điệp lấy từ URL (tránh giả mạo nội dung)
        return _error(request, "Giao dịch thất bại.", status=200)


# API

@login_required
@require_POST
def create_payment(request):
    """Tạo đơn và trả về link thanh toán. CSRF bật mặc định (JS gửi X-CSRFToken)."""
    try:
        data = json.loads(request.body)
    except ValueError:
        return JsonResponse({"error": "Dữ liệu gửi lên không hợp lệ."}, status=400)

    event_id = str(data.get("event_id", ""))
    if not _is_uuid(event_id):
        return JsonResponse({"error": "Thiếu thông tin sự kiện."}, status=400)
    event = get_object_or_404(Event, pk=event_id)

    provider = str(data.get("provider", "")).lower()
    try:
        gateway = get_gateway(provider)
        lines = OrderService.validate_cart(event, data.get("items", ""))
    except (OrderError, PaymentError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    order = OrderService.create_order(request.user, event, lines, provider)
    try:
        url, provider_ref = gateway.create(order, request)
    except PaymentError as exc:
        order.status = PaymentTransaction.Status.FAILED
        order.note = str(exc)[:255]
        order.save(update_fields=["status", "note"])
        logger.error("Tạo thanh toán thất bại cho đơn %s: %s", order.order_id, exc)
        return JsonResponse({"error": "Không tạo được giao dịch với cổng thanh toán."}, status=502)

    order.provider_ref = provider_ref
    order.save(update_fields=["provider_ref"])
    return JsonResponse({"url": url, "order_id": order.order_id})


# Webhook / IPN (server-to-server, không có cookie nên miễn CSRF; xác thực bằng chữ ký)

@csrf_exempt
@require_GET
def vnpay_ipn(request):
    result = get_gateway("vnpay").verify_webhook(request)
    if not result.valid:
        return JsonResponse({"RspCode": "97", "Message": "Invalid signature"})
    order = PaymentTransaction.objects.filter(order_id=result.order_id).first()
    if order is None:
        return JsonResponse({"RspCode": "01", "Message": "Order not found"})
    if result.amount is not None and int(result.amount) != int(order.amount):
        return JsonResponse({"RspCode": "04", "Message": "Invalid amount"})
    if order.status != PaymentTransaction.Status.PENDING:
        return JsonResponse({"RspCode": "02", "Message": "Order already confirmed"})
    OrderService.confirm_payment(result)
    return JsonResponse({"RspCode": "00", "Message": "Confirm Success"})


@csrf_exempt
@require_POST
def zalopay_callback(request):
    result = get_gateway("zalopay").verify_webhook(request)
    if not result.valid:
        return JsonResponse({"return_code": -1, "return_message": "mac not equal"})
    OrderService.confirm_payment(result)
    return JsonResponse({"return_code": 1, "return_message": "success"})


@csrf_exempt
@require_POST
def stripe_webhook(request):
    result = get_gateway("stripe").verify_webhook(request)
    if not result.valid:
        return HttpResponse(status=400)
    if result.order_id:
        OrderService.confirm_payment(result)
    return HttpResponse(status=200)


# Tiện ích

def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _error(request, message, status=400):
    return render(request, "payments/error.html", {"error": message}, status=status)
