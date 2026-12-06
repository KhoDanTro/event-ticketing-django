from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views import View
from django.contrib import messages
from django.conf import settings

from .forms import RegisterForm, OrganizerProfileForm

def register(request):
    """
    Xử lý đăng ký tài khoản mới.
    """
    # Nếu đã đăng nhập thì đá về trang chủ
    if request.user.is_authenticated:
        return redirect('events:home')

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            # Đăng ký xong tự login luôn để tiện cho User
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            
            messages.success(request, f"Chào mừng {user.username}! Tài khoản đã được tạo thành công.")
            return redirect('events:home')
        else:
            messages.error(request, "Đăng ký thất bại. Vui lòng kiểm tra lại thông tin nhập vào.")
    else:
        form = RegisterForm()
    
    return render(request, 'users/register.html', {'form': form})


class OrganizerProfileView(LoginRequiredMixin, View):
    """
    Quản lý hồ sơ cá nhân và thông tin thanh toán của Organizer.
    """
    template_name = 'users/profile.html'

    def get(self, request):
        form = OrganizerProfileForm(instance=request.user)
        return render(request, self.template_name, {'form': form})

    def post(self, request):
        form = OrganizerProfileForm(request.POST, instance=request.user)
        
        if form.is_valid():
            form.save()
            messages.success(request, "Cập nhật hồ sơ thành công!")
            # Redirect về chính trang này để tránh resubmit form khi refresh (PRG Pattern)
            return redirect('users:profile')
        
        messages.error(request, "Cập nhật thất bại. Vui lòng kiểm tra các trường báo đỏ.")
        return render(request, self.template_name, {'form': form})