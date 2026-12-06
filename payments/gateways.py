"""
Các cổng thanh toán (Strategy pattern).

Mỗi cổng làm 3 việc:
  1. create(order, request)        -> tạo link thanh toán, trả về (url, provider_ref)
  2. verify_return(params)         -> kiểm tra chữ ký/trạng thái khi cổng chuyển hướng khách về
  3. verify_webhook(request)       -> kiểm tra thông báo server-to-server (IPN/callback/webhook)

Không bước nào tin dữ liệu chưa ký: đơn chỉ được coi là đã thanh toán khi
chữ ký hợp lệ VÀ cổng báo giao dịch thành công VÀ số tiền khớp đơn.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime

import requests
import stripe
from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass
class VerifyResult:
    valid: bool                  # chữ ký hợp lệ
    paid: bool = False           # cổng báo đã thanh toán thành công
    order_id: str = ""           # mã đơn của hệ thống
    provider_ref: str = ""       # mã giao dịch phía cổng
    amount: int | None = None    # số tiền cổng báo (VND)
    raw: dict = field(default_factory=dict)


class PaymentError(Exception):
    """Lỗi khi tạo giao dịch với cổng thanh toán."""


def _site_url() -> str:
    return settings.SITE_URL.rstrip("/")


def client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "127.0.0.1")


# ---------------------------------------------------------------- VNPay

class VNPayGateway:
    name = "vnpay"

    def __init__(self):
        cfg = settings.PAYMENT_GATEWAYS["vnpay"]
        self.tmn_code = cfg["TMN_CODE"]
        self.hash_secret = cfg["HASH_SECRET"]
        self.url = cfg["URL"]

    @staticmethod
    def _query_string(params: dict) -> str:
        # VNPay ký trên chuỗi tham số đã sắp xếp theo khóa, mã hóa kiểu quote_plus
        return "&".join(
            f"{k}={urllib.parse.quote_plus(str(v))}" for k, v in sorted(params.items())
        )

    def _sign(self, params: dict) -> str:
        return hmac.new(
            self.hash_secret.encode(), self._query_string(params).encode(), hashlib.sha512
        ).hexdigest()

    def create(self, order, request):
        params = {
            "vnp_Version": "2.1.0",
            "vnp_Command": "pay",
            "vnp_TmnCode": self.tmn_code,
            "vnp_Amount": int(order.amount) * 100,  # VNPay tính theo đơn vị 1/100 đồng
            "vnp_CurrCode": "VND",
            "vnp_TxnRef": order.order_id,
            "vnp_OrderInfo": f"Thanh toan don {order.order_id}",
            "vnp_OrderType": "other",
            "vnp_Locale": "vn",
            "vnp_ReturnUrl": f"{_site_url()}/payments/success/",
            "vnp_IpAddr": client_ip(request),
            "vnp_CreateDate": datetime.now().strftime("%Y%m%d%H%M%S"),
        }
        url = f"{self.url}?{self._query_string(params)}&vnp_SecureHash={self._sign(params)}"
        return url, order.order_id

    def verify_return(self, params) -> VerifyResult:
        data = {k: v for k, v in params.items() if k.startswith("vnp_")}
        received = data.pop("vnp_SecureHash", "")
        data.pop("vnp_SecureHashType", None)
        if not received or not self.hash_secret:
            return VerifyResult(valid=False, raw=data)
        valid = hmac.compare_digest(self._sign(data).lower(), received.lower())
        try:
            amount = int(data.get("vnp_Amount", "0")) // 100
        except ValueError:
            amount = None
        paid = data.get("vnp_ResponseCode") == "00" and data.get("vnp_TransactionStatus", "00") == "00"
        return VerifyResult(
            valid=valid,
            paid=valid and paid,
            order_id=data.get("vnp_TxnRef", ""),
            provider_ref=data.get("vnp_TransactionNo", "") or data.get("vnp_TxnRef", ""),
            amount=amount,
            raw=data,
        )

    def verify_webhook(self, request) -> VerifyResult:
        # IPN của VNPay gửi bằng GET với cùng bộ tham số như trang return
        return self.verify_return(request.GET)


# ---------------------------------------------------------------- ZaloPay

class ZaloPayGateway:
    name = "zalopay"

    def __init__(self):
        cfg = settings.PAYMENT_GATEWAYS["zalopay"]
        self.app_id = cfg["APP_ID"]
        self.key1 = cfg["KEY1"]
        self.key2 = cfg["KEY2"]
        self.endpoint = cfg["ENDPOINT"]

    @staticmethod
    def app_trans_id(order) -> str:
        # ZaloPay yêu cầu dạng yymmdd_<mã>, duy nhất trong ngày
        return f"{order.created_at:%y%m%d}_{order.order_id}"

    @staticmethod
    def order_id_from(app_trans_id: str) -> str:
        return app_trans_id.split("_", 1)[1] if "_" in app_trans_id else ""

    def create(self, order, request):
        trans_id = self.app_trans_id(order)
        payload = {
            "app_id": self.app_id,
            "app_user": str(order.user_id or "guest"),
            "app_time": int(datetime.now().timestamp() * 1000),
            "amount": int(order.amount),
            "app_trans_id": trans_id,
            "bank_code": "",
            "embed_data": json.dumps({"redirecturl": f"{_site_url()}/payments/success/"}),
            "item": json.dumps([]),
            "description": f"Thanh toan don hang #{order.order_id}",
            "callback_url": f"{_site_url()}/payments/webhook/zalopay/",
        }
        raw = "|".join(str(payload[k]) for k in
                       ("app_id", "app_trans_id", "app_user", "amount", "app_time", "embed_data", "item"))
        payload["mac"] = hmac.new(self.key1.encode(), raw.encode(), hashlib.sha256).hexdigest()
        try:
            result = requests.post(self.endpoint, json=payload, timeout=15).json()
        except requests.RequestException as exc:
            raise PaymentError(f"Không kết nối được ZaloPay: {exc}") from exc
        if result.get("return_code") != 1:
            raise PaymentError(result.get("return_message", "ZaloPay từ chối tạo đơn"))
        return result["order_url"], trans_id

    def verify_return(self, params) -> VerifyResult:
        # Redirect của ZaloPay: checksum = HMAC_SHA256(key2, appid|apptransid|pmcid|bankcode|amount|discountamount|status)
        keys = ("appid", "apptransid", "pmcid", "bankcode", "amount", "discountamount", "status")
        received = params.get("checksum", "")
        if not received or not self.key2:
            return VerifyResult(valid=False)
        raw = "|".join(params.get(k, "") for k in keys)
        expected = hmac.new(self.key2.encode(), raw.encode(), hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(expected, received)
        trans_id = params.get("apptransid", "")
        try:
            amount = int(params.get("amount", "0"))
        except ValueError:
            amount = None
        return VerifyResult(
            valid=valid,
            paid=valid and params.get("status") == "1",
            order_id=self.order_id_from(trans_id),
            provider_ref=trans_id,
            amount=amount,
            raw={k: params.get(k, "") for k in keys},
        )

    def verify_webhook(self, request) -> VerifyResult:
        # Callback: {"data": "<json>", "mac": HMAC_SHA256(key2, data)}
        try:
            body = json.loads(request.body)
            data_str, received = body["data"], body["mac"]
        except (ValueError, KeyError, TypeError):
            return VerifyResult(valid=False)
        expected = hmac.new(self.key2.encode(), data_str.encode(), hashlib.sha256).hexdigest()
        if not self.key2 or not hmac.compare_digest(expected, received):
            return VerifyResult(valid=False)
        data = json.loads(data_str)
        trans_id = data.get("app_trans_id", "")
        # ZaloPay chỉ gọi callback khi giao dịch thành công
        return VerifyResult(
            valid=True, paid=True,
            order_id=self.order_id_from(trans_id),
            provider_ref=str(data.get("zp_trans_id", trans_id)),
            amount=int(data.get("amount", 0)),
            raw=data,
        )


# ---------------------------------------------------------------- Stripe

class StripeGateway:
    name = "stripe"

    def __init__(self):
        cfg = settings.PAYMENT_GATEWAYS["stripe"]
        self.secret_key = cfg["SECRET_KEY"]
        self.webhook_secret = cfg["WEBHOOK_SECRET"]

    def create(self, order, request):
        try:
            session = stripe.checkout.Session.create(
                api_key=self.secret_key,
                mode="payment",
                line_items=[{
                    "price_data": {
                        "currency": "vnd",  # VND là tiền tệ không có phần thập phân trên Stripe
                        "product_data": {"name": f"Đơn hàng {order.order_id}"},
                        "unit_amount": int(order.amount),
                    },
                    "quantity": 1,
                }],
                success_url=f"{_site_url()}/payments/success/?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{_site_url()}/payments/cancel/",
                client_reference_id=order.order_id,
                metadata={"order_id": order.order_id},
            )
        except stripe.StripeError as exc:
            raise PaymentError(str(exc)) from exc
        return session.url, session.id

    @staticmethod
    def _from_session(session) -> VerifyResult:
        return VerifyResult(
            valid=True,
            paid=session.get("payment_status") == "paid",
            order_id=session.get("client_reference_id") or "",
            provider_ref=session.get("id", ""),
            amount=session.get("amount_total"),
            raw={"id": session.get("id"), "payment_status": session.get("payment_status")},
        )

    def verify_return(self, params) -> VerifyResult:
        # Không tin session_id trên URL: hỏi lại Stripe trạng thái thật của phiên
        session_id = params.get("session_id", "")
        if not session_id:
            return VerifyResult(valid=False)
        try:
            session = stripe.checkout.Session.retrieve(session_id, api_key=self.secret_key)
        except stripe.StripeError:
            return VerifyResult(valid=False)
        return self._from_session(session)

    def verify_webhook(self, request) -> VerifyResult:
        try:
            event = stripe.Webhook.construct_event(
                request.body, request.META.get("HTTP_STRIPE_SIGNATURE", ""), self.webhook_secret
            )
        except (ValueError, stripe.SignatureVerificationError):
            return VerifyResult(valid=False)
        if event["type"] != "checkout.session.completed":
            return VerifyResult(valid=True, paid=False)
        return self._from_session(event["data"]["object"])


GATEWAYS = {g.name: g for g in (VNPayGateway, ZaloPayGateway, StripeGateway)}


def get_gateway(provider: str):
    try:
        return GATEWAYS[(provider or "").lower()]()
    except KeyError:
        raise PaymentError(f"Cổng thanh toán '{provider}' không được hỗ trợ") from None


def detect_provider(params) -> str | None:
    """Đoán cổng từ tham số trên URL trang success."""
    if "vnp_TxnRef" in params:
        return "vnpay"
    if "apptransid" in params:
        return "zalopay"
    if "session_id" in params:
        return "stripe"
    return None
