import secrets

from django.conf import settings
from django.db import models


def generate_ticket_code():
    """
    Mã vé ngẫu nhiên 64 bit (16 ký tự hex), đủ khó đoán để dùng làm mã QR soát vé.
    """
    return secrets.token_hex(8).upper()

class Ticket(models.Model):
    """
    Model đại diện cho một vé tham dự sự kiện đã được phát hành.
    Lưu trữ thông tin về sự kiện, người mua, trạng thái thanh toán và check-in.
    """

    # --- Constants ---
    STATUS_CHOICES = [
        ('PENDING', 'Chờ xử lý'),
        ('PAID', 'Đã thanh toán'),
        ('CHECKED_IN', 'Đã check-in'),
        ('CANCELLED', 'Đã hủy'),
    ]

    # --- Identification ---
    ticket_code = models.CharField(
        max_length=100,
        default=generate_ticket_code,
        unique=True,
        editable=False,
        verbose_name="Mã vé"
    )

    # --- Relationships ---
    event = models.ForeignKey(
        'events.Event',
        on_delete=models.CASCADE,
        related_name='tickets',
        verbose_name="Sự kiện"
    )

    ticket_type = models.ForeignKey(
        'events.TicketType',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='sold_tickets',
        verbose_name="Loại vé"
    )

    order = models.ForeignKey(
        'payments.PaymentTransaction',
        on_delete=models.CASCADE,
        related_name='tickets',
        verbose_name="Đơn hàng"
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='my_tickets',
        verbose_name="Người mua"
    )

    # --- Ticket Details ---
    seat_number = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        verbose_name="Số ghế"
    )

    customer_name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="Tên khách hàng"
    )

    customer_email = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name="Email khách hàng"
    )

    # --- Status & Operations ---
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='PAID',
        verbose_name="Trạng thái"
    )

    checkin_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Thời gian check-in"
    )

    # --- Timestamps ---
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'events_ticket'
        verbose_name = "Vé"
        verbose_name_plural = "Vé"
        ordering = ['-created_at']

    def __str__(self):
        return str(self.ticket_code)

    @property
    def is_checked_in(self):
        return self.status == 'CHECKED_IN'
