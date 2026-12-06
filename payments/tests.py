import json
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from events.models import Event, TicketType
from unittest.mock import patch
from .models import PaymentTransaction
from .services import PaymentResponse

class PaymentCreateTest(TestCase):
    """
    Test case kiểm thử quy trình TẠO link thanh toán (Payment Creation).
    Sử dụng Mock để không gọi API thật của ngân hàng.
    """
    
    def setUp(self):
        self.client = Client()
        # Đảm bảo namespace trong urls.py là 'payments'
        self.create_url = reverse('payments:create_payment')

        # Dữ liệu thật trong DB: view tính lại tiền từ giá vé ở server,
        # nên test phải có sự kiện và loại vé tồn tại (định dạng items: "<ticket_id>-<số lượng>").
        User = get_user_model()
        organizer = User.objects.create_user(username='org_test', password='x')
        now = timezone.now()
        self.event = Event.objects.create(
            organizer=organizer, name='Su kien test', location='Ha Noi',
            poster='events/posters/test.jpg', banner='events/banners/test.jpg',
            start_time=now + timedelta(days=7), end_time=now + timedelta(days=8),
        )
        self.vip = TicketType.objects.create(
            event=self.event, name='VIP', price=100000, total_quantity=10, remaining_quantity=10)
        self.normal = TicketType.objects.create(
            event=self.event, name='Thuong', price=100000, total_quantity=10, remaining_quantity=10)

    @patch('payments.services.ZaloPayAdapter.process_payment') 
    def test_create_zalopay_link_success(self, mock_zalopay_process):
        """
        Kịch bản: Người dùng chọn ZaloPay -> Hệ thống trả về Link thanh toán thành công.
        """
        # 1. Giả lập phản hồi từ Service (Mocking)
        mock_zalopay_process.return_value = PaymentResponse(
            success=True,
            transaction_id="ZP_TRANS_TEST_001",
            message="Success",
            raw_response={"return_code": 1},
            payment_url="https://sandbox.zalopay.com.vn/pay?id=123"
        )

        # 2. Gửi request giả lập
        payload = {
            "order_id": "ORD_ZALO_01",
            "amount": 100000,
            "provider": "zalopay",
            "event_id": str(self.event.id),
            "items": f"{self.vip.id}-1"
        }
        
        response = self.client.post(
            self.create_url, 
            data=payload, 
            content_type="application/json"
        )

        # 3. Kiểm tra phản hồi HTTP
        self.assertEqual(response.status_code, 200)
        response_data = response.json()
        self.assertEqual(response_data['url'], "https://sandbox.zalopay.com.vn/pay?id=123")

        # 4. Kiểm tra Database (Quan trọng)
        # Lúc này Transaction phải được tạo với status là PENDING
        tx = PaymentTransaction.objects.get(order_id="ORD_ZALO_01")
        self.assertEqual(tx.amount, 100000)  # 1 vé VIP x 100.000
        self.assertEqual(tx.provider, "zalopay")
        self.assertEqual(tx.status, "PENDING") # Chưa thanh toán xong thì phải là PENDING


    @patch('payments.services.VNPayAdapter.process_payment')
    def test_create_vnpay_link_success(self, mock_vnpay_process):
        """
        Kịch bản: Người dùng chọn VNPay -> Hệ thống trả về Link thanh toán.
        """
        # 1. Mocking
        mock_vnpay_process.return_value = PaymentResponse(
            success=True,
            transaction_id="VNP_TRANS_TEST_002",
            message="Success",
            raw_response={},
            payment_url="https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?..."
        )

        # 2. Request
        payload = {
            "order_id": "ORD_VNP_02",
            "amount": 200000,
            "provider": "vnpay",
            "event_id": str(self.event.id),
            "items": f"{self.normal.id}-2"
        }
        
        response = self.client.post(
            self.create_url, 
            data=payload, 
            content_type="application/json"
        )

        # 3. Assertions
        self.assertEqual(response.status_code, 200)
        
        # Kiểm tra DB
        tx = PaymentTransaction.objects.get(order_id="ORD_VNP_02")
        self.assertEqual(tx.provider, "vnpay")
        self.assertEqual(tx.status, "PENDING")


    def test_create_payment_invalid_provider(self):
        """
        Kịch bản: Người dùng gửi lên provider không được hỗ trợ (VD: crypto).
        """
        payload = {
            "order_id": "ORD_FAIL_03",
            "amount": 50000,
            "provider": "crypto_scam", # Provider không tồn tại
            "event_id": "EVT_01",
            "items": "Vé Hư"
        }

        response = self.client.post(
            self.create_url, 
            data=payload, 
            content_type="application/json"
        )

        # Hệ thống nên trả về lỗi 400 hoặc 500 tùy logic view, và JSON báo lỗi
        self.assertNotEqual(response.status_code, 200)
        self.assertIn("error", response.json())
        
        # Đảm bảo KHÔNG có bản ghi nào được tạo trong DB
        self.assertFalse(PaymentTransaction.objects.filter(order_id="ORD_FAIL_03").exists())