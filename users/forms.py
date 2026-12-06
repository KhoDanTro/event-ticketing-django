from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model

# Lấy User Model hiện tại (CustomUser) để đảm bảo tương thích
User = get_user_model()

class RegisterForm(UserCreationForm):
    """
    Form đăng ký tài khoản mới.
    Kế thừa UserCreationForm để có sẵn tính năng xác thực mật khẩu 2 lần.
    """
    email = forms.EmailField(
        required=True, 
        label="Địa chỉ Email",
        widget=forms.EmailInput(attrs={'placeholder': 'example@email.com'})
    )
    phone_number = forms.CharField(
        required=True, 
        label="Số điện thoại",
        max_length=15,
        widget=forms.TextInput(attrs={'placeholder': '09xxxxxxxx'})
    )

    class Meta:
        model = User
        fields = ('username', 'email', 'phone_number')
        help_texts = {
            'username': 'Tên đăng nhập viết liền không dấu, tối đa 150 ký tự.',
        }

    def clean_email(self):
        """Kiểm tra email đã tồn tại hay chưa"""
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Email này đã được sử dụng bởi một tài khoản khác.")
        return email


class OrganizerProfileForm(forms.ModelForm):
    """
    Form cập nhật hồ sơ Organizer (Thông tin cá nhân & Ngân hàng).
    """
    # Override widget để thêm placeholder
    bank_name = forms.CharField(
        label="Tên ngân hàng",
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'VD: Vietcombank'})
    )
    bank_account_number = forms.CharField(
        label="Số tài khoản",
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'VD: 1900xxxxxx'})
    )
    bank_account_holder = forms.CharField(
        label="Chủ tài khoản",
        required=False,
        help_text="Vui lòng nhập tên không dấu.",
        widget=forms.TextInput(attrs={'placeholder': 'NGUYEN VAN A', 'class': 'uppercase'})
    )

    class Meta:
        model = User
        fields = [
            'first_name', 'last_name', 'phone_number', 
            'bank_name', 'bank_account_number', 'bank_account_holder'
        ]
        labels = {
            'first_name': 'Họ và tên đệm',
            'last_name': 'Tên',
            'phone_number': 'Số điện thoại liên hệ',
        }

    def clean_bank_account_holder(self):
        """Tự động chuyển tên chủ tài khoản sang IN HOA"""
        name = self.cleaned_data.get('bank_account_holder')
        if name:
            return name.upper()
        return name