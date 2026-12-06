import uuid
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from ckeditor_uploader.fields import RichTextUploadingField

# 1. Model Địa điểm
class Venue(models.Model):
    name = models.CharField(max_length=255, verbose_name="Tên địa điểm")
    address = models.CharField(max_length=500, verbose_name="Địa chỉ")
    map_image_url = models.URLField(blank=True, null=True, verbose_name="Link Google Maps")
    capacity = models.PositiveIntegerField(default=0, verbose_name="Sức chứa tối đa")
    is_active = models.BooleanField(default=True, verbose_name="Hoạt động")
    
    def __str__(self):
        return self.name

# 2. Model Danh mục
class Category(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="Tên danh mục")
    description = models.TextField(blank=True, null=True, verbose_name="Mô tả")

    class Meta:
        verbose_name = "Danh mục sự kiện"
        verbose_name_plural = "Danh mục sự kiện"

    def __str__(self):
        return self.name

# 3. Model Sự kiện (Core)
class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Nháp'
        PENDING = 'PENDING', 'Chờ duyệt'
        PUBLISHED = 'PUBLISHED', 'Đang bán'
        COMPLETED = 'COMPLETED', 'Đã qua'
        CANCELED = 'CANCELED', 'Đã hủy'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Quan hệ
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='organized_events',
        verbose_name="Người tổ chức"
    )
    venue = models.ForeignKey(
        Venue, 
        on_delete=models.SET_NULL, 
        null=True, blank=True, 
        verbose_name="Địa điểm hệ thống"
    )
    category = models.ForeignKey(
        Category, 
        on_delete=models.SET_NULL,
        null=True, blank=True, 
        related_name='events',
        verbose_name="Danh mục"
    )

    # Thông tin cơ bản
    name = models.CharField(max_length=255, verbose_name="Tên sự kiện")
    location = models.CharField(max_length=500, verbose_name="Địa chỉ chi tiết (Text)")
    description = RichTextUploadingField(blank=True, null=True, verbose_name="Mô tả chi tiết")
    
    # Hình ảnh
    poster = models.ImageField(upload_to='events/posters/', verbose_name="Ảnh dọc (Poster)")
    banner = models.ImageField(upload_to='events/banners/', verbose_name="Ảnh bìa ngang (Cover)")
    seat_map = models.ImageField(upload_to='seat_maps/', blank=True, null=True, verbose_name="Sơ đồ ghế")

    # Thời gian & Trạng thái
    start_time = models.DateTimeField(verbose_name="Thời gian bắt đầu")
    end_time = models.DateTimeField(verbose_name="Thời gian kết thúc")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, verbose_name="Trạng thái")
    is_sales_paused = models.BooleanField(default=False, verbose_name="Tạm ngưng bán vé")
    
    # Audit Logs & Approval
    pending_update_data = models.JSONField(null=True, blank=True, verbose_name="Dữ liệu chờ duyệt")
    has_pending_update = models.BooleanField(default=False, verbose_name="Có cập nhật chờ duyệt")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        """Validate logic nghiệp vụ"""
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': 'Thời gian kết thúc phải sau thời gian bắt đầu.'})

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

# 4. Model Thành viên tham gia quản lý (Staff/Organizer)
class EventMember(models.Model):
    class Role(models.TextChoices):
        ORGANIZER = 'ORGANIZER', 'Ban tổ chức (Co-host)'
        STAFF = 'STAFF', 'Nhân viên Check-in'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='event_memberships')
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STAFF)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('event', 'user') # Một user chỉ có 1 vai trò trong 1 sự kiện
        verbose_name = "Thành viên sự kiện"

    def __str__(self):
        return f"{self.user.username} - {self.role} @ {self.event.name}"

# 5. Model Loại vé
class TicketType(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, related_name='ticket_types', on_delete=models.CASCADE) 
    
    name = models.CharField(max_length=100, verbose_name="Tên loại vé")
    description = models.TextField(blank=True, verbose_name="Mô tả vé")
    price = models.DecimalField(decimal_places=2, max_digits=14, default=0, verbose_name="Giá vé")
    
    # Quản lý số lượng
    total_quantity = models.PositiveIntegerField(verbose_name="Tổng số lượng phát hành")
    remaining_quantity = models.PositiveIntegerField(default=0, verbose_name="Số lượng còn lại") 
    
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        # Nếu tạo mới (chưa có ID), set số lượng còn lại = tổng số lượng
        if not self.id: 
            self.remaining_quantity = self.total_quantity
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.name} ({self.event.name})"