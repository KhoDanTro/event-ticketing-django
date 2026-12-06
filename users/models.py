from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    """
    Mở rộng User mặc định của Django.
    Lưu trữ thông tin đăng nhập và thông tin thanh toán (Payout Info) của người dùng.
    """
    class Status(models.TextChoices):
        ACTIVE = 'Active', 'Hoạt động'
        BANNED = 'Banned', 'Bị khóa'

    # Thông tin cá nhân bổ sung
    phone_number = models.CharField(max_length=15, blank=True, verbose_name="Số điện thoại")
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name="Ảnh đại diện")
    status = models.CharField(
        max_length=20, 
        choices=Status.choices, 
        default=Status.ACTIVE, 
        verbose_name="Trạng thái"
    )

    # Thông tin tài khoản nhận tiền (Dùng cho Organizer nhận doanh thu)
    bank_name = models.CharField(max_length=100, blank=True, verbose_name="Tên ngân hàng")
    bank_account_number = models.CharField(max_length=50, blank=True, verbose_name="Số tài khoản")
    bank_account_holder = models.CharField(max_length=100, blank=True, verbose_name="Tên chủ tài khoản")

    class Meta:
        verbose_name = "Người dùng"
        verbose_name_plural = "Danh sách người dùng"

    def __str__(self):
        return self.username


class Organizer(models.Model):
    """
    Hồ sơ Nhà tổ chức sự kiện (Dành cho Doanh nghiệp/Tổ chức).
    Lưu trữ thông tin pháp lý để xuất hóa đơn hoặc xác minh danh tính.
    """
    user = models.OneToOneField(
        User, 
        on_delete=models.CASCADE, 
        related_name='organizer_profile',
        verbose_name="Tài khoản quản lý"
    )
    
    # Thông tin doanh nghiệp / Tổ chức
    company_name = models.CharField(max_length=200, verbose_name="Tên công ty/Tổ chức")
    tax_code = models.CharField(max_length=50, verbose_name="Mã số thuế")
    representative_name = models.CharField(max_length=200, verbose_name="Người đại diện pháp luật")
    id_card = models.CharField(max_length=50, verbose_name="CCCD/CMND")
    
    contact_info = models.TextField(verbose_name="Thông tin liên hệ (Địa chỉ/Email cty)")
    
    # Trạng thái duyệt
    is_verified = models.BooleanField(default=False, verbose_name="Đã xác minh")
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Ngày đăng ký")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Ngày cập nhật")

    class Meta:
        verbose_name = "Hồ sơ Nhà tổ chức"
        verbose_name_plural = "Duyệt Nhà tổ chức"

    def __str__(self):
        return f"{self.company_name} ({self.user.username})"