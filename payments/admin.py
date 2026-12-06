from django.contrib import admin
from .models import PaymentTransaction, WithdrawalRequest, WalletTransaction

# 1. Quản lý Giao dịch Thanh toán
@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    # Hiển thị các cột cơ bản có sẵn trong Model
    list_display = ('order_id', 'user', 'amount', 'provider', 'status', 'created_at')
    
    # Bộ lọc bên phải
    list_filter = ('status', 'provider', 'created_at')
    
    # Tìm kiếm theo mã đơn hàng hoặc thông tin user
    search_fields = ('order_id', 'transaction_id', 'user__username', 'user__email')
    
    # Sắp xếp mới nhất lên đầu
    ordering = ('-created_at',)
    
    # Chỉ cho xem, không cho sửa các trường quan trọng (để an toàn dữ liệu)
    readonly_fields = ('order_id', 'transaction_id', 'user', 'amount', 'provider', 'status', 'created_at', 'raw_response')


# 2. Quản lý Yêu cầu Rút tiền
@admin.register(WithdrawalRequest)
class WithdrawalRequestAdmin(admin.ModelAdmin):
    list_display = ('user', 'amount', 'bank_info', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('user__username', 'user__email', 'bank_info')


# 3. Quản lý Lịch sử Ví
@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = ('user', 'transaction_type', 'amount', 'created_at')
    list_filter = ('transaction_type', 'created_at')
    search_fields = ('user__username',)
    
    # Không cho phép thêm/sửa xóa lịch sử ví để tránh sai lệch số liệu
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False