import json
import logging
import uuid
import traceback
import stripe
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.db import transaction
from django.db.models import Q
from django.contrib.auth.mixins import LoginRequiredMixin

# Import Models
from events.models import Event, TicketType
from bookings.models import Ticket
from .models import PaymentTransaction
from .services import PaymentFactory

# Setup Logger
logger = logging.getLogger(__name__)

# Cấu hình Stripe
stripe.api_key = settings.STRIPE_CONFIG['SECRET_KEY']


# Service Logic

class TicketService:
    """Service chuyên biệt để xử lý logic vé"""
    
    @staticmethod
    def calculate_total_amount(items_str):
        """
        Tính tổng tiền Server-side để bảo mật.
        Input: "TICKET_ID-QTY, TICKET_ID-QTY"
        Output: Total Amount (VND)
        """
        total = 0
        if not items_str: return 0
        
        try:
            raw_items = items_str.split(',')
            for item in raw_items:
                if not item.strip(): continue
                parts = item.strip().rsplit('-', 1)
                if len(parts) == 2:
                    t_id, qty = parts[0], int(parts[1])
                    # Lấy giá từ DB, không tin tưởng client
                    ticket_type = TicketType.objects.get(pk=t_id)
                    total += ticket_type.price * qty
            return total
        except Exception as e:
            logger.error(f"Error calculating amount: {e}")
            return 0

    @staticmethod
    def create_tickets(order, event, items_str):
        """Tạo vé trong Database dựa trên chuỗi items"""
        created_tickets = []
        if not items_str: return created_tickets
        
        logger.info(f"Start creating tickets for Order {order.order_id}")

        try:
            with transaction.atomic(): # Đảm bảo toàn vẹn dữ liệu
                raw_items = items_str.split(',')
                for item in raw_items:
                    item = item.strip()
                    if not item: continue
                    
                    parts = item.rsplit('-', 1)
                    if len(parts) != 2: continue
                    
                    t_id, qty_str = parts
                    qty = int(qty_str)
                    
                    try:
                        ticket_type = TicketType.objects.get(pk=t_id)
                        
                        # Trừ số lượng vé còn lại (nếu có quản lý quota)
                        if ticket_type.remaining_quantity < qty:
                            logger.warning(f"Not enough tickets for {ticket_type.name}")
                            continue

                        ticket_type.remaining_quantity -= qty
                        ticket_type.save()

                        # Tạo từng vé
                        for _ in range(qty):
                            # Format mã vé: EVENTID-UUID (VD: A1B2-X7Y8Z9)
                            code = f"{event.id.hex[:4].upper()}-{uuid.uuid4().hex[:6].upper()}"
                            
                            ticket = Ticket.objects.create(
                                event=event,
                                ticket_type=ticket_type,
                                order=order,
                                user=order.user,
                                ticket_code=code,
                                status='PAID',
                                customer_name=order.user.username if order.user else "Guest",
                                customer_email=order.user.email if order.user else "guest@example.com"
                            )
                            created_tickets.append(ticket)
                            
                    except TicketType.DoesNotExist:
                        logger.error(f"TicketType {t_id} not found")

        except Exception as e:
            logger.critical(f"Failed to create tickets: {e}")
            traceback.print_exc()
            
        return created_tickets


# Views Giao diện người dùng

class CheckoutView(View):
    def get(self, request):
        event_id = request.GET.get('event_id')
        items_str = request.GET.get('items') or request.GET.get('seats', '')

        if not event_id or not items_str:
            return render(request, 'payments/error.html', {'error': 'Thiếu thông tin vé.'})
            
        event = get_object_or_404(Event, pk=event_id)
        
        if event.is_sales_paused:
            return render(request, 'payments/error.html', {'error': 'Sự kiện đang tạm ngưng bán vé.'})
        
        # Parse items để hiển thị và tính tiền lại (Validation)
        cart_items = []
        total_amount = 0
        
        try:
            raw_items = items_str.split(',')
            for item in raw_items:
                parts = item.strip().rsplit('-', 1)
                if len(parts) == 2:
                    t_id, qty = parts[0], int(parts[1])
                    tt = TicketType.objects.get(pk=t_id)
                    sub = tt.price * qty
                    total_amount += sub
                    cart_items.append({
                        'name': tt.name, 
                        'price': tt.price, 
                        'quantity': qty, 
                        'subtotal': sub
                    })
        except Exception as e:
            logger.error(f"Checkout Parse Error: {e}")
            return render(request, 'payments/error.html', {'error': 'Dữ liệu vé không hợp lệ.'})

        return render(request, 'payments/checkout.html', {
            'event': event, 
            'cart_items': cart_items,
            'seats_str': items_str, # Chuỗi raw để gửi xuống JS
            'total_amount': total_amount
        })


class PaymentSuccessView(View):
    def get(self, request):
        # Thu thập mã giao dịch từ các nguồn (VNPay, Stripe, Zalo)
        vnp_ref = request.GET.get('vnp_TxnRef')
        stripe_session_id = request.GET.get('session_id')
        txn_ref = vnp_ref or stripe_session_id or request.GET.get('app_trans_id')
        
        logger.info(f"Payment Success View Triggered with Ref: {txn_ref}")

        if not txn_ref:
            return render(request, 'payments/error.html', {'error': "Không tìm thấy mã tham chiếu giao dịch."})

        # Tìm Transaction trong DB
        order = PaymentTransaction.objects.filter(
            Q(order_id=txn_ref) | Q(transaction_id__icontains=txn_ref)
        ).first()

        # Fallback: Stripe Session Lookup (Nếu webhook chưa chạy kịp)
        if not order and stripe_session_id:
            try:
                session = stripe.checkout.Session.retrieve(stripe_session_id)
                client_ref = session.client_reference_id
                order = PaymentTransaction.objects.filter(order_id=client_ref).first()
                if order:
                    # Update transaction_id để lần sau tìm thấy nhanh hơn
                    order.transaction_id = f"{order.transaction_id}|STRIPE_SESSION:{stripe_session_id}"
                    order.save()
            except Exception:
                pass

        if not order:
            return render(request, 'payments/error.html', {'error': "Không tìm thấy đơn hàng trong hệ thống."})

        # Parse Metadata từ transaction_id (ITEMS:..., EVENT:...)
        items_str = ""
        event_id = None
        
        if order.transaction_id:
            parts = order.transaction_id.split('|')
            for part in parts:
                if part.startswith("ITEMS:") or part.startswith("SEATS:"):
                    items_str = part.split(':', 1)[1]
                elif part.startswith("EVENT:"):
                    event_id = part.split(':', 1)[1]
        
        event = Event.objects.filter(pk=event_id).first()
        tickets = []

        # Xử lý Logic Vé (Self-Healing)
        if order.status != 'SUCCESS':
            # Case A: Cổng thanh toán redirect về nhưng Webhook chưa tới -> Force Update
            logger.info("Order status not SUCCESS, updating now...")
            order.status = 'SUCCESS'
            order.save()
            tickets = TicketService.create_tickets(order, event, items_str)
        else:
            # Case B: Đã SUCCESS (do Webhook chạy trước), kiểm tra xem vé có chưa
            tickets = Ticket.objects.filter(order=order)
            if not tickets.exists():
                logger.warning("Order SUCCESS but no tickets found. Regenerating...")
                tickets = TicketService.create_tickets(order, event, items_str)

        return render(request, 'payments/success.html', {
            'order': order, 
            'event': event,
            'tickets': tickets
        })


class PaymentCancelView(View):
    def get(self, request):
        return render(request, 'payments/cancel.html')


class PaymentErrorView(View):
    def get(self, request):
        error_msg = request.GET.get('error', 'Giao dịch thất bại.')
        return render(request, 'payments/error.html', {'error': error_msg})


# API Endpoints

@csrf_exempt
@require_POST
def create_payment(request):
    """API Tạo link thanh toán"""
    try:
        data = json.loads(request.body)
        order_id = data.get('order_id')
        # amount_client = data.get('amount') # KHÔNG DÙNG CÁI NÀY ĐỂ TÍNH TIỀN
        provider = data.get('provider')
        event_id = data.get('event_id')
        items_str = data.get('items') or data.get('seats')

        if not items_str or not event_id:
            return JsonResponse({'error': 'Thiếu thông tin vé.'}, status=400)

        # Bảo mật: Tính lại tiền trên Server
        real_amount = TicketService.calculate_total_amount(items_str)
        
        if real_amount <= 0:
            return JsonResponse({'error': 'Giá trị đơn hàng không hợp lệ.'}, status=400)

        event = Event.objects.get(pk=event_id)

        # Gọi Factory lấy Link thanh toán
        result = PaymentFactory.get_payment_result({
            'order_id': order_id,
            'amount': real_amount, # Dùng số tiền thật
            'provider': provider,
            'order_desc': f"Thanh toan ve {event.name}",
            'client_reference_id': order_id 
        })
        
        payment_url = result['url']
        provider_ref = result.get('transaction_id', '')

        # Lưu Metadata (Items, Event) vào transaction_id để dùng lại ở trang Success
        meta_data = f"ITEMS:{items_str}|EVENT:{event_id}|PROVIDER_REF:{provider_ref}"
        
        PaymentTransaction.objects.create(
            user=request.user if request.user.is_authenticated else None,
            order_id=order_id,
            amount=real_amount,
            provider=provider,
            status='PENDING',
            transaction_id=meta_data 
        )
        
        return JsonResponse({'url': payment_url})

    except Exception as e:
        logger.error(f"Create Payment Error: {e}")
        return JsonResponse({'error': str(e)}, status=500)


# Webhooks

@csrf_exempt
def momo_ipn_callback(request): return JsonResponse({}, status=204)

@csrf_exempt
def zalopay_callback(request): return JsonResponse({"return_code": 1, "return_message": "Success"})

@csrf_exempt
def vnpay_ipn(request): return JsonResponse({"RspCode": "00", "Message": "Confirm Success"})

@csrf_exempt
def stripe_webhook(request): return HttpResponse(status=200)