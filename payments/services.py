import os
import time
import json
import hmac
import hashlib
import urllib.parse
import requests
import uuid
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Any, Optional

from django.conf import settings
from django.db import transaction
from django.contrib.auth import get_user_model

# Import Models
from .models import WalletTransaction

# Import 3rd Party Libs
import stripe

# Setup Logger
logger = logging.getLogger(__name__)
User = get_user_model()

# CẤU HÌNH CỔNG THANH TOÁN
# Mọi khóa đọc từ biến môi trường (xem .env.example). Không ghi khóa vào mã nguồn.

# 1. Cấu hình chung
SITE_DOMAIN = getattr(settings, 'SITE_URL', "http://127.0.0.1:8000")

# 2. ZaloPay Sandbox
ZALOPAY_CONFIG = {
    "APP_ID": int(os.getenv("ZALOPAY_APP_ID", "0") or 0),
    "KEY1": os.getenv("ZALOPAY_KEY1", ""),
    "KEY2": os.getenv("ZALOPAY_KEY2", ""),
    "ENDPOINT": "https://sb-openapi.zalopay.vn/v2/create"
}

# 3. Stripe
stripe.api_key = os.getenv("STRIPE_SECRET_KEY", "")

# 4. VNPay Sandbox
VNPAY_CONFIG = {
    "TMN_CODE": os.getenv("VNPAY_TMN_CODE", ""),
    "HASH_SECRET": os.getenv("VNPAY_HASH_SECRET", ""),
    "URL": "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
}


# DATA CLASSES & INTERFACES

@dataclass
class PaymentRequest:
    order_id: str
    amount: float

@dataclass
class PaymentResponse:
    success: bool
    transaction_id: str
    message: str
    raw_response: Dict[str, Any]
    payment_url: Optional[str] = None

class IPaymentGateway(ABC):
    """Interface chung cho tất cả các cổng thanh toán (Strategy Pattern)"""
    @abstractmethod
    def process_payment(self, request: PaymentRequest) -> PaymentResponse:
        pass


# IMPLEMENTATION CÁC CỔNG THANH TOÁN

class ZaloPayAdapter(IPaymentGateway):
    def process_payment(self, request: PaymentRequest) -> PaymentResponse:
        config = ZALOPAY_CONFIG
        
        # Format order_id theo yêu cầu Zalo: YYMMDD_xxx
        # ZaloPay yêu cầu mã giao dịch phải là duy nhất mỗi ngày
        trans_id = f"{datetime.now().strftime('%y%m%d')}_{request.order_id}"
        
        order = {
            "app_id": config["APP_ID"],
            "app_user": "DjangoUser",
            "app_time": int(datetime.now().timestamp() * 1000),
            "amount": int(request.amount),
            "app_trans_id": trans_id,
            "bank_code": "",
            "embed_data": json.dumps({"redirecturl": f"{SITE_DOMAIN}/payments/success"}),
            "item": json.dumps([]),
            "description": f"Thanh toan don hang #{request.order_id}",
        }

        # Tạo chữ ký HMAC (Security Sign)
        data_to_hash = "{}|{}|{}|{}|{}|{}|{}".format(
            order["app_id"], order["app_trans_id"], order["app_user"],
            order["amount"], order["app_time"], order["embed_data"], order["item"]
        )
        order["mac"] = hmac.new(
            config["KEY1"].encode(), data_to_hash.encode(), hashlib.sha256
        ).hexdigest()

        try:
            response = requests.post(config["ENDPOINT"], json=order)
            result = response.json()
            
            if result.get("return_code") == 1:
                return PaymentResponse(
                    success=True,
                    transaction_id=trans_id,
                    message="Success",
                    raw_response=result,
                    payment_url=result.get("order_url")
                )
            else:
                logger.error(f"ZaloPay Error: {result}")
                return PaymentResponse(
                    success=False, 
                    transaction_id="", 
                    message=result.get("return_message", "Unknown Error"), 
                    raw_response=result
                )
        except Exception as e:
            logger.exception("ZaloPay Connection Error")
            return PaymentResponse(success=False, transaction_id="", message=str(e), raw_response={})


class StripeAdapter(IPaymentGateway):
    def process_payment(self, request: PaymentRequest) -> PaymentResponse:
        try:
            # Tạo Checkout Session trên Stripe
            checkout_session = stripe.checkout.Session.create(
                payment_method_types=['card'],
                line_items=[{
                    'price_data': {
                        'currency': 'vnd',
                        'product_data': {'name': f"Đơn hàng {request.order_id}"},
                        'unit_amount': int(request.amount),
                    },
                    'quantity': 1,
                }],
                mode='payment',
                success_url=f"{SITE_DOMAIN}/payments/success?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{SITE_DOMAIN}/payments/cancel",
                client_reference_id=request.order_id,
            )
            return PaymentResponse(
                success=True,
                transaction_id=checkout_session.id,
                message="Success",
                raw_response=checkout_session,
                payment_url=checkout_session.url
            )
        except Exception as e:
            logger.exception("Stripe Error")
            return PaymentResponse(success=False, transaction_id="", message=str(e), raw_response={})


class VNPayAdapter(IPaymentGateway):
    def process_payment(self, request: PaymentRequest) -> PaymentResponse:
        try:
            # Mã tham chiếu giao dịch (Unique per request)
            txn_ref = str(int(time.time()))
            
            vnp_Params = {
                "vnp_Version": "2.1.0",
                "vnp_Command": "pay",
                "vnp_TmnCode": VNPAY_CONFIG["TMN_CODE"],
                "vnp_Amount": int(request.amount) * 100, # VNPay yêu cầu nhân 100
                "vnp_CurrCode": "VND",
                "vnp_TxnRef": txn_ref,
                "vnp_OrderInfo": f"Thanh toan {request.order_id}",
                "vnp_OrderType": "other",
                "vnp_Locale": "vn",
                "vnp_ReturnUrl": f"{SITE_DOMAIN}/payments/success",
                "vnp_IpAddr": "127.0.0.1", # Có thể lấy IP thật từ request nếu cần
                "vnp_CreateDate": datetime.now().strftime('%Y%m%d%H%M%S'),
            }

            # Sắp xếp tham số để tạo hash
            inputData = sorted(vnp_Params.items())
            queryString = ""
            seq = 0
            for key, val in inputData:
                if seq == 1:
                    queryString = queryString + "&" + key + "=" + urllib.parse.quote_plus(str(val))
                else:
                    seq = 1
                    queryString = key + "=" + urllib.parse.quote_plus(str(val))

            # Tạo chữ ký bảo mật
            hashValue = hmac.new(
                VNPAY_CONFIG["HASH_SECRET"].encode('utf-8'), 
                queryString.encode('utf-8'), 
                hashlib.sha512
            ).hexdigest()

            payment_url = VNPAY_CONFIG["URL"] + "?" + queryString + "&vnp_SecureHash=" + hashValue

            return PaymentResponse(
                success=True,
                transaction_id=txn_ref,
                message="Success",
                raw_response={},
                payment_url=payment_url
            )
        except Exception as e:
            logger.exception("VNPay Error")
            return PaymentResponse(success=False, transaction_id="", message=str(e), raw_response={})


# FACTORY & FACADE (Điểm truy cập chính)

class PaymentGatewayFactory:
    """Factory Pattern để khởi tạo Adapter dựa trên tên provider"""
    @staticmethod
    def get_gateway(provider: str) -> IPaymentGateway:
        provider = provider.lower()
        if provider == 'zalopay': 
            return ZaloPayAdapter()
        elif provider == 'stripe': 
            return StripeAdapter()
        elif provider == 'vnpay': 
            return VNPayAdapter()
        else: 
            raise ValueError(f"Cổng thanh toán '{provider}' không được hỗ trợ")  

class PaymentFactory:
    """Facade Pattern giúp đơn giản hóa việc gọi thanh toán từ View"""
    @staticmethod
    def get_payment_result(order_info: Dict[str, Any]) -> Dict[str, str]:
        """
        Input: order_info {'order_id': '...', 'amount': 1000, 'provider': 'vnpay'}
        Output: {'url': '...', 'transaction_id': '...'}
        """
        req = PaymentRequest(
            order_id=order_info.get('order_id'),
            amount=order_info.get('amount')
        )
        provider = order_info.get('provider')
        
        gateway = PaymentGatewayFactory.get_gateway(provider)
        response = gateway.process_payment(req)
        
        if response.success:
            return {
                'url': response.payment_url,
                'transaction_id': response.transaction_id
            }
        else:
            raise Exception(f"Lỗi khởi tạo thanh toán: {response.message}")


class BankingService:
    """
    Service quản lý các nghiệp vụ ngân hàng giả lập (Hoàn tiền, Rút tiền)
    """
    
    @staticmethod
    def process_refund(order_id: str, amount: float, customer_email: str) -> Dict[str, Any]:
        """
        Xử lý hoàn tiền: 
        1. Giả lập kết nối ngân hàng
        2. Cộng tiền vào ví WalletTransaction
        """
        logger.info(f"[WALLET] Đang xử lý hoàn tiền đơn: {order_id}...")
        
        # Giả lập độ trễ mạng
        time.sleep(0.5) 

        try:
            # Atomic Transaction để đảm bảo tính toàn vẹn dữ liệu
            with transaction.atomic():
                # 1. Tìm user nhận tiền
                try:
                    user = User.objects.get(email=customer_email)
                except User.DoesNotExist:
                    logger.warning(f"[WALLET] Không tìm thấy user {customer_email}. Hoàn tiền dạng Guest.")
                    return {'success': True, 'ref_code': 'GUEST-REFUND-NO-WALLET'}

                # 2. Tạo giao dịch cộng tiền (REFUND)
                WalletTransaction.objects.create(
                    user=user,
                    amount=amount, 
                    transaction_type=WalletTransaction.Type.REFUND,
                    description=f"Hoàn tiền vé sự kiện (Đơn: {order_id})"
                )
                
                ref_code = f"REF-{uuid.uuid4().hex[:8].upper()}"
                logger.info(f"[WALLET] Cộng {amount:,.0f}đ vào ví {user.username}. Ref: {ref_code}")
                
                return {'success': True, 'ref_code': ref_code}
            
        except Exception as e:
            logger.error(f"[WALLET] Lỗi hoàn tiền: {str(e)}")
            return {'success': False, 'error': str(e)}

    @staticmethod
    def process_payout(bank_info: str, amount: float, organizer_name: str) -> Dict[str, Any]:
        """Xử lý chuyển khoản rút tiền cho Organizer"""
        logger.info(f"[PAYOUT] Lệnh chuyển khoản tới: {organizer_name} | {bank_info} | {amount:,.0f} VND")
        
        # Giả lập thời gian xử lý ngân hàng
        time.sleep(1.5) 
        
        ref_code = f"PAY-{uuid.uuid4().hex[:8].upper()}"
        logger.info(f"[PAYOUT] Thành công. Ref: {ref_code}")
        
        return {
            'success': True,
            'ref_code': ref_code
        }