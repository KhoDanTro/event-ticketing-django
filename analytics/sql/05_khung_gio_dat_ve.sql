-- Số đơn theo thứ trong tuần và giờ trong ngày (giờ Việt Nam). 0 = Chủ nhật.
SELECT
    CAST(strftime('%w', created_at, '+7 hours') AS INTEGER) AS thu,
    CAST(strftime('%H', created_at, '+7 hours') AS INTEGER) AS gio,
    COUNT(*)                                                AS so_don
FROM payments_paymenttransaction
GROUP BY thu, gio;
