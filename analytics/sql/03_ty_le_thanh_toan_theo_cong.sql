-- Tỷ lệ thanh toán thành công theo cổng (chỉ tính đơn đã có kết quả, bỏ đơn đang chờ)
SELECT
    provider                                                   AS cong,
    COUNT(*)                                                   AS so_don,
    SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END)        AS thanh_cong,
    ROUND(100.0 * SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) / COUNT(*), 1) AS ty_le_thanh_cong,
    SUM(CASE WHEN status = 'SUCCESS' THEN amount ELSE 0 END)   AS doanh_thu
FROM payments_paymenttransaction
WHERE status IN ('SUCCESS', 'FAILED', 'REFUNDED')
GROUP BY provider
ORDER BY so_don DESC;
