from django.contrib import admin
from django.utils.html import format_html
from .models import Venue, Event, TicketType, EventMember

# 1. Quản lý Địa điểm
@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ('name', 'address', 'capacity', 'is_active')
    search_fields = ('name', 'address')
    list_filter = ('is_active',)
    list_editable = ('is_active',)  # Cho phép bật/tắt nhanh ngay ở danh sách

# 2. Inline: Loại vé (Hiển thị bên trong trang Sự kiện)
class TicketTypeInline(admin.TabularInline):
    model = TicketType
    extra = 0  # Không hiện dòng trống mặc định
    min_num = 1 # Bắt buộc có ít nhất 1 loại vé
    fields = ('name', 'price', 'total_quantity', 'remaining_quantity')
    readonly_fields = ('remaining_quantity',) # Số lượng còn lại tự động tính, không sửa tay

# 3. Inline: Thành viên BTC (Hiển thị bên trong trang Sự kiện)
class EventMemberInline(admin.TabularInline):
    model = EventMember
    extra = 0
    raw_id_fields = ('user',) # Dùng popup tìm user thay vì dropdown (tốt cho performance)

# 4. Quản lý Sự kiện
@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    # Các cột hiển thị ngoài danh sách
    list_display = ('display_banner', 'name', 'organizer', 'venue', 'status', 'start_time', 'is_sales_paused')
    
    # Click vào tên hoặc ảnh để vào sửa
    list_display_links = ('display_banner', 'name')
    
    # Bộ lọc bên phải
    list_filter = ('status', 'is_sales_paused', 'start_time', 'created_at')
    
    # Thanh tìm kiếm
    search_fields = ('name', 'organizer__username', 'organizer__email', 'venue__name')
    
    # Thay thế dropdown bằng popup tìm kiếm cho Venue và Organizer
    raw_id_fields = ('organizer', 'venue')
    
    # Các bảng con nhúng vào
    inlines = [TicketTypeInline, EventMemberInline]
    
    # Các hành động (Actions) chọn nhiều dòng
    actions = ['make_published', 'make_canceled']

    # Gom nhóm các trường thông tin (Fieldsets)
    fieldsets = (
        ('Thông tin cơ bản', {
            'fields': ('organizer', 'name', 'description', 'status', 'is_sales_paused')
        }),
        ('Thời gian & Địa điểm', {
            'fields': ('start_time', 'end_time', 'venue', 'location')
        }),
        ('Hình ảnh & Sơ đồ', {
            'fields': ('banner', 'poster', 'seat_map')
        }),
    )

    # Hàm hiển thị ảnh thumbnail
    def display_banner(self, obj):
        if obj.banner:
            return format_html('<img src="{}" width="50" height="30" style="object-fit:cover; border-radius:4px;" />', obj.banner.url)
        return "No Image"
    display_banner.short_description = "Ảnh bìa"

    # Action: Duyệt nhanh sự kiện
    @admin.action(description='Duyệt công khai các sự kiện đã chọn')
    def make_published(self, request, queryset):
        updated = queryset.update(status='PUBLISHED')
        self.message_user(request, f'Đã duyệt công khai {updated} sự kiện.')

    # Action: Hủy sự kiện
    @admin.action(description='Hủy các sự kiện đã chọn')
    def make_canceled(self, request, queryset):
        updated = queryset.update(status='CANCELED', is_sales_paused=True)
        self.message_user(request, f'Đã hủy {updated} sự kiện.')

    # Logic khóa trường dữ liệu quan trọng khi đã công bố
    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status in ['PUBLISHED', 'CANCELED']:
            # Nếu đã chạy, không cho sửa Organizer và Venue để tránh lỗi vé
            return ('organizer', 'venue')
        return ()