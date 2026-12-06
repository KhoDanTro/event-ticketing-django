from django.contrib.auth.models import AbstractUser
from django.db import models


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
