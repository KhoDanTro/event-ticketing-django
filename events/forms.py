from django import forms

from .models import Event, TicketType

TEXT_INPUT_CLASS = (
    "mt-1 block w-full rounded-md border-gray-300 shadow-sm "
    "focus:border-indigo-500 focus:ring-indigo-500 sm:text-sm py-2 px-3 border"
)

FILE_INPUT_CLASS = (
    "mt-1 block w-full text-sm text-gray-500 "
    "file:mr-4 file:py-2 file:px-4 file:rounded-full file:border-0 "
    "file:text-sm file:font-semibold "
    "file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100 cursor-pointer"
)

class EventForm(forms.ModelForm):
    """
    Form dùng để Tạo mới và Chỉnh sửa sự kiện.
    """
    class Meta:
        model = Event
        fields = [
            'name', 'description', 'banner', 'poster', 'seat_map',
            'start_time', 'end_time', 'location', 'venue'
        ]

        labels = {
            'name': 'Tên sự kiện',
            'description': 'Mô tả chi tiết',
            'banner': 'Ảnh bìa ngang (Banner - 16:9)',
            'poster': 'Ảnh bìa dọc (Poster - 2:3)',
            'seat_map': 'Sơ đồ ghế (Seat Map)',
            'start_time': 'Thời gian bắt đầu',
            'end_time': 'Thời gian kết thúc',
            'location': 'Địa chỉ tùy chỉnh',
            'venue': 'Địa điểm (Venue) hệ thống',
        }

        # Gán Widget và Class (Lúc này Meta có thể nhìn thấy biến toàn cục bên ngoài)
        widgets = {
            'name': forms.TextInput(attrs={
                'class': TEXT_INPUT_CLASS,
                'placeholder': 'VD: Đại nhạc hội EDM 2025'
            }),
            'description': forms.Textarea(attrs={
                'class': TEXT_INPUT_CLASS,
                'rows': 5,
                'placeholder': 'Mô tả chi tiết về sự kiện, nghệ sĩ tham gia, lưu ý...'
            }),
            'start_time': forms.DateTimeInput(attrs={
                'class': TEXT_INPUT_CLASS,
                'type': 'datetime-local'
            }),
            'end_time': forms.DateTimeInput(attrs={
                'class': TEXT_INPUT_CLASS,
                'type': 'datetime-local'
            }),
            'location': forms.TextInput(attrs={
                'class': TEXT_INPUT_CLASS,
                'placeholder': 'Nhập địa chỉ cụ thể nếu không chọn Venue phía trên'
            }),
            'venue': forms.Select(attrs={
                'class': TEXT_INPUT_CLASS
            }),
            # Các input file dùng chung style
            'banner': forms.FileInput(attrs={'class': FILE_INPUT_CLASS}),
            'poster': forms.FileInput(attrs={'class': FILE_INPUT_CLASS}),
            'seat_map': forms.FileInput(attrs={'class': FILE_INPUT_CLASS}),
        }

    def clean(self):
        """
        Validate logic chéo giữa các trường (Cross-field validation)
        """
        cleaned_data = super().clean()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        venue = cleaned_data.get("venue")
        location = cleaned_data.get("location")

        # Logic 1: Kiểm tra thời gian
        if start_time and end_time:
            if end_time <= start_time:
                self.add_error('end_time', "Thời gian kết thúc phải diễn ra sau thời gian bắt đầu.")

        # Logic 2: Kiểm tra địa điểm (Bắt buộc phải có Venue HOẶC Location)
        if not venue and not location:
            error_msg = "Vui lòng chọn một Địa điểm có sẵn hoặc nhập Địa chỉ tùy chỉnh."
            self.add_error('venue', error_msg)
            self.add_error('location', error_msg)

        return cleaned_data

class TicketTypeForm(forms.ModelForm):
    """Form thêm loại vé, có kiểm tra giá và số lượng ở server."""
    quantity = forms.IntegerField(min_value=1, max_value=100000, label="Số lượng phát hành")

    class Meta:
        model = TicketType
        fields = ['name', 'price', 'description']

    def clean_price(self):
        price = self.cleaned_data['price']
        if price is None or price < 0:
            raise forms.ValidationError("Giá vé không được âm.")
        return price

    def save(self, event, commit=True):
        obj = super().save(commit=False)
        obj.event = event
        obj.total_quantity = obj.remaining_quantity = self.cleaned_data['quantity']
        if commit:
            obj.save()
        return obj
