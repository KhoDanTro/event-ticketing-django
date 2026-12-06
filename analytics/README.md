# Phân tích dữ liệu bán vé

Truy vấn SQL chạy thẳng trên database SQLite của ứng dụng, kèm notebook trực quan hóa.

> Dữ liệu được sinh bằng `python manage.py seed_demo` (giả lập, seed cố định). Đây không phải số liệu bán vé thật.

| File | Câu hỏi |
|---|---|
| `sql/01_doanh_thu_theo_thang.sql` | Doanh thu, số đơn, giá trị đơn trung bình theo tháng |
| `sql/02_hieu_qua_su_kien.sql` | Tỷ lệ lấp đầy, doanh thu, tỷ lệ check-in từng sự kiện (CTE + LEFT JOIN) |
| `sql/03_ty_le_thanh_toan_theo_cong.sql` | Tỷ lệ thanh toán thành công theo cổng |
| `sql/04_duong_cong_ban_ve.sql` | % vé bán lũy kế theo số ngày trước giờ diễn (window function) |
| `sql/05_khung_gio_dat_ve.sql` | Số đơn theo thứ × giờ (giờ Việt Nam) |
| `sql/06_khach_hang_quay_lai.sql` | Khách mua nhiều sự kiện và đóng góp doanh thu |
| `phan_tich_ban_ve.ipynb` | Notebook chạy các truy vấn trên, vẽ biểu đồ và nhận xét |

## Chạy lại

```bash
python manage.py migrate
python manage.py seed_demo --flush
pip install pandas matplotlib jupyter
cd analytics && jupyter nbconvert --to notebook --execute --inplace phan_tich_ban_ve.ipynb
```

Ngày tháng trong dữ liệu demo tính tương đối so với ngày chạy `seed_demo`, nên tháng trên biểu đồ sẽ khác nhau giữa các lần chạy; các tỷ lệ giữ nguyên.
