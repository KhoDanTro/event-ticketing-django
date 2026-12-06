"""Test số liệu báo cáo sự kiện."""
from django.test import TestCase

from events.factories import make_event, make_order, make_paid_order, make_ticket_type, make_user
from reports.views import event_report


class EventReportTests(TestCase):
    def setUp(self):
        self.org = make_user("org")
        self.event = make_event(self.org)
        self.vip = make_ticket_type(self.event, "VIP", 200000, qty=10)
        self.std = make_ticket_type(self.event, "Thường", 50000, qty=100)
        buyer = make_user("buyer")
        make_paid_order(buyer, self.event, [(self.vip, 2), (self.std, 4)])
        make_order(buyer, self.event, [(self.std, 1)])  # đơn bỏ dở, không tính doanh thu

    def test_numbers(self):
        r = event_report(self.event)
        self.assertEqual(r["total_revenue"], 600000)
        self.assertEqual(r["total_tickets"], 6)
        self.assertEqual(r["orders_total"], 2)
        self.assertEqual(r["conversion_rate"], 50.0)
        by_name = {row["name"]: row for row in r["by_type"]}
        self.assertEqual(by_name["VIP"]["revenue"], 400000)
        self.assertEqual(by_name["VIP"]["sell_through"], 20.0)
        self.assertEqual(len(r["values"]), 1)

    def test_view_permission_and_chart_data_are_lists(self):
        self.client.force_login(make_user("la"))
        self.assertEqual(self.client.get(f"/reports/event/{self.event.id}/").status_code, 403)
        self.client.force_login(self.org)
        resp = self.client.get(f"/reports/event/{self.event.id}/")
        self.assertEqual(resp.status_code, 200)
        self.assertIsInstance(resp.context["chart_data"], list)
