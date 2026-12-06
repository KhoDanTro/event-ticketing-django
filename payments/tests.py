"""Test luồng thanh toán: chữ ký cổng, phát vé, idempotent, hết vé, webhook."""
import hashlib
import hmac
import json
import urllib.parse
from unittest import mock

from django.test import Client, TestCase

from bookings.models import Ticket
from events.factories import make_event, make_order, make_ticket_type, make_user
from events.models import Event
from payments.gateways import VNPayGateway, ZaloPayGateway
from payments.models import PaymentTransaction, WalletTransaction

VNP_SECRET = "vnpay-test-secret"
ZALO_KEY2 = "zalo-key2"


def vnpay_return_params(order_id, amount, code="00", secret=VNP_SECRET):
    params = {
        "vnp_Amount": str(int(amount) * 100),
        "vnp_ResponseCode": code,
        "vnp_TransactionStatus": code,
        "vnp_TxnRef": order_id,
        "vnp_TransactionNo": "14000001",
        "vnp_TmnCode": "TESTCODE",
    }
    query = "&".join(f"{k}={urllib.parse.quote_plus(v)}" for k, v in sorted(params.items()))
    params["vnp_SecureHash"] = hmac.new(secret.encode(), query.encode(), hashlib.sha512).hexdigest()
    return params


def zalopay_return_params(app_trans_id, amount, status="1", key=ZALO_KEY2):
    params = {"appid": "2553", "apptransid": app_trans_id, "pmcid": "38", "bankcode": "",
              "amount": str(int(amount)), "discountamount": "0", "status": status}
    raw = "|".join(params[k] for k in ("appid", "apptransid", "pmcid", "bankcode", "amount", "discountamount", "status"))
    params["checksum"] = hmac.new(key.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return params


class GatewaySignatureTests(TestCase):
    def test_vnpay_valid_signature_and_paid(self):
        r = VNPayGateway().verify_return(vnpay_return_params("ORD1", 200000))
        self.assertTrue(r.valid)
        self.assertTrue(r.paid)
        self.assertEqual(r.amount, 200000)

    def test_vnpay_tampered_amount_is_invalid(self):
        params = vnpay_return_params("ORD1", 200000)
        params["vnp_Amount"] = "100"
        self.assertFalse(VNPayGateway().verify_return(params).valid)

    def test_vnpay_cancelled_code_is_not_paid(self):
        r = VNPayGateway().verify_return(vnpay_return_params("ORD1", 200000, code="24"))
        self.assertTrue(r.valid)
        self.assertFalse(r.paid)

    def test_vnpay_wrong_secret_is_invalid(self):
        self.assertFalse(VNPayGateway().verify_return(vnpay_return_params("ORD1", 1, secret="khac")).valid)

    def test_zalopay_return_checksum(self):
        r = ZaloPayGateway().verify_return(zalopay_return_params("261206_ORD1", 50000))
        self.assertTrue(r.valid and r.paid)
        self.assertEqual(r.order_id, "ORD1")
        bad = zalopay_return_params("261206_ORD1", 50000, key="sai")
        self.assertFalse(ZaloPayGateway().verify_return(bad).valid)


class PaymentFlowBase(TestCase):
    def setUp(self):
        self.organizer = make_user("org")
        self.buyer = make_user("buyer")
        self.event = make_event(self.organizer)
        self.vip = make_ticket_type(self.event, "VIP", 100000, qty=5)
        self.normal = make_ticket_type(self.event, "Thường", 50000, qty=100)
        self.client = Client()


class CreatePaymentTests(PaymentFlowBase):
    url = "/payments/api/create/"

    def post(self, payload, client=None):
        return (client or self.client).post(self.url, json.dumps(payload), content_type="application/json")

    def payload(self, **kw):
        data = {"provider": "vnpay", "event_id": str(self.event.id), "items": f"{self.vip.id}-2,{self.normal.id}-1"}
        data.update(kw)
        return data

    def test_requires_login(self):
        resp = self.post(self.payload())
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(PaymentTransaction.objects.count(), 0)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.buyer)
        self.assertEqual(self.post(self.payload(), client).status_code, 403)

    def test_amount_and_order_id_come_from_server(self):
        self.client.force_login(self.buyer)
        resp = self.post(self.payload(amount=1, order_id="HACK"))
        self.assertEqual(resp.status_code, 200)
        order = PaymentTransaction.objects.get()
        self.assertEqual(order.amount, 250000)
        self.assertNotEqual(order.order_id, "HACK")
        self.assertEqual(order.event, self.event)
        self.assertEqual(order.items.count(), 2)
        self.assertIn("vnp_SecureHash=", resp.json()["url"])

    def test_ticket_type_from_other_event_rejected(self):
        other = make_event(self.organizer, name="Khác")
        cheap = make_ticket_type(other, "Rẻ", 1000)
        self.client.force_login(self.buyer)
        resp = self.post(self.payload(items=f"{cheap.id}-1"))
        self.assertEqual(resp.status_code, 400)

    def test_draft_or_paused_event_rejected(self):
        self.client.force_login(self.buyer)
        Event.objects.filter(pk=self.event.pk).update(status=Event.Status.DRAFT)
        self.assertEqual(self.post(self.payload()).status_code, 400)
        Event.objects.filter(pk=self.event.pk).update(status=Event.Status.PUBLISHED, is_sales_paused=True)
        self.assertEqual(self.post(self.payload()).status_code, 400)

    def test_quantity_over_stock_or_limit_rejected(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.post(self.payload(items=f"{self.vip.id}-6")).status_code, 400)
        self.assertEqual(self.post(self.payload(items=f"{self.normal.id}-11")).status_code, 400)
        self.assertEqual(self.post(self.payload(items=f"{self.normal.id}-0")).status_code, 400)

    def test_unknown_provider_rejected(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.post(self.payload(provider="momo")).status_code, 400)


class SuccessPageTests(PaymentFlowBase):
    def setUp(self):
        super().setUp()
        self.order = make_order(self.buyer, self.event, [(self.vip, 2), (self.normal, 1)])

    def get(self, params):
        return self.client.get("/payments/success/", params)

    def test_forged_return_without_signature_issues_nothing(self):
        resp = self.get({"vnp_TxnRef": self.order.order_id, "vnp_ResponseCode": "00"})
        self.assertEqual(resp.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "PENDING")
        self.assertEqual(Ticket.objects.count(), 0)

    def test_valid_paid_return_issues_tickets_once(self):
        params = vnpay_return_params(self.order.order_id, self.order.amount)
        self.assertEqual(self.get(params).status_code, 200)
        self.assertEqual(self.get(params).status_code, 200)  # tải lại trang
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "SUCCESS")
        self.assertEqual(Ticket.objects.filter(order=self.order).count(), 3)
        self.vip.refresh_from_db()
        self.assertEqual(self.vip.remaining_quantity, 3)

    def test_cancelled_payment_marks_failed(self):
        self.get(vnpay_return_params(self.order.order_id, self.order.amount, code="24"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "FAILED")
        self.assertEqual(Ticket.objects.count(), 0)

    def test_amount_mismatch_marks_failed(self):
        self.get(vnpay_return_params(self.order.order_id, 1000))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "FAILED")
        self.assertEqual(Ticket.objects.count(), 0)

    def test_partial_reference_does_not_match_other_orders(self):
        resp = self.get(vnpay_return_params("1", self.order.amount))
        self.assertEqual(resp.status_code, 404)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "PENDING")

    def test_sold_out_at_confirmation_refunds_to_wallet(self):
        type(self.vip).objects.filter(pk=self.vip.pk).update(remaining_quantity=1)
        self.get(vnpay_return_params(self.order.order_id, self.order.amount))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "REFUNDED")
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertEqual(WalletTransaction.objects.get(user=self.buyer).amount, self.order.amount)

    def test_stripe_return_checks_payment_status(self):
        order = make_order(self.buyer, self.event, [(self.normal, 1)], provider="stripe")
        session = {"id": "cs_test_1", "client_reference_id": order.order_id,
                   "amount_total": 50000, "payment_status": "unpaid"}
        with mock.patch("stripe.checkout.Session.retrieve", return_value=session):
            self.get({"session_id": "cs_test_1"})
        order.refresh_from_db()
        self.assertEqual(order.status, "FAILED")


class WebhookTests(PaymentFlowBase):
    def setUp(self):
        super().setUp()
        self.order = make_order(self.buyer, self.event, [(self.normal, 2)])

    def test_vnpay_ipn(self):
        bad = self.client.get("/payments/webhook/vnpay/", {"vnp_TxnRef": self.order.order_id})
        self.assertEqual(bad.json()["RspCode"], "97")
        params = vnpay_return_params(self.order.order_id, self.order.amount)
        self.assertEqual(self.client.get("/payments/webhook/vnpay/", params).json()["RspCode"], "00")
        self.assertEqual(self.client.get("/payments/webhook/vnpay/", params).json()["RspCode"], "02")
        self.assertEqual(Ticket.objects.filter(order=self.order).count(), 2)

    def test_zalopay_callback_requires_valid_mac(self):
        data = json.dumps({"app_trans_id": f"261206_{self.order.order_id}",
                           "amount": int(self.order.amount), "zp_trans_id": 999})
        bad = self.client.post("/payments/webhook/zalopay/", json.dumps({"data": data, "mac": "x"}),
                               content_type="application/json")
        self.assertEqual(bad.json()["return_code"], -1)
        mac = hmac.new(ZALO_KEY2.encode(), data.encode(), hashlib.sha256).hexdigest()
        ok = self.client.post("/payments/webhook/zalopay/", json.dumps({"data": data, "mac": mac}),
                              content_type="application/json")
        self.assertEqual(ok.json()["return_code"], 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "SUCCESS")

    def test_stripe_webhook_rejects_bad_signature(self):
        resp = self.client.post("/payments/webhook/stripe/", "{}", content_type="application/json",
                                HTTP_STRIPE_SIGNATURE="t=1,v1=bad")
        self.assertEqual(resp.status_code, 400)
