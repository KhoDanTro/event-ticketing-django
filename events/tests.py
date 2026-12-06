"""Test phân quyền theo sự kiện, hiển thị sự kiện, loại vé, ví ban tổ chức."""
from django.test import TestCase

from events.factories import make_event, make_paid_order, make_ticket_type, make_user
from events.models import Event, EventMember, TicketType
from payments.models import PaymentTransaction, WalletTransaction, WithdrawalRequest


class TicketTypeModelTests(TestCase):
    def test_remaining_quantity_initialised_on_create(self):
        event = make_event(make_user("org"))
        tt = TicketType.objects.create(event=event, name="VIP", price=1000, total_quantity=40)
        self.assertEqual(tt.remaining_quantity, 40)


class EventVisibilityTests(TestCase):
    def setUp(self):
        self.org = make_user("org")
        self.draft = make_event(self.org, status=Event.Status.DRAFT)

    def test_draft_hidden_from_public_but_visible_to_owner(self):
        self.assertEqual(self.client.get(f"/event/{self.draft.id}/").status_code, 404)
        self.client.force_login(self.org)
        self.assertEqual(self.client.get(f"/event/{self.draft.id}/").status_code, 200)

    def test_home_lists_only_published(self):
        live = make_event(self.org, name="Đang bán")
        names = [e.name for e in self.client.get("/").context["events"]]
        self.assertEqual(names, [live.name])

    def test_description_is_sanitized(self):
        self.draft.description = '<p onclick="x()">Hi</p><script>alert(1)</script><a href="javascript:x">l</a>'
        self.draft.save()
        self.draft.refresh_from_db()
        self.assertNotIn("<script", self.draft.description)
        self.assertNotIn("onclick", self.draft.description)
        self.assertNotIn("javascript:", self.draft.description)
        self.assertIn("<p>Hi</p>", self.draft.description)


class EventPermissionTests(TestCase):
    def setUp(self):
        self.org = make_user("org")
        self.cohost = make_user("cohost")
        self.staff = make_user("staff")
        self.stranger = make_user("stranger")
        self.event = make_event(self.org)
        EventMember.objects.create(event=self.event, user=self.cohost, role=EventMember.Role.ORGANIZER)
        EventMember.objects.create(event=self.event, user=self.staff, role=EventMember.Role.STAFF)
        self.base = f"/organizer/event/{self.event.id}"

    def test_stranger_cannot_change_event_status(self):
        self.client.force_login(self.stranger)
        resp = self.client.post(f"{self.base}/settings/", {"action": "unpublish"})
        self.assertEqual(resp.status_code, 403)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.PUBLISHED)

    def test_checkin_staff_cannot_manage_or_cancel(self):
        self.client.force_login(self.staff)
        for path in ("/", "/tickets/", "/settings/", "/staff/"):
            self.assertEqual(self.client.get(f"{self.base}{path}").status_code, 403, path)
        self.client.post(f"{self.base}/", {"action": "cancel_event"})
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.PUBLISHED)

    def test_cohost_can_manage_but_not_cancel_or_edit_staff(self):
        self.client.force_login(self.cohost)
        self.assertEqual(self.client.get(f"{self.base}/tickets/").status_code, 200)
        self.assertEqual(self.client.get(f"{self.base}/staff/").status_code, 403)
        self.client.post(f"{self.base}/", {"action": "cancel_event"})
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.PUBLISHED)

    def test_owner_cancel_refunds_paid_orders(self):
        buyer = make_user("buyer")
        tt = make_ticket_type(self.event, qty=10)
        order = make_paid_order(buyer, self.event, [(tt, 2)])
        self.client.force_login(self.org)
        self.client.post(f"{self.base}/", {"action": "cancel_event"})
        self.event.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.CANCELED)
        self.assertEqual(order.status, PaymentTransaction.Status.REFUNDED)
        self.assertEqual(WalletTransaction.objects.get(user=buyer).amount, order.amount)
        self.assertFalse(order.tickets.exclude(status="CANCELLED").exists())

    def test_withdraw_review_only_from_pending(self):
        self.client.force_login(self.org)
        self.client.post(f"{self.base}/settings/", {"action": "cancel"})
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.PUBLISHED)  # đang bán thì không gỡ về nháp được


class TicketTypeViewTests(TestCase):
    def setUp(self):
        self.org = make_user("org")
        self.event = make_event(self.org, status=Event.Status.DRAFT)
        self.client.force_login(self.org)
        self.url = f"/organizer/event/{self.event.id}/tickets/"

    def test_invalid_input_does_not_crash(self):
        resp = self.client.post(self.url, {"name": "X", "price": "", "quantity": "-5"})
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(self.event.ticket_types.exists())

    def test_valid_ticket_type_created(self):
        self.client.post(self.url, {"name": "VIP", "price": "500000", "quantity": "100"})
        tt = self.event.ticket_types.get()
        self.assertEqual((tt.total_quantity, tt.remaining_quantity), (100, 100))


class FinanceTests(TestCase):
    def setUp(self):
        self.org = make_user("org", bank_name="Demo Bank", bank_account_number="0001")
        self.event = make_event(self.org)
        tt = make_ticket_type(self.event, price=100000, qty=10)
        make_paid_order(make_user("buyer"), self.event, [(tt, 3)])
        self.client.force_login(self.org)

    def test_revenue_counts_each_order_once(self):
        resp = self.client.get("/organizer/finance/")
        self.assertEqual(resp.context["total_revenue"], 300000)

    def test_cannot_withdraw_more_than_balance(self):
        self.client.post("/organizer/finance/", {"amount": "300001"})
        self.assertFalse(WithdrawalRequest.objects.exists())
        self.client.post("/organizer/finance/", {"amount": "300000"})
        self.assertEqual(WithdrawalRequest.objects.get().amount, 300000)


class SeedDemoCommandTests(TestCase):
    def test_seed_demo_creates_consistent_data(self):
        from io import StringIO

        from django.core.management import call_command
        from django.db.models import Sum

        from bookings.models import Ticket

        call_command("seed_demo", customers=30, stdout=StringIO())
        self.assertTrue(PaymentTransaction.objects.filter(status="SUCCESS").exists())
        # Số vé phát ra = tổng số lượng trong các đơn thành công
        sold = PaymentTransaction.objects.filter(status="SUCCESS").aggregate(q=Sum("items__quantity"))["q"]
        self.assertEqual(Ticket.objects.count(), sold)
        for tt in TicketType.objects.all():
            self.assertGreaterEqual(tt.remaining_quantity, 0)
