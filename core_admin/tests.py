"""Test cổng quản trị: duyệt sự kiện, xóa sự kiện có đơn, chống XSS trong thông báo."""
from django.test import TestCase

from events.factories import make_event, make_paid_order, make_ticket_type, make_user
from events.models import Event
from payments.models import PaymentTransaction


class AdminPortalTests(TestCase):
    def setUp(self):
        self.admin = make_user("admin", is_staff=True)
        self.org = make_user("org")
        self.client.force_login(self.admin)

    def action(self, event, action):
        return self.client.post(f"/portal/events/{event.id}/action/", {"action": action}, follow=True)

    def test_non_staff_blocked(self):
        self.client.force_login(self.org)
        self.assertEqual(self.client.get("/portal/").status_code, 403)

    def test_approve_only_pending(self):
        draft = make_event(self.org, status=Event.Status.DRAFT)
        self.action(draft, "approve")
        draft.refresh_from_db()
        self.assertEqual(draft.status, Event.Status.DRAFT)
        pending = make_event(self.org, status=Event.Status.PENDING)
        self.action(pending, "approve")
        pending.refresh_from_db()
        self.assertEqual(pending.status, Event.Status.PUBLISHED)

    def test_event_name_in_message_is_escaped(self):
        event = make_event(self.org, status=Event.Status.PENDING, name="<script>alert(1)</script>")
        resp = self.action(event, "approve")
        self.assertNotContains(resp, "<script>alert(1)</script>")
        self.assertContains(resp, "&lt;script&gt;")

    def test_delete_event_with_orders_cancels_and_refunds(self):
        event = make_event(self.org)
        order = make_paid_order(make_user("buyer"), event, [(make_ticket_type(event), 1)])
        self.action(event, "delete")
        self.assertTrue(Event.objects.filter(pk=event.pk, status=Event.Status.CANCELED).exists())
        order.refresh_from_db()
        self.assertEqual(order.status, PaymentTransaction.Status.REFUNDED)

    def test_delete_event_without_orders(self):
        event = make_event(self.org, status=Event.Status.DRAFT)
        self.action(event, "delete")
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())

    def test_dashboard_counts(self):
        event = make_event(self.org)
        make_paid_order(make_user("buyer"), event, [(make_ticket_type(event), 2)])
        stats = self.client.get("/portal/").context["stats"]
        self.assertEqual(stats["active_events_count"], 1)
        self.assertEqual(stats["tickets_sold"], 2)
