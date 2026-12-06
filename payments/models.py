from django.db import models
from django.conf import settings

class PaymentTransaction(models.Model):
    """
    Lưu trữ lịch sử giao dịch thanh toán khi mua vé.
    """
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Chờ xử lý'
        SUCCESS = 'SUCCESS', 'Thành công'
        FAILED = 'FAILED', 'Thất bại'
        REFUNDED = 'REFUNDED', 'Đã hoàn tiền'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, blank=True,
        verbose_name="Người dùng"
    )
    order_id = models.CharField(max_length=50, unique=True, verbose_name="Mã đơn hàng")
    
    # Metadata lưu trữ dạng text: SEATS, EVENT_ID, PROVIDER_REF
    # Dùng để đối soát sau này mà không cần quan hệ khóa ngoại phức tạp
    transaction_id = models.TextField(blank=True, null=True, verbose_name="Mã giao dịch (Metadata)")
    
    provider = models.CharField(max_length=20, verbose_name="Cổng thanh toán") 
    amount = models.DecimalField(max_digits=15, decimal_places=0, verbose_name="Số tiền (VND)")
    status = models.CharField(
        max_length=10, 
        choices=Status.choices, 
        default=Status.PENDING,
        verbose_name="Trạng thái"
    )
    
    raw_response = models.JSONField(default=dict, blank=True, verbose_name="Dữ liệu gốc từ cổng TT") 
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Thời gian tạo")

    class Meta:
        verbose_name = "Giao dịch thanh toán"
        verbose_name_plural = "Lịch sử thanh toán"

    def __str__(self):
        return f"{self.order_id} - {self.provider} - {self.status}"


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
    amount = models.DecimalField(max_digits=12, decimal_places=0, verbose_name="Số tiền")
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