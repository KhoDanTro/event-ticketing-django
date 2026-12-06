"""Test đặt vé và soát vé."""
import json

from django.test import Client, TestCase

from events.factories import make_event, make_paid_order, make_ticket_type, make_user
from events.models import Event, EventMember


class BookingPageTests(TestCase):
    def setUp(self):
        self.org = make_user("org")

    def test_draft_event_cannot_be_booked(self):
        event = make_event(self.org, status=Event.Status.DRAFT)
        self.assertEqual(self.client.get(f"/bookings/booking/{event.id}/").status_code, 404)

    def test_paused_event_shows_page_but_blocks_post(self):
        event = make_event(self.org, is_sales_paused=True)
        tt = make_ticket_type(event)
        self.assertEqual(self.client.get(f"/bookings/booking/{event.id}/").status_code, 200)
        resp = self.client.post(f"/bookings/booking/{event.id}/", {f"ticket_qty_{tt.id}": "1"})
        self.assertRedirects(resp, f"/bookings/booking/{event.id}/", fetch_redirect_response=False)

    def test_post_redirects_to_checkout_with_valid_items_only(self):
        event = make_event(self.org)
        tt = make_ticket_type(event)
        resp = self.client.post(f"/bookings/booking/{event.id}/",
                                {f"ticket_qty_{tt.id}": "2", "ticket_qty_khong-ton-tai": "3"})
        self.assertIn("/payments/checkout/", resp["Location"])
        self.assertIn(f"{tt.id}-2", resp["Location"])
        self.assertNotIn("khong-ton-tai", resp["Location"])


class ScanTests(TestCase):
    def setUp(self):
        self.org = make_user("org")
        self.staff = make_user("staff")
        self.event = make_event(self.org)
        EventMember.objects.create(event=self.event, user=self.staff, role=EventMember.Role.STAFF)
        order = make_paid_order(make_user("buyer"), self.event, [(make_ticket_type(self.event), 1)])
        self.code = order.tickets.get().ticket_code

    def scan(self, user, code, client=None):
        client = client or Client()
        client.force_login(user)
        return client.post("/bookings/api/process-scan/", json.dumps({"ticket_code": code}),
                           content_type="application/json").json()

    def test_staff_checks_in_once(self):
        self.assertTrue(self.scan(self.staff, self.code)["success"])
        second = self.scan(self.staff, self.code)
        self.assertFalse(second["success"])
        self.assertEqual(second["error"], "Duplicate")

    def test_stranger_cannot_scan(self):
        self.assertEqual(self.scan(make_user("la"), self.code)["error"], "Unauthorized")

    def test_unknown_code_is_escaped(self):
        resp = self.scan(self.staff, "<img src=x onerror=alert(1)>")
        self.assertNotIn("<img", resp["message"])

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        resp = client.post("/bookings/api/process-scan/", json.dumps({"ticket_code": self.code}),
                           content_type="application/json")
        self.assertEqual(resp.status_code, 403)


class TicketQrTests(TestCase):
    def test_my_tickets_renders_inline_svg_qr(self):
        org = make_user("org")
        event = make_event(org)
        buyer = make_user("buyer")
        make_paid_order(buyer, event, [(make_ticket_type(event), 1)])
        self.client.force_login(buyer)
        resp = self.client.get("/bookings/my-tickets/")
        self.assertContains(resp, "<svg", count=None)
        self.assertNotContains(resp, "qrserver.com")
