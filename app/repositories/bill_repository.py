from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.bill import Bill


class BillRepository:
    def list(self, db: Session, limit: int = 50) -> list[Bill]:
        statement = (
            select(Bill)
            .options(selectinload(Bill.items))
            .order_by(Bill.created_at.desc(), Bill.id.desc())
            .limit(limit)
        )
        return list(db.scalars(statement))

    def get(self, db: Session, bill_id: int) -> Bill | None:
        statement = (
            select(Bill)
            .options(selectinload(Bill.items))
            .where(Bill.id == bill_id)
        )
        return db.scalar(statement)

    def create(self, db: Session, bill: Bill) -> Bill:
        db.add(bill)
        db.commit()
        db.refresh(bill)
        return self.get(db, bill.id) or bill

    def update_payment(
        self, db: Session, bill: Bill, payment_status: str, upi_reference: str | None
    ) -> Bill:
        bill.payment_status = payment_status
        if upi_reference is not None:
            bill.upi_reference = upi_reference
        db.commit()
        db.refresh(bill)
        return self.get(db, bill.id) or bill
