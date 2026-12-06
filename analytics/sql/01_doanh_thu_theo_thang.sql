-- Doanh thu, số đơn thành công và giá trị đơn trung bình theo tháng (giờ Việt Nam)
SELECT
    strftime('%Y-%m', paid_at, '+7 hours')      AS thang,
    COUNT(*)                                     AS so_don,
    SUM(amount)                                  AS doanh_thu,
    ROUND(AVG(amount))                           AS gia_tri_don_tb
FROM payments_paymenttransaction
WHERE status = 'SUCCESS'
GROUP BY thang
ORDER BY thang;
