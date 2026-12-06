import uuid
from django.db import models
from django.conf import settings

def generate_ticket_code():
    """
    Hàm utility để tạo mã vé ngẫu nhiên (UUID v4) dạng chuỗi.
    Được sử dụng làm giá trị default cho trường ticket_code.
    """
    return str(uuid.uuid4())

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

    is_used = models.BooleanField(
        default=False, 
        verbose_name="Đã sử dụng"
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

    def get_qr_url(self):
        """
        Tạo URL chứa ảnh QR Code dựa trên mã vé.
        Sử dụng dịch vụ bên thứ 3 (goqr.me hoặc qrserver).
        """
        return f"https://api.qrserver.com/v1/create-qr-code/?size=200x200&data={self.ticket_code}"