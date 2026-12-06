-- Khách hàng quay lại: số sự kiện khác nhau mỗi khách đã mua vé và chi tiêu
WITH kh AS (
    SELECT user_id,
           COUNT(DISTINCT event_id) AS so_su_kien,
           COUNT(*)                 AS so_don,
           SUM(amount)              AS chi_tieu
    FROM payments_paymenttransaction
    WHERE status = 'SUCCESS' AND user_id IS NOT NULL
    GROUP BY user_id
)
SELECT
    CASE WHEN so_su_kien >= 4 THEN '4+' ELSE CAST(so_su_kien AS TEXT) END AS nhom_so_su_kien,
    COUNT(*)                     AS so_khach,
    ROUND(AVG(chi_tieu))         AS chi_tieu_tb,
    SUM(chi_tieu)                AS tong_chi_tieu
FROM kh
GROUP BY nhom_so_su_kien
ORDER BY nhom_so_su_kien;
