# TTicket – Hệ thống bán vé sự kiện (Django) + phân tích dữ liệu bán vé

[![CI](https://github.com/KhoDanTro/event-ticketing-django/actions/workflows/ci.yml/badge.svg)](https://github.com/KhoDanTro/event-ticketing-django/actions/workflows/ci.yml)

Ứng dụng web bán vé sự kiện: ban tổ chức tạo sự kiện và loại vé, khách đặt vé và thanh toán qua VNPay / ZaloPay / Stripe (sandbox), nhân viên quét mã QR khi vào cửa, quản trị viên duyệt sự kiện và chi tiền cho ban tổ chức. Kèm theo là phần **phân tích dữ liệu bán vé** bằng SQL và Python trên chính database của ứng dụng.

Đây là bản phát triển tiếp từ **bài làm nhóm** [vydag/EventManagementSystem](https://github.com/vydag/EventManagementSystem): đã gỡ khóa bí mật và dữ liệu cá nhân, sửa các lỗi bảo mật trong luồng thanh toán và phân quyền, bổ sung test, CI và phần phân tích dữ liệu (chi tiết ở mục 8).

| Trang chủ | Báo cáo sự kiện của ban tổ chức |
|---|---|
| ![Trang chủ](docs/screenshots/01_trang_chu.png) | ![Báo cáo](docs/screenshots/06_bao_cao_su_kien.png) |
| **Vé của tôi (QR sinh ở server)** | **Chọn cổng thanh toán** |
| ![Vé của tôi](docs/screenshots/05_ve_cua_toi.png) | ![Thanh toán](docs/screenshots/04_thanh_toan.png) |

## 1. Bài toán

Một nền tảng bán vé phải giải quyết ba việc:
1. Quản lý sự kiện, loại vé và tồn vé, không bán vượt số lượng phát hành.
2. Thanh toán an toàn: giá tính ở máy chủ, và vé chỉ được phát khi cổng thanh toán xác nhận có chữ ký.
3. Cho từng vai trò một góc nhìn riêng (khách, ban tổ chức, nhân viên soát vé, quản trị viên) với quyền hạn đúng mức.

Câu hỏi phân tích: doanh thu biến động ra sao, sự kiện nào lấp đầy tốt, vé được bán vào lúc nào, cổng thanh toán nào thất bại nhiều, khách quay lại đóng góp bao nhiêu.

## 2. Tính năng

| Vai trò | Chức năng |
|---|---|
| Khách | Tìm và lọc sự kiện, chọn vé (tối đa 10 vé mỗi loại), thanh toán, ví vé có mã QR |
| Ban tổ chức | Tạo sự kiện (nháp → gửi duyệt), loại vé, đồng tổ chức và nhân viên, báo cáo doanh thu theo ngày và theo loại vé, ví và yêu cầu rút tiền |
| Nhân viên soát vé | Quét QR bằng camera, chặn vé đã dùng hoặc đã hủy |
| Quản trị viên | Duyệt sự kiện và thay đổi thông tin, hủy sự kiện kèm hoàn tiền tự động, duyệt rút tiền, khóa tài khoản |

## 3. Kiến trúc

Django 6.0, SQLite, Tailwind CSS (build tĩnh), Chart.js.

| App | Vai trò |
|---|---|
| `events` | Sự kiện, loại vé, thành viên; vòng đời sự kiện (`services.py`); phân quyền theo sự kiện (`permissions.py`); lệnh `seed_demo` |
| `payments` | Đơn hàng (`PaymentTransaction` + `OrderItem`), cổng thanh toán (`gateways.py`), nghiệp vụ đơn (`services.py`), webhook, ví |
| `bookings` | Vé, đặt vé, API soát vé |
| `reports` | Báo cáo từng sự kiện |
| `core_admin` | Cổng quản trị |
| `users` | Tài khoản, hồ sơ và thông tin nhận tiền |
| `analytics/` | Truy vấn SQL + notebook phân tích (không phải app Django) |

**Luồng thanh toán**

```mermaid
sequenceDiagram
    participant K as Khách
    participant S as Server Django
    participant C as Cổng thanh toán
    K->>S: Chọn vé (event_id, loại vé, số lượng)
    S->>S: Kiểm tra sự kiện đang bán, loại vé thuộc sự kiện, tồn vé<br/>Tính tiền từ DB, sinh mã đơn
    S->>C: Tạo giao dịch (có ký HMAC)
    C-->>K: Trang thanh toán
    K->>C: Thanh toán
    C-->>S: Chuyển hướng về /payments/success (có chữ ký)
    C-->>S: IPN / callback / webhook (có chữ ký)
    S->>S: Xác thực chữ ký + trạng thái + số tiền<br/>Khóa dòng, trừ tồn vé, phát vé (idempotent)
    S-->>K: Vé + mã QR
```

Các quyết định thiết kế chính:
- **Không tin dữ liệu chưa ký.** Mỗi cổng có `verify_return()` và `verify_webhook()`: VNPay HMAC-SHA512, ZaloPay checksum/mac HMAC-SHA256, Stripe hỏi lại `payment_status` hoặc kiểm chữ ký webhook. Đơn chỉ thành công khi chữ ký hợp lệ, cổng báo đã trả tiền và số tiền khớp đơn.
- **Idempotent và không bán vượt.** `OrderService.confirm_payment` chạy trong `transaction.atomic` với `select_for_update`, nên trang success và webhook gọi bao nhiêu lần cũng chỉ phát vé một lần. Nếu vé vừa hết khi khách đã trả tiền, đơn được hoàn vào ví thay vì báo thành công mà không có vé.
- **Phân quyền theo sự kiện** ba mức: chủ sự kiện (hủy sự kiện, quản lý nhân sự), đồng tổ chức (sửa thông tin, loại vé, báo cáo), nhân viên (chỉ soát vé).
- **Chống XSS.** Mô tả sự kiện được làm sạch bằng `nh3` khi lưu và khi hiển thị; nội dung QR quét được không bao giờ chèn thẳng vào HTML.

## 4. Phân tích dữ liệu bán vé

Thư mục [`analytics/`](analytics/) có 6 truy vấn SQL (CTE, window function, chuyển múi giờ) và notebook [`phan_tich_ban_ve.ipynb`](analytics/phan_tich_ban_ve.ipynb).

> **Dữ liệu là giả lập.** Lệnh `python manage.py seed_demo` sinh 14 sự kiện, 3.000 khách, 7.280 đơn và 10.884 vé (seed cố định). Tỷ lệ thành công theo cổng, tỷ lệ đến dự theo loại sự kiện và mức trung thành của khách là **giả định đầu vào** của bộ sinh dữ liệu. Phần này minh họa quy trình phân tích, không phải kết luận về thị trường thật.

| Đường cong bán vé | Khách quay lại |
|---|---|
| ![Đường cong bán vé](analytics/figures/03_duong_cong_ban_ve.png) | ![Khách quay lại](analytics/figures/06_khach_quay_lai.png) |

Một số kết quả trên bộ dữ liệu demo:
- Còn 14 ngày trước giờ diễn, trung vị mới bán được 42% số vé, và 68% khi còn 7 ngày. Đường trung vị dùng được làm mốc để phát hiện sớm sự kiện bán chậm.
- Khung 18h–22h chiếm 39% số đơn, cao điểm lúc 20h.
- Khách mua từ 3 sự kiện trở lên chiếm 20% số khách nhưng đóng góp 52% doanh thu. Bước tiếp theo là phân khúc RFM như [Đồ án 1](https://github.com/KhoDanTro/rfm-customer-segmentation).

## 5. Cách chạy

Yêu cầu Python 3.12 trở lên.

```bash
pip install -r requirements.txt
cp .env.example .env              # giữ DJANGO_DEBUG=1 khi chạy trên máy
python manage.py migrate
python manage.py seed_demo        # dữ liệu demo; thêm --flush để tạo lại từ đầu
python manage.py runserver
```

- Trang chủ: http://127.0.0.1:8000/ · Cổng quản trị: `/portal/` · Django admin: `/admin/`
- Tài khoản demo (mật khẩu `DemoPass#2026`, chỉ dùng trên máy): `admin_demo` (quản trị), `btc1`..`btc3` (ban tổ chức), `soatve_demo` (nhân viên soát vé)
- Thử thanh toán thật ở sandbox: điền khóa vào `.env` và đặt `SITE_URL` là địa chỉ công khai (ví dụ qua ngrok) để cổng gọi được webhook.

Sửa giao diện thì build lại CSS: `cd frontend && npm install && npm run build`.

## 6. Kiểm thử và CI

```bash
python manage.py test   # 52 test
ruff check .
```

Test bao phủ các lỗi đã sửa: giả mạo trang success, chữ ký sai, số tiền lệch, khớp mã đơn một phần, phát vé hai lần, hết vé khi xác nhận, CSRF, phân quyền theo vai trò, XSS, doanh thu không bị nhân, rút tiền vượt số dư. GitHub Actions chạy ruff, test, `check --deploy` và kiểm tra migration ở mỗi lần push.

## 7. Đóng góp trong bài nhóm

Số liệu đo bằng `git log --numstat` trên kho gốc (chỉ file `.py` và `.html`, không tính migration):

| Người | Dòng thêm | Dòng xóa | Số commit |
|---|---|---|---|
| Khoa Đăng Trọng | 9.741 | 4.838 | 10 |
| Thành viên còn lại | 4.887 | 2.193 | 29 |

Số dòng thêm theo app, cùng cách đếm:

| App | Khoa Đăng Trọng | Thành viên còn lại |
|---|---|---|
| `events` | 3.015 | 3.354 |
| `payments` | 2.134 | 178 |
| `bookings` | 1.576 | 493 |
| `core_admin` | 1.446 | 0 |
| `users` | 935 | 578 |
| `reports` | 479 | 17 |

Cổng quản trị, báo cáo và phần lớn mã thanh toán, đặt vé là phần của tôi. Thành viên còn lại dựng khung dự án, viết các model đầu tiên và đóng góp nhiều nhất ở app `events` (model, trang chi tiết sự kiện, trang đặt vé).

## 8. Thay đổi so với bản nhóm và cách đã dùng AI

Phần nâng cấp trong kho này (các commit từ 06/12/2026, có dòng `Co-Authored-By: Claude`) được thực hiện cùng trợ lý AI Claude (Anthropic), gồm:
- Rà soát mã và viết test tái hiện lỗi trước khi sửa (8 lỗi được xác nhận bằng chạy thật, gồm phát vé không cần thanh toán, IDOR ở trang cài đặt sự kiện, doanh thu bị nhân theo số vé).
- Viết lại lớp thanh toán (xác thực chữ ký, webhook, `OrderItem`), phân quyền theo sự kiện, làm sạch HTML.
- Lệnh `seed_demo`, các truy vấn SQL và notebook phân tích, CI, build CSS tĩnh, README.

Cách kiểm chứng: 52 test tự động, chạy thử mọi trang với dữ liệu demo, chụp màn hình bằng trình duyệt headless.

## Hạn chế đã biết

- Thanh toán mới chạy ở sandbox; luồng hoàn tiền và chi tiền cho ban tổ chức là **giả lập** (ghi vào ví nội bộ, không gọi API ngân hàng).
- Chưa giữ chỗ vé khi khách đang thanh toán, nên lúc cao điểm có thể có đơn được hoàn tiền vì hết vé.
- SQLite phù hợp cho demo; chạy thật nên dùng PostgreSQL, Gunicorn và WhiteNoise hoặc CDN cho file tĩnh.
- Ô mô tả sự kiện là textarea nhận HTML đã làm sạch, chưa có trình soạn thảo trực quan.
