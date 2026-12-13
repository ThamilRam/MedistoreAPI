from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.bill import Bill, BillItem
from app.repositories.bill_repository import BillRepository
from app.repositories.medicine_repository import MedicineRepository
from app.schemas.bill import BillCreate, BillPaymentUpdate
from app.services.medicine_service import InsufficientStockError


class BillService:
    def __init__(
        self,
        bill_repo: BillRepository | None = None,
        medicine_repo: MedicineRepository | None = None,
    ):
        self.bill_repo = bill_repo or BillRepository()
        self.medicine_repo = medicine_repo or MedicineRepository()

    def list(self, db: Session, limit: int = 50) -> list[Bill]:
        return self.bill_repo.list(db, limit=limit)

    def get(self, db: Session, bill_id: int) -> Bill:
        bill = self.bill_repo.get(db, bill_id)
        if bill is None:
            raise LookupError("Bill not found")
        return bill

    def create(self, db: Session, data: BillCreate) -> Bill:
        # Aggregate quantities per medicine_id in case duplicate lines were sent
        requested: dict[int, int] = {}
        for item in data.items:
            requested[item.medicine_id] = requested.get(item.medicine_id, 0) + item.quantity

        medicines_by_id = {}
        for med_id, qty in requested.items():
            medicine = self.medicine_repo.get(db, med_id)
            if medicine is None:
                raise LookupError(f"Medicine ID {med_id} not found")
            if medicine.quantity < qty:
                raise InsufficientStockError(
                    f"Insufficient stock for {medicine.name}: requested {qty}, available {medicine.quantity}"
                )
            medicines_by_id[med_id] = medicine

        subtotal = Decimal("0.00")
        item_discount_total = Decimal("0.00")
        bill_items: list[BillItem] = []
        for item in data.items:
            medicine = medicines_by_id[item.medicine_id]
            qty = item.quantity
            unit_price = Decimal(medicine.unit_price)
            line_subtotal = (unit_price * qty).quantize(Decimal("0.01"))
            item_discount = (
                line_subtotal * item.discount_percentage / Decimal("100")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line_total = line_subtotal - item_discount
            subtotal += line_subtotal
            item_discount_total += item_discount
            bill_items.append(
                BillItem(
                    medicine_id=medicine.id,
                    medicine_name=medicine.name,
                    sku=medicine.sku,
                    quantity=qty,
                    unit_price=unit_price,
                    discount_percentage=item.discount_percentage,
                    discount_amount=item_discount,
                    line_total=line_total,
                )
            )

        subtotal_after_item_discounts = subtotal - item_discount_total
        if data.discount is not None:
            bill_discount = min(data.discount, subtotal_after_item_discounts)
        else:
            bill_discount = (
                subtotal_after_item_discounts
                * data.discount_percentage
                / Decimal("100")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        discount = item_discount_total + bill_discount
        total_amount = subtotal - discount

        now = datetime.now(timezone.utc)
        bill_number = f"INV-{now.strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}"
        payment_status = data.payment_status or (
            "PAID" if data.payment_method == "QR" else "PENDING"
        )

        # Deduct stock and record stock movements inside the same transaction
        for med_id, qty in requested.items():
            medicine = medicines_by_id[med_id]
            previous_qty = medicine.quantity
            medicine.quantity = previous_qty - qty
            medicine.updated_at = now
            self.medicine_repo.add_movement(
                db,
                medicine_id=medicine.id,
                medicine_name=medicine.name,
                sku=medicine.sku,
                change_amount=-qty,
                previous_quantity=previous_qty,
                new_quantity=medicine.quantity,
                reason=f"Billed ({data.payment_method})",
                note=f"Bill {bill_number} · {data.customer_name}",
            )

        bill = Bill(
            bill_number=bill_number,
            customer_name=data.customer_name,
            customer_phone=data.customer_phone,
            delivery_address=data.delivery_address,
            payment_method=data.payment_method,
            payment_status=payment_status,
            upi_reference=data.upi_reference,
            subtotal=subtotal,
            discount_percentage=data.discount_percentage,
            discount=discount,
            total_amount=total_amount,
            notes=data.notes,
            items=bill_items,
        )
        return self.bill_repo.create(db, bill)

    def update_payment(
        self, db: Session, bill_id: int, data: BillPaymentUpdate
    ) -> Bill:
        bill = self.get(db, bill_id)
        return self.bill_repo.update_payment(
            db, bill, data.payment_status, data.upi_reference
        )
