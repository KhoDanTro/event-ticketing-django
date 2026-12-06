-- Hiệu quả từng sự kiện: công suất, vé bán, tỷ lệ lấp đầy, doanh thu, tỷ lệ check-in
WITH cap AS (
    SELECT event_id, SUM(total_quantity) AS cong_suat
    FROM events_tickettype GROUP BY event_id
),
ve AS (
    SELECT event_id,
           COUNT(*)                                            AS ve_ban,
           SUM(CASE WHEN status = 'CHECKED_IN' THEN 1 ELSE 0 END) AS ve_check_in
    FROM events_ticket WHERE status <> 'CANCELLED' GROUP BY event_id
),
dt AS (
    SELECT event_id, SUM(amount) AS doanh_thu
    FROM payments_paymenttransaction WHERE status = 'SUCCESS' GROUP BY event_id
)
SELECT
    e.name                                              AS su_kien,
    c.name                                              AS danh_muc,
    date(e.start_time, '+7 hours')                      AS ngay_dien,
    e.status                                            AS trang_thai,
    cap.cong_suat,
    COALESCE(ve.ve_ban, 0)                              AS ve_ban,
    ROUND(100.0 * COALESCE(ve.ve_ban, 0) / cap.cong_suat, 1) AS ty_le_lap_day,
    COALESCE(dt.doanh_thu, 0)                           AS doanh_thu,
    CASE WHEN e.end_time < datetime('now')
         THEN ROUND(100.0 * ve.ve_check_in / ve.ve_ban, 1) END AS ty_le_check_in
FROM events_event e
JOIN cap            ON cap.event_id = e.id
LEFT JOIN ve        ON ve.event_id = e.id
LEFT JOIN dt        ON dt.event_id = e.id
LEFT JOIN events_category c ON c.id = e.category_id
WHERE e.status IN ('PUBLISHED', 'COMPLETED')
ORDER BY e.start_time;
