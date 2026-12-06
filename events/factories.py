"""Hàm tạo dữ liệu dùng chung cho test (không phải file test)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from events.models import Event, EventMember, TicketType
from payments.gateways import VerifyResult
from payments.services import CartLine, OrderService

User = get_user_model()


def make_user(username, **extra):
    extra.setdefault("email", f"{username}@example.com")
    return User.objects.create_user(username=username, password="Matkhau#2026", **extra)


def make_event(organizer, status=Event.Status.PUBLISHED, days_ahead=7, **extra):
    now = timezone.now()
    fields = dict(
        organizer=organizer, name="Hòa nhạc thử", location="Hà Nội",
        poster="events/posters/p.jpg", banner="events/banners/b.jpg",
        start_time=now + timedelta(days=days_ahead), end_time=now + timedelta(days=days_ahead, hours=3),
        status=status, description="<p>Mô tả</p>",
    )
    fields.update(extra)
    event = Event.objects.create(**fields)
    EventMember.objects.create(event=event, user=organizer, role=EventMember.Role.ORGANIZER)
    return event


def make_ticket_type(event, name="VIP", price=100000, qty=50):
    return TicketType.objects.create(event=event, name=name, price=price, total_quantity=qty)


def make_order(user, event, lines, provider="vnpay"):
    """lines: [(ticket_type, quantity), ...]"""
    return OrderService.create_order(user, event, [CartLine(tt, q) for tt, q in lines], provider)


def make_paid_order(user, event, lines, provider="vnpay"):
    order = make_order(user, event, lines, provider)
    OrderService.confirm_payment(VerifyResult(
        valid=True, paid=True, order_id=order.order_id, provider_ref="TEST", amount=int(order.amount)))
    order.refresh_from_db()
    return order
