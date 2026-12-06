from .models import WorkShift, BoxOfficeStaff
from django.db import transaction

class ShiftService:
    @staticmethod
    def start_shift (user,counter,start_cash) -> WorkShift:
        if not user.is_authenticated:
            raise ValueError("Vui lòng đăng nhập trước khi mở ca!")

        #Kiểm tra User có phải là Nhân viên bán vé không
        try:
            staff_member = BoxOfficeStaff.objects.get(user=user)
        except BoxOfficeStaff.DoesNotExist:
            raise ValueError("Tài khoản này chưa được đăng ký làm Nhân viên bán vé (BoxOfficeStaff)!")

        #Kiểm tra xem máy này có đang bị ai mở ca chưa
        current_open = WorkShift.objects.filter(counter=counter, status='Open').exists()
        if current_open:
            raise ValueError(f"Quầy {counter.counter_name} đang có ca chưa đóng! Vui lòng đóng ca cũ trước.")

        with transaction.atomic():
            new_shift = WorkShift.objects.create(staff = staff_member,counter= counter,start_cash =start_cash, status ='Open')
        return new_shift
    @staticmethod
    def end_shift (counter,user,end_cash)-> None:
        try:
            # Tìm ca đang ACTIVE (hoặc chưa có end_time) tại quầy này
            current_shift = WorkShift.objects.get(
                counter=counter, 
                end_time__isnull=True 
            )
        except WorkShift.DoesNotExist:
            raise ValueError("Máy này hiện không có ca làm việc nào để đóng!")


        if current_shift.staff.user != user:
             raise ValueError("Bạn không phải người mở ca này, không được phép đóng!")

        # Chốt sổ
        from django.utils import timezone
        current_shift.end_time = timezone.now()
        current_shift.end_cash = end_cash
        current_shift.status = 'ENDED' # Cập nhật trạng thái
        current_shift.save()
        
        return current_shift