"""
Nghiệp vụ đơn hàng: kiểm tra giỏ vé, tạo đơn, xác nhận thanh toán, hoàn tiền.

Mọi thay đổi tồn kho và trạng thái đơn chạy trong transaction.atomic và khóa
dòng (select_for_update) để hai request đồng thời không bán vượt số vé hay
phát vé hai lần cho cùng một đơn.
"""
from __future__ import annotations

import logging
import secrets
import uuid
from dataclasses import dataclass

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from bookings.models import Ticket
from events.models import TicketType

from .gateways import VerifyResult
from .models import OrderItem, PaymentTransaction, WalletTransaction

logger = logging.getLogger(__name__)

MAX_PER_TICKET_TYPE = 10  # giới hạn số vé mỗi loại trong một đơn


class OrderError(Exception):
    """Lỗi nghiệp vụ hiển thị được cho người dùng."""


@dataclass
class CartLine:
    ticket_type: TicketType
    quantity: int

    @property
    def subtotal(self):
        return self.ticket_type.price * self.quantity


def parse_items(items_str: str) -> dict[str, int]:
    """
    "TICKET_TYPE_UUID-QTY,TICKET_TYPE_UUID-QTY" -> {uuid: qty}.
    UUID có dấu '-', nên tách từ phải sang (rsplit).
    """
    result: dict[str, int] = {}
    for part in (items_str or "").split(","):
        part = part.strip()
        if not part:
            continue
        tt_id, sep, qty_str = part.rpartition("-")
        if not sep:
            raise OrderError("Dữ liệu vé không hợp lệ.")
        try:
            uuid.UUID(tt_id)
            qty = int(qty_str)
        except ValueError:
            raise OrderError("Dữ liệu vé không hợp lệ.") from None
        result[tt_id] = result.get(tt_id, 0) + qty
    return result


class OrderService:

    @staticmethod
    def validate_cart(event, items_str: str) -> list[CartLine]:
        if not event.is_on_sale:
            raise OrderError("Sự kiện hiện không mở bán vé.")
        wanted = parse_items(items_str)
        if not wanted:
            raise OrderError("Vui lòng chọn ít nhất một vé.")
        types = {str(t.id): t for t in event.ticket_types.filter(id__in=wanted.keys())}
        lines = []
        for tt_id, qty in wanted.items():
            tt = types.get(tt_id)
            if tt is None:
                raise OrderError("Loại vé không thuộc sự kiện này.")
            if qty < 1 or qty > MAX_PER_TICKET_TYPE:
                raise OrderError(f"Số lượng vé '{tt.name}' phải từ 1 đến {MAX_PER_TICKET_TYPE}.")
            if qty > tt.remaining_quantity:
                raise OrderError(f"Vé '{tt.name}' chỉ còn {tt.remaining_quantity} vé.")
            lines.append(CartLine(tt, qty))
        return lines

    @staticmethod
    def new_order_id() -> str:
        # Chỉ gồm chữ và số để hợp lệ với mọi cổng (vnp_TxnRef, app_trans_id)
        return f"ORD{timezone.now():%y%m%d}{secrets.token_hex(4).upper()}"

    @staticmethod
    @transaction.atomic
    def create_order(user, event, lines: list[CartLine], provider: str) -> PaymentTransaction:
        order = PaymentTransaction.objects.create(
            user=user if user.is_authenticated else None,
            event=event,
            order_id=OrderService.new_order_id(),
            provider=provider,
            amount=sum(line.subtotal for line in lines),
            status=PaymentTransaction.Status.PENDING,
        )
        OrderItem.objects.bulk_create([
            OrderItem(order=order, ticket_type=line.ticket_type,
                      quantity=line.quantity, unit_price=line.ticket_type.price)
            for line in lines
        ])
        return order

    @staticmethod
    def confirm_payment(result: VerifyResult) -> PaymentTransaction | None:
        """
        Áp dụng kết quả đã xác thực từ cổng thanh toán vào đơn. Idempotent:
        gọi nhiều lần (trang return + webhook) chỉ phát vé một lần.
        """
        if not result.valid or not result.order_id:
            return None

        with transaction.atomic():
            order = (PaymentTransaction.objects.select_for_update()
                     .filter(order_id=result.order_id).first())
            if order is None:
                logger.warning("Không tìm thấy đơn %s", result.order_id)
                return None

            if order.status != PaymentTransaction.Status.PENDING:
                return order  # đã xử lý trước đó

            order.raw_response = result.raw
            if result.provider_ref:
                order.provider_ref = result.provider_ref

            if not result.paid:
                order.status = PaymentTransaction.Status.FAILED
                order.note = "Cổng thanh toán báo giao dịch không thành công."
                order.save()
                return order

            if result.amount is not None and int(result.amount) != int(order.amount):
                logger.critical("Số tiền không khớp đơn %s: cổng %s, đơn %s",
                                order.order_id, result.amount, order.amount)
                order.status = PaymentTransaction.Status.FAILED
                order.note = "Số tiền thanh toán không khớp đơn hàng."
                order.save()
                return order

            items = list(order.items.select_related("ticket_type"))
            locked = {t.id: t for t in TicketType.objects.select_for_update()
                      .filter(id__in=[i.ticket_type_id for i in items]).order_by("id")}

            if any(locked[i.ticket_type_id].remaining_quantity < i.quantity for i in items):
                # Khách đã trả tiền nhưng vé vừa hết: hoàn tiền vào ví, không phát vé
                order.status = PaymentTransaction.Status.REFUNDED
                order.note = "Hết vé khi xác nhận thanh toán, đã hoàn tiền vào ví."
                order.paid_at = timezone.now()
                order.save()
                BankingService.process_refund(order, reason="Hết vé")
                return order

            tickets = []
            for item in items:
                tt = locked[item.ticket_type_id]
                tt.remaining_quantity -= item.quantity
                tt.save(update_fields=["remaining_quantity"])
                for _ in range(item.quantity):
                    tickets.append(Ticket(
                        event=order.event, ticket_type=tt, order=order, user=order.user,
                        status="PAID",
                        customer_name=(order.user.get_full_name() or order.user.username) if order.user else "Khách",
                        customer_email=order.user.email if order.user else "",
                    ))
            Ticket.objects.bulk_create(tickets)

            order.status = PaymentTransaction.Status.SUCCESS
            order.paid_at = timezone.now()
            order.save()
            logger.info("Đơn %s thanh toán thành công, phát %d vé", order.order_id, len(tickets))
            return order

    @staticmethod
    def refund_order(order: PaymentTransaction, reason: str) -> bool:
        """Hoàn tiền một đơn đã thanh toán: hủy vé, trả lại tồn kho, cộng tiền vào ví khách."""
        with transaction.atomic():
            order = PaymentTransaction.objects.select_for_update().get(pk=order.pk)
            if order.status != PaymentTransaction.Status.SUCCESS:
                return False
            for item in order.items.all():
                TicketType.objects.filter(pk=item.ticket_type_id).update(
                    remaining_quantity=F("remaining_quantity") + item.quantity)
            order.tickets.exclude(status="CANCELLED").update(status="CANCELLED")
            order.status = PaymentTransaction.Status.REFUNDED
            order.note = reason[:255]
            order.save()
            BankingService.process_refund(order, reason=reason)
        return True


class BankingService:
    """Nghiệp vụ ngân hàng GIẢ LẬP (đồ án không kết nối ngân hàng thật)."""

    @staticmethod
    def process_refund(order: PaymentTransaction, reason: str = "") -> str | None:
        """Cộng tiền hoàn vào ví nội bộ của người mua. Khách vãng lai không có ví."""
        if order.user is None:
            logger.warning("[VÍ] Đơn %s của khách vãng lai, cần hoàn tiền thủ công.", order.order_id)
            return None
        ref = f"REF-{secrets.token_hex(4).upper()}"
        WalletTransaction.objects.create(
            user=order.user,
            amount=order.amount,
            transaction_type=WalletTransaction.Type.REFUND,
            description=f"Hoàn tiền đơn {order.order_id} ({reason}) - {ref}"[:255],
        )
        logger.info("[VÍ] Hoàn %s đ cho %s, đơn %s", order.amount, order.user, order.order_id)
        return ref

    @staticmethod
    def process_payout(bank_info: str, amount, organizer_name: str) -> dict:
        """Giả lập lệnh chuyển khoản cho ban tổ chức."""
        ref = f"PAY-{secrets.token_hex(4).upper()}"
        logger.info("[PAYOUT] %s | %s | %s đ | %s", organizer_name, bank_info, amount, ref)
        return {"success": True, "ref_code": ref}


def cancel_event_and_refund(event) -> tuple[int, int]:
    """Hủy sự kiện và hoàn tiền mọi đơn đã thanh toán. Trả về (số đơn, tổng tiền)."""
    from events.services import EventLifecycleService

    with transaction.atomic():
        EventLifecycleService(event).cancel_event()
        count, total = 0, 0
        for order in PaymentTransaction.objects.filter(event=event, status=PaymentTransaction.Status.SUCCESS):
            if OrderService.refund_order(order, reason=f"Sự kiện '{event.name}' bị hủy"):
                count += 1
                total += int(order.amount)
    return count, total
