from django.utils import timezone
from django.db.models import Q
from django.core.exceptions import ValidationError
from .models import Event

class EventLifecycleService:
    """
    Service quản lý vòng đời và chuyển đổi trạng thái của sự kiện.
    (State Machine Logic)
    """
    def __init__(self, event: Event):
        self.event = event

    def send_to_review(self):
        """User gửi yêu cầu duyệt"""
        if self.event.status != Event.Status.DRAFT:
            raise ValidationError("Chỉ sự kiện Nháp mới được gửi duyệt.")
        
        # Có thể thêm logic kiểm tra dữ liệu đầy đủ trước khi gửi
        if not self.event.banner or not self.event.description:
             raise ValidationError("Vui lòng cập nhật đầy đủ Banner và Mô tả trước khi gửi duyệt.")

        self.event.status = Event.Status.PENDING
        self.event.save()
        # TODO: Gửi email thông báo cho Admin tại đây

    def approve_publish(self, admin_user=None):
        """Admin duyệt và Public sự kiện"""
        if self.event.status != Event.Status.PENDING:
            raise ValidationError(f"Không thể duyệt sự kiện đang ở trạng thái: {self.event.get_status_display()}")
        
        self.event.status = Event.Status.PUBLISHED
        self.event.save()
        # TODO: Gửi email chúc mừng Organizer tại đây

    def reject_to_draft(self, reason=""):
        """Admin từ chối, trả về Nháp để user sửa"""
        if self.event.status != Event.Status.PENDING:
            raise ValidationError("Sự kiện này không nằm trong danh sách chờ duyệt.")
        
        self.event.status = Event.Status.DRAFT
        # Có thể lưu lý do từ chối vào JSONField hoặc Log riêng
        if reason:
            # Giả sử lưu vào pending_update_data hoặc một field note
            pass 
            
        self.event.save()
        # TODO: Gửi email thông báo lý do từ chối

    def cancel_event(self):
        """Hủy sự kiện (Dùng cho cả Admin hoặc User)"""
        if self.event.status == Event.Status.COMPLETED:
            raise ValidationError("Không thể hủy sự kiện đã kết thúc.")
        
        if self.event.status == Event.Status.CANCELED:
            return # Đã hủy rồi thì thôi

        self.event.status = Event.Status.CANCELED
        self.event.is_sales_paused = True # Quan trọng: Ngừng bán vé ngay lập tức
        self.event.save()
        # TODO: Trigger Refund Service nếu đã có vé bán ra

    def toggle_sales_status(self):
        """Bật/Tắt trạng thái bán vé tạm thời"""
        if self.event.status == Event.Status.CANCELED:
            raise ValidationError("Không thể mở bán lại sự kiện đã hủy.")
            
        self.event.is_sales_paused = not self.event.is_sales_paused
        self.event.save()


class EventSelectorService:
    """
    Service chuyên biệt cho việc Truy vấn dữ liệu (Query) phức tạp.
    """

    @staticmethod
    def get_public_events():
        """Lấy danh sách sự kiện đang mở bán cho trang chủ"""
        now = timezone.now()
        return Event.objects.filter(
            status=Event.Status.PUBLISHED,
            is_sales_paused=False,
            end_time__gt=now  # Chỉ lấy sự kiện chưa kết thúc
        ).order_by('start_time')

    @staticmethod
    def get_user_events_grouped(user):
        """
        Lấy sự kiện liên quan đến user và chia nhóm.
        Logic: User là Organizer HOẶC là thành viên trong EventMember.
        """
        # 1. Lấy Base Queryset (Sử dụng Q Object để gộp điều kiện)
        # members__user là quan hệ ngược từ Event -> EventMember -> User
        base_qs = Event.objects.filter(
            Q(organizer=user) | Q(members__user=user)
        ).distinct()

        now = timezone.now()

        # 2. Chia nhóm (Grouping)
        return {
            'draft': base_qs.filter(status=Event.Status.DRAFT).order_by('-updated_at'),
            
            'pending': base_qs.filter(status=Event.Status.PENDING).order_by('-updated_at'),
            
            # Sắp tới: Đã Public VÀ Chưa kết thúc
            'upcoming': base_qs.filter(
                status=Event.Status.PUBLISHED, 
                end_time__gt=now
            ).order_by('start_time'),
            
            # Đã qua: Thời gian kết thúc nhỏ hơn hiện tại (Bất kể status là Published hay Completed)
            'past': base_qs.filter(
                end_time__lte=now
            ).exclude(status=Event.Status.CANCELED).order_by('-end_time'),
            
            'canceled': base_qs.filter(status=Event.Status.CANCELED).order_by('-updated_at'),
        }