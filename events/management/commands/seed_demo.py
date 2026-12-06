"""
Tạo dữ liệu DEMO (giả lập) để chạy thử giao diện và phần phân tích dữ liệu.

    python manage.py seed_demo --flush           # xóa dữ liệu cũ rồi tạo mới
    python manage.py seed_demo --customers 800   # nhiều khách hơn

Dữ liệu sinh ngẫu nhiên có seed cố định nên lần nào chạy cũng ra cùng một bộ.
Đây KHÔNG phải dữ liệu bán vé thật.
"""
import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from bookings.models import Ticket
from events.models import Category, Event, EventMember, TicketType, Venue
from payments.models import OrderItem, PaymentTransaction

User = get_user_model()

HO = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi", "Đỗ", "Ngô", "Dương", "Lý"]
DEM = ["Văn", "Thị", "Minh", "Thu", "Đức", "Ngọc", "Hải", "Thanh", "Quang", "Khánh", "Bảo", "Gia"]
TEN = ["An", "Bình", "Châu", "Dũng", "Giang", "Hà", "Hùng", "Lan", "Linh", "Long", "Mai", "Nam",
       "Phúc", "Quân", "Sơn", "Tâm", "Trang", "Tú", "Vy", "Yến"]

CATEGORIES = ["Âm nhạc", "Sân khấu", "Thể thao", "Hội thảo", "Workshop"]
VENUES = [
    ("Sân vận động Mỹ Đình", "Lê Đức Thọ, Nam Từ Liêm, Hà Nội", 40000),
    ("Cung Văn hóa Hữu nghị", "91 Trần Hưng Đạo, Hoàn Kiếm, Hà Nội", 1200),
    ("Nhà hát Hòa Bình", "240 Đường 3/2, Quận 10, TP.HCM", 2300),
    ("SECC", "799 Nguyễn Văn Linh, Quận 7, TP.HCM", 8000),
    ("Cung Thể thao Tiên Sơn", "Phan Đăng Lưu, Hải Châu, Đà Nẵng", 6000),
]
# (tên, danh mục, chỉ số độ hot, các hạng vé [(tên, giá, số lượng)])
EVENTS = [
    ("Đêm nhạc Mùa Thu Hà Nội", "Âm nhạc", 0.9, [("VIP", 1500000, 200), ("Thường", 600000, 800)]),
    ("Rock Storm 2026", "Âm nhạc", 1.0, [("SVIP", 3000000, 100), ("VIP", 1800000, 400), ("GA", 800000, 2000)]),
    ("Liveshow Acoustic Chill", "Âm nhạc", 0.6, [("Bàn đôi", 1200000, 60), ("Ghế đơn", 450000, 300)]),
    ("Kịch Tấm Cám phiên bản mới", "Sân khấu", 0.5, [("Hạng A", 500000, 150), ("Hạng B", 300000, 350)]),
    ("Stand-up Comedy Saigon", "Sân khấu", 0.7, [("VIP", 700000, 100), ("Thường", 350000, 400)]),
    ("Giải chạy Marathon Đà Nẵng", "Thể thao", 0.8, [("42km", 1100000, 1000), ("21km", 800000, 1500),
                                                       ("5km", 300000, 3000)]),
    ("Chung kết Bóng rổ VBA", "Thể thao", 0.65, [("Courtside", 1500000, 80), ("Khán đài", 250000, 2500)]),
    ("Vietnam Data Summit", "Hội thảo", 0.55, [("Early bird", 900000, 200), ("Tiêu chuẩn", 1500000, 400)]),
    ("AI cho doanh nghiệp vừa và nhỏ", "Hội thảo", 0.45, [("Vé ngày", 1200000, 300)]),
    ("Workshop Vẽ màu nước", "Workshop", 0.35, [("Vé kèm dụng cụ", 450000, 40)]),
    ("Workshop Pha chế cà phê", "Workshop", 0.4, [("Vé tiêu chuẩn", 550000, 30)]),
    ("Đại nhạc hội EDM Tết", "Âm nhạc", 0.95, [("VVIP", 4000000, 150), ("VIP", 2000000, 800),
                                              ("GA", 900000, 5000)]),
]
POSTERS = ["events/posters/banner1_Uwh82CF.jpg", "events/posters/banner2.jpg", "events/posters/banner3.jpg"]
BANNERS = ["events/banners/banner2.jpg", "events/banners/banner3.jpg", "events/banners/banner_FaS1W12.jfif"]
DEMO_PASSWORD = "DemoPass#2026"


class Command(BaseCommand):
    help = "Tạo dữ liệu demo giả lập (người dùng, sự kiện, đơn hàng, vé, check-in)."

    def add_arguments(self, parser):
        parser.add_argument("--customers", type=int, default=3000)
        parser.add_argument("--seed", type=int, default=2026)
        parser.add_argument("--flush", action="store_true", help="Xóa dữ liệu sự kiện/đơn hàng cũ trước khi tạo")

    @transaction.atomic
    def handle(self, *args, **opts):
        rng = random.Random(opts["seed"])
        now = timezone.now().replace(minute=0, second=0, microsecond=0)

        if opts["flush"]:
            Ticket.objects.all().delete()
            OrderItem.objects.all().delete()
            PaymentTransaction.objects.all().delete()
            Event.objects.all().delete()
            Venue.objects.all().delete()
            Category.objects.all().delete()
            User.objects.filter(is_superuser=False).delete()

        cats = {name: Category.objects.get_or_create(name=name)[0] for name in CATEGORIES}
        venues = [Venue.objects.get_or_create(name=n, defaults={"address": a, "capacity": c})[0]
                  for n, a, c in VENUES]

        admin = self._user("admin_demo", "Quản trị", "Demo", is_staff=True, is_superuser=True)
        organizers = [self._user(f"btc{i}", "Ban tổ chức", str(i), bank_name="Demo Bank",
                                 bank_account_number=f"000000{i}", bank_account_holder=f"BTC DEMO {i}")
                      for i in range(1, 4)]
        staff = self._user("soatve_demo", "Nhân viên", "Soát vé")
        customers = []
        for i in range(opts["customers"]):
            ten = TEN[rng.randrange(len(TEN))]
            customers.append(User(
                username=f"khach{i:04d}", email=f"khach{i:04d}@example.com",
                first_name=f"{rng.choice(HO)} {rng.choice(DEM)}", last_name=ten,
                phone_number=f"09{rng.randrange(10**8):08d}",
                date_joined=now - timedelta(days=rng.randint(30, 400)),
            ))
        for u in customers:
            u.set_unusable_password()
        User.objects.bulk_create(customers)
        customers = list(User.objects.filter(username__startswith="khach"))
        # Mức "trung thành" của từng khách theo phân phối Pareto: số ít khách mua rất nhiều
        self.customer_weights = [rng.paretovariate(1.6) for _ in customers]

        # Sự kiện trải từ ~4 tháng trước đến ~2 tháng tới
        offsets = [-120, -95, -75, -60, -42, -28, -14, -5, 10, 25, 40, 60]
        n_orders = n_tickets = 0
        for idx, ((name, cat, hot, tiers), offset) in enumerate(zip(EVENTS, offsets, strict=True)):
            start = (timezone.localtime(now) + timedelta(days=offset)).replace(hour=rng.choice([18, 19, 20]))
            event = Event.objects.create(
                organizer=organizers[idx % 3], venue=venues[idx % len(venues)], category=cats[cat],
                name=name, location=venues[idx % len(venues)].address,
                description=f"<p><strong>{name}</strong> là sự kiện demo dùng để thử hệ thống.</p>",
                poster=POSTERS[idx % 3], banner=BANNERS[idx % 3],
                start_time=start, end_time=start + timedelta(hours=3),
                status=Event.Status.COMPLETED if offset < 0 else Event.Status.PUBLISHED,
            )
            EventMember.objects.create(event=event, user=event.organizer, role=EventMember.Role.ORGANIZER)
            EventMember.objects.create(event=event, user=staff, role=EventMember.Role.STAFF)
            types = [TicketType.objects.create(event=event, name=t, price=p, total_quantity=q)
                     for t, p, q in tiers]
            o, t = self._simulate_sales(rng, event, types, customers, now, hot)
            n_orders += o
            n_tickets += t

        # Vài sự kiện ở các trạng thái khác để thử quy trình duyệt
        for status, name in ((Event.Status.DRAFT, "Hòa nhạc giao hưởng mùa xuân"),
                             (Event.Status.PENDING, "Lễ hội ẩm thực đường phố")):
            ev = Event.objects.create(
                organizer=organizers[0], venue=venues[1], category=cats["Âm nhạc"], name=name,
                location=venues[1].address, description="<p>Sự kiện demo.</p>",
                poster=POSTERS[0], banner=BANNERS[0], status=status,
                start_time=now + timedelta(days=80), end_time=now + timedelta(days=80, hours=3))
            EventMember.objects.create(event=ev, user=organizers[0], role=EventMember.Role.ORGANIZER)
            TicketType.objects.create(event=ev, name="Thường", price=500000, total_quantity=500)

        self.stdout.write(self.style.SUCCESS(
            f"Đã tạo {Event.objects.count()} sự kiện, {len(customers)} khách, "
            f"{n_orders} đơn, {n_tickets} vé.\n"
            f"Tài khoản demo (mật khẩu {DEMO_PASSWORD}): {admin.username}, btc1..btc3, {staff.username}"))

    def _user(self, username, first, last, **extra):
        user, _ = User.objects.get_or_create(username=username, defaults={
            "email": f"{username}@example.com", "first_name": first, "last_name": last, **extra})
        user.set_password(DEMO_PASSWORD)
        user.save()
        return user

    def _simulate_sales(self, rng, event, types, customers, now, hot):
        """Sinh đơn hàng trong cửa sổ mở bán 45 ngày trước giờ diễn, dồn về gần ngày diễn."""
        sale_start = event.start_time - timedelta(days=45)
        sale_end = min(event.start_time, now)
        if sale_end <= sale_start:
            return 0, 0
        window = (sale_end - sale_start).total_seconds()
        capacity = sum(t.total_quantity for t in types)
        # Mục tiêu bán: phụ thuộc độ hot, có nhiễu; sự kiện sắp tới mới bán được một phần
        target_ratio = min(0.97, max(0.15, rng.gauss(0.35 + 0.6 * hot, 0.08)))
        elapsed_share = window / timedelta(days=45).total_seconds()
        target = int(capacity * target_ratio * elapsed_share ** 1.6)
        target = min(target, 6000)  # giới hạn để lệnh chạy nhanh

        remaining = {t.id: t.total_quantity for t in types}
        weights = [1 / float(t.price) ** 0.6 for t in types]  # vé rẻ bán được nhiều hơn
        orders, items, tickets, created_times = [], [], [], []
        sold = 0
        seq = 0
        while sold < target:
            seq += 1
            tt = rng.choices(types, weights=weights)[0]
            qty = min(rng.choices([1, 2, 3, 4], weights=[45, 38, 10, 7])[0], remaining[tt.id])
            if qty <= 0:
                if all(v <= 0 for v in remaining.values()):
                    break
                continue
            # Phân bố thời điểm đặt: Beta(2.2, 1) dồn về cuối cửa sổ bán
            created = sale_start + timedelta(seconds=window * rng.betavariate(2.2, 1.0))
            # giờ đặt theo giờ Việt Nam
            created = timezone.localtime(created).replace(hour=rng.choices(range(24), weights=HOUR_WEIGHTS)[0])
            if created > now:
                created = now - timedelta(minutes=rng.randint(5, 600))
            provider = rng.choices(["vnpay", "zalopay", "stripe"], weights=[55, 30, 15])[0]
            # Giả định: thẻ quốc tế (Stripe) bị từ chối nhiều hơn ví điện tử
            ok_rate = {"vnpay": 0.84, "zalopay": 0.89, "stripe": 0.71}[provider]
            roll = rng.random()
            status = (PaymentTransaction.Status.SUCCESS if roll < ok_rate else
                      PaymentTransaction.Status.FAILED if roll < 0.97 else PaymentTransaction.Status.PENDING)
            if status == PaymentTransaction.Status.PENDING and created < now - timedelta(hours=1):
                status = PaymentTransaction.Status.FAILED  # đơn bỏ dở lâu coi như hủy
            buyer = rng.choices(customers, weights=self.customer_weights)[0]
            order = PaymentTransaction(
                user=buyer, event=event, order_id=f"DEMO{event.id.hex[:4].upper()}{seq:05d}",
                provider=provider,
                amount=tt.price * qty, status=status, created_at=created,
                paid_at=created + timedelta(minutes=rng.randint(1, 8)) if status == "SUCCESS" else None,
            )
            orders.append(order)
            created_times.append(created)
            items.append((order, tt, qty))
            if status == PaymentTransaction.Status.SUCCESS:
                remaining[tt.id] -= qty
                sold += qty

        PaymentTransaction.objects.bulk_create(orders)
        # auto_now_add ghi đè created_at (cả trên đối tượng) khi tạo, nên gán lại thời điểm giả lập
        for order, created in zip(orders, created_times, strict=True):
            order.created_at = created
        PaymentTransaction.objects.bulk_update(orders, ["created_at"], batch_size=500)
        OrderItem.objects.bulk_create([
            OrderItem(order=o, ticket_type=tt, quantity=q, unit_price=tt.price) for o, tt, q in items])

        past = event.end_time < now
        # Giả định tỷ lệ đến dự khác nhau theo loại sự kiện
        show_rate = {"Workshop": 0.95, "Sân khấu": 0.92, "Âm nhạc": 0.9, "Thể thao": 0.87,
                     "Hội thảo": 0.76}.get(event.category.name, 0.88)
        for order, tt, qty in items:
            if order.status != PaymentTransaction.Status.SUCCESS:
                continue
            for _ in range(qty):
                checked = past and rng.random() < show_rate
                tickets.append(Ticket(
                    event=event, ticket_type=tt, order=order, user=order.user,
                    customer_name=order.user.get_full_name(), customer_email=order.user.email,
                    status="CHECKED_IN" if checked else "PAID",
                    checkin_at=event.start_time - timedelta(minutes=rng.randint(-40, 75)) if checked else None,
                ))
        Ticket.objects.bulk_create(tickets)
        for tt in types:
            tt.remaining_quantity = remaining[tt.id]
            tt.save(update_fields=["remaining_quantity"])
        return len(orders), len(tickets)


# Tỷ trọng giờ đặt vé trong ngày (thấp lúc nửa đêm, cao buổi trưa và tối)
HOUR_WEIGHTS = [1, 0.5, 0.3, 0.2, 0.2, 0.4, 1, 2, 3, 3.5, 4, 4.5, 5, 4.5, 4, 4, 4.5, 5, 6, 7, 8, 7, 5, 3]
