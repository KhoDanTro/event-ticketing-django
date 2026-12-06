-- Đường cong bán vé: % vé của mỗi sự kiện đã bán được tính đến N ngày trước giờ diễn.
-- Chỉ xét sự kiện đã diễn ra để có đủ cả cửa sổ mở bán.
WITH ban AS (
    SELECT p.event_id,
           CAST(julianday(e.start_time) - julianday(p.paid_at) AS INTEGER) AS ngay_truoc,
           SUM(i.quantity) AS ve
    FROM payments_paymenttransaction p
    JOIN payments_orderitem i ON i.order_id = p.id
    JOIN events_event e       ON e.id = p.event_id
    WHERE p.status = 'SUCCESS' AND e.end_time < datetime('now')
    GROUP BY p.event_id, ngay_truoc
)
SELECT
    event_id,
    ngay_truoc,
    ve,
    ROUND(100.0 * SUM(ve) OVER (PARTITION BY event_id ORDER BY ngay_truoc DESC)
          / SUM(ve) OVER (PARTITION BY event_id), 2) AS phan_tram_luy_ke
FROM ban
ORDER BY event_id, ngay_truoc DESC;
