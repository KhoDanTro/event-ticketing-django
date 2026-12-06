from django.conf import settings
from django.db import models


class PaymentTransaction(models.Model):
    """
    Đơn hàng mua vé và trạng thái thanh toán của đơn.
    Mỗi đơn thuộc đúng một sự kiện; các loại vé trong đơn nằm ở OrderItem.
    """
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Chờ thanh toán'
        SUCCESS = 'SUCCESS', 'Thành công'
        FAILED = 'FAILED', 'Thất bại'
        REFUNDED = 'REFUNDED', 'Đã hoàn tiền'

    class Provider(models.TextChoices):
        VNPAY = 'vnpay', 'VNPay'
        ZALOPAY = 'zalopay', 'ZaloPay'
        STRIPE = 'stripe', 'Stripe'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='orders',
        verbose_name="Người mua"
    )
    event = models.ForeignKey(
        'events.Event',
        on_delete=models.PROTECT,
        related_name='orders',
        verbose_name="Sự kiện"
    )
    # Mã đơn do server sinh (không nhận từ trình duyệt)
    order_id = models.CharField(max_length=50, unique=True, verbose_name="Mã đơn hàng")
    provider = models.CharField(max_length=20, choices=Provider.choices, verbose_name="Cổng thanh toán")
    # Mã giao dịch phía cổng (vnp_TxnRef, app_trans_id, Stripe session id)
    provider_ref = models.CharField(max_length=255, blank=True, db_index=True, verbose_name="Mã tham chiếu cổng TT")
    amount = models.DecimalField(max_digits=15, decimal_places=0, verbose_name="Số tiền (VND)")
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        verbose_name="Trạng thái"
    )
    note = models.CharField(max_length=255, blank=True, verbose_name="Ghi chú xử lý")
    raw_response = models.JSONField(default=dict, blank=True, verbose_name="Dữ liệu gốc từ cổng TT")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Thời gian tạo")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="Thời gian thanh toán")

    class Meta:
        verbose_name = "Đơn hàng"
        verbose_name_plural = "Đơn hàng & thanh toán"
        indexes = [models.Index(fields=['event', 'status'])]

    def __str__(self):
        return f"{self.order_id} - {self.provider} - {self.status}"


class OrderItem(models.Model):
    """Một dòng trong đơn: loại vé, số lượng, đơn giá tại thời điểm mua."""
    order = models.ForeignKey(PaymentTransaction, on_delete=models.CASCADE, related_name='items')
    ticket_type = models.ForeignKey('events.TicketType', on_delete=models.PROTECT, related_name='order_items')
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=12, decimal_places=0)

    class Meta:
        verbose_name = "Dòng đơn hàng"
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="orderitem_quantity_gt_0"),
        ]

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return f"{self.order.order_id}: {self.ticket_type.name} x{self.quantity}"


class WithdrawalRequest(models.Model):
    """
    Model quản lý yêu cầu rút tiền của Organizer.
    """
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Chờ xử lý'
        APPROVED = 'APPROVED', 'Đã chuyển khoản'
        REJECTED = 'REJECTED', 'Từ chối'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        verbose_name="Người yêu cầu"
    )
    amount = models.DecimalField(max_digits=15, decimal_places=0, verbose_name="Số tiền rút")
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="Trạng thái"
    )

    # Lưu lại thông tin ngân hàng tại thời điểm rút (Snapshot) để tránh việc user đổi tk sau khi request
    bank_info = models.TextField(blank=True, verbose_name="Thông tin ngân hàng")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Ngày tạo")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Ngày cập nhật")

    class Meta:
        verbose_name = "Yêu cầu rút tiền"
        verbose_name_plural = "Danh sách rút tiền"

    def __str__(self):
        return f"{self.user.username} - {self.amount} - {self.status}"


class WalletTransaction(models.Model):
    """
    Model ghi lại lịch sử biến động số dư (Audit Log) để hiển thị cho Organizer.
    Dùng để tính toán dòng tiền vào/ra.
    """
    class Type(models.TextChoices):
        REFUND = 'REFUND', 'Hoàn tiền vé (Thu nhập tăng)'
        WITHDRAWAL = 'WITHDRAWAL', 'Rút tiền về NH (Tiền ra)'
        REVENUE = 'REVENUE', 'Doanh thu bán vé (Tiền vào)'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='wallet_transactions',
        verbose_name="Người dùng"
    )
    amount = models.DecimalField(max_digits=15, decimal_places=0, verbose_name="Số tiền")
    transaction_type = models.CharField(
        max_length=20,
        choices=Type.choices,
        verbose_name="Loại giao dịch"
    )
    description = models.CharField(max_length=255, verbose_name="Mô tả")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Thời gian")

    class Meta:
        verbose_name = "Lịch sử ví"
        verbose_name_plural = "Biến động số dư"

    def __str__(self):
        return f"{self.user.username} - {self.get_transaction_type_display()} - {self.amount}"
