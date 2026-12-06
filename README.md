# Hệ thống bán vé sự kiện (Django)

Ứng dụng web bán vé sự kiện: nhà tổ chức tạo sự kiện và loại vé, khách đặt vé và thanh toán, nhân viên quét mã QR khi vào cửa, quản trị viên duyệt sự kiện và theo dõi tài chính. Đây là **bài làm nhóm**; mã gốc ở [vydag/EventManagementSystem](https://github.com/vydag/EventManagementSystem). Kho này là bản làm sạch riêng để trình bày, đã gỡ khóa bí mật và dữ liệu cá nhân khỏi mã và dữ liệu mẫu.

## 1. Bài toán
Một nền tảng bán vé cần giải quyết ba việc: quản lý sự kiện và vé (số lượng phát hành, còn lại), xử lý đặt vé và thanh toán an toàn (tính tiền ở máy chủ, không tin số tiền khách gửi lên), và cho từng bên một góc nhìn riêng (khách, nhà tổ chức, quản trị viên).

## 2. Dữ liệu
Cơ sở dữ liệu SQLite tạo từ `events/fixtures/full_db.json` (dữ liệu giả để minh họa): 3 người dùng, 3 địa điểm, 3 sự kiện, 9 loại vé, 10 vé, 3 giao dịch thanh toán, 5 thành viên sự kiện. Số lượng này chỉ đủ để chạy thử chức năng, không đủ cho phân tích thống kê.

## 3. Kiến trúc
Django 6.0, SQLite. Các ứng dụng (app):

| App | Vai trò |
|---|---|
| `users` | Đăng ký, đăng nhập, hồ sơ nhà tổ chức |
| `events` | Sự kiện, địa điểm, loại vé, thành viên sự kiện, trung tâm nhà tổ chức |
| `bookings` | Vé, đặt vé, trang quét mã QR |
| `payments` | Thanh toán qua ZaloPay, VNPay, Stripe (sandbox); webhook; ví và rút tiền |
| `reports` | Báo cáo từng sự kiện: doanh thu theo ngày, số vé, tỷ lệ check-in |
| `core_admin` | Cổng quản trị: duyệt sự kiện, quản lý người dùng, tài chính |

Điểm đáng chú ý: tiền được **tính lại ở máy chủ** từ giá vé trong cơ sở dữ liệu (`payments/views.py`), mô hình thanh toán dùng factory theo từng nhà cung cấp (`payments/services.py`).

## 4. Cách chạy
Yêu cầu Python 3.12 trở lên.

```bash
pip install -r requirements.txt
cp .env.example .env        # tùy chọn; không có thì dùng giá trị dev mặc định
python manage.py migrate
python -X utf8 manage.py loaddata events/fixtures/full_db.json
python manage.py runserver
```

- Trang chủ: http://127.0.0.1:8000/
- Cổng quản trị: http://127.0.0.1:8000/portal/ và http://127.0.0.1:8000/admin/
- Tài khoản demo (chỉ dùng cục bộ): `admin / 11111111`, `user1 / A@12345678`, `user2 / A@11111111`

Chạy kiểm thử: `python manage.py test` (3 test cho API tạo thanh toán).

Ảnh poster và ảnh tĩnh nằm ở `media/` và `static/` (không đi kèm trong bản này nếu bạn chưa chép vào).

## 5. Kết quả và đóng góp
Số liệu đo bằng `git log --numstat` trên kho gốc (chỉ file `.py` và `.html`, không tính migration):

| Người | Dòng thêm | Dòng xóa | Số commit |
|---|---|---|---|
| Khoa Đăng Trọng | 9.741 | 4.838 | 10 |
| Thành viên còn lại | 4.887 | 2.193 | 29 |

Các khu vực mã mà Khoa Đăng Trọng có commit (theo `git log --name-only`): `bookings` (đặt vé, vé của khách, trang quét QR), `core_admin` (dashboard, tài chính, quản lý người dùng và sự kiện), `events` (dịch vụ, tầng miền, form tạo sự kiện). Có commit vào một file chưa có nghĩa là người đó viết toàn bộ file, nên phần dưới cần tự xác nhận.

> [Bạn điền: các module cụ thể bạn tự viết, và một con số đo được nếu có, ví dụ số màn hình, số API.]

## 6. Cách đã dùng AI và kiểm chứng
> [Bạn điền cho đúng thực tế: AI được dùng vào việc gì (ví dụ viết lại README, rà soát bảo mật, sửa test), và bạn đã kiểm chứng bằng cách nào (chạy `python manage.py test`, chạy lại từ bản clone sạch).]

## Hạn chế đã biết
- Dữ liệu mẫu rất nhỏ; chưa có phần phân tích dữ liệu sâu.
- Báo cáo doanh thu (`reports`) lọc giao dịch theo chuỗi mã sự kiện lưu trong `transaction_id`, nên dễ sai khi mở rộng; nên có khóa ngoại thật.
- `django-ckeditor` dùng CKEditor 4 đã hết hỗ trợ và có lỗ hổng bảo mật chưa vá; cần thay thế trước khi triển khai thật.
- Thanh toán chỉ ở môi trường sandbox; webhook MoMo và Stripe còn là bản giữ chỗ.
