from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, asc, case, desc, func, or_, select
from sqlalchemy.orm import Session

from app.models.medicine import Medicine
from app.models.stock_movement import StockMovement

SORTABLE_COLUMNS = {
    "name": Medicine.name,
    "sku": Medicine.sku,
    "category": Medicine.category,
    "quantity": Medicine.quantity,
    "unit_price": Medicine.unit_price,
    "expiry_date": Medicine.expiry_date,
    "updated_at": Medicine.updated_at,
}


class MedicineRepository:
    def summary_data(self, db: Session, *, today: date, soon: date):
        value = Medicine.unit_price * Medicine.quantity
        out_of_stock = Medicine.quantity == 0
        low_stock = and_(
            Medicine.quantity > 0,
            Medicine.quantity <= Medicine.low_stock_threshold,
        )
        expired = and_(
            Medicine.expiry_date.is_not(None),
            Medicine.expiry_date < today,
        )
        expiring_soon = and_(
            Medicine.expiry_date.is_not(None),
            Medicine.expiry_date >= today,
            Medicine.expiry_date <= soon,
        )
        needs_attention = or_(
            out_of_stock,
            low_stock,
            and_(Medicine.expiry_date.is_not(None), Medicine.expiry_date <= soon),
        )

        totals = db.execute(
            select(
                func.count(Medicine.id).label("total_products"),
                func.coalesce(func.sum(Medicine.quantity), 0).label("total_units"),
                func.coalesce(func.sum(value), 0).label("inventory_value"),
                func.coalesce(
                    func.sum(case((low_stock, 1), else_=0)), 0
                ).label("low_stock_count"),
                func.coalesce(
                    func.sum(case((out_of_stock, 1), else_=0)), 0
                ).label("out_of_stock_count"),
                func.coalesce(
                    func.sum(case((expiring_soon, 1), else_=0)), 0
                ).label("expiring_soon_count"),
                func.coalesce(
                    func.sum(case((expired, 1), else_=0)), 0
                ).label("expired_count"),
            )
        ).one()

        categories = db.execute(
            select(
                Medicine.category.label("category"),
                func.count(Medicine.id).label("product_count"),
                func.coalesce(func.sum(Medicine.quantity), 0).label("total_units"),
                func.coalesce(func.sum(value), 0).label("total_value"),
            )
            .group_by(Medicine.category)
            .order_by(func.sum(value).desc(), Medicine.category.asc())
        ).all()

        supplier_name = func.coalesce(
            func.nullif(Medicine.supplier, ""),
            "Unassigned supplier",
        )
        suppliers = db.execute(
            select(
                supplier_name.label("name"),
                func.count(Medicine.id).label("products"),
                func.coalesce(func.sum(Medicine.quantity), 0).label("units"),
                func.coalesce(func.sum(value), 0).label("value"),
                func.coalesce(
                    func.sum(case((or_(out_of_stock, low_stock), 1), else_=0)), 0
                ).label("alerts"),
            )
            .group_by(supplier_name)
            .order_by(func.sum(value).desc(), supplier_name.asc())
        ).all()

        alerts = list(
            db.scalars(
                select(Medicine)
                .where(needs_attention)
                .order_by(Medicine.name.asc(), Medicine.id.asc())
                .limit(8)
            )
        )
        return totals, categories, suppliers, alerts

    def list(
        self,
        db: Session,
        search: str | None = None,
        category: str | None = None,
        stock_status: str | None = None,
        sort_by: str = "name",
        sort_order: str = "asc",
    ) -> list[Medicine]:
        statement = self._filtered_statement(
            search=search, category=category, stock_status=stock_status
        )
        column = SORTABLE_COLUMNS.get(sort_by, Medicine.name)
        order_fn = desc if sort_order == "desc" else asc
        statement = statement.order_by(order_fn(column), Medicine.id.asc())

        return list(db.scalars(statement))

    def list_page(
        self,
        db: Session,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        category: str | None = None,
        stock_status: str | None = None,
        sort_by: str = "name",
        sort_order: str = "asc",
    ) -> tuple[list[Medicine], int]:
        statement = self._filtered_statement(
            search=search, category=category, stock_status=stock_status
        )
        total = db.scalar(
            select(func.count()).select_from(statement.order_by(None).subquery())
        ) or 0
        column = SORTABLE_COLUMNS.get(sort_by, Medicine.name)
        order_fn = desc if sort_order == "desc" else asc
        page_statement = statement.order_by(order_fn(column), Medicine.id.asc())
        page_statement = page_statement.offset(offset).limit(limit)
        return list(db.scalars(page_statement)), total

    def _filtered_statement(
        self,
        *,
        search: str | None,
        category: str | None,
        stock_status: str | None,
    ):
        statement = select(Medicine)
        if search:
            escaped_search = (
                search.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            term = f"%{escaped_search}%"
            statement = statement.where(
                or_(
                    Medicine.name.ilike(term, escape="\\"),
                    Medicine.category.ilike(term, escape="\\"),
                    Medicine.sku.ilike(term, escape="\\"),
                    Medicine.supplier.ilike(term, escape="\\"),
                )
            )

        if category and category.lower() != "all categories":
            statement = statement.where(Medicine.category == category)

        today = date.today()
        if stock_status == "out":
            statement = statement.where(Medicine.quantity == 0)
        elif stock_status == "low":
            statement = statement.where(
                Medicine.quantity > 0,
                Medicine.quantity <= Medicine.low_stock_threshold,
            )
        elif stock_status == "in":
            statement = statement.where(
                Medicine.quantity > Medicine.low_stock_threshold
            )
        elif stock_status == "expiring":
            soon = today + timedelta(days=60)
            statement = statement.where(
                Medicine.expiry_date.is_not(None),
                Medicine.expiry_date >= today,
                Medicine.expiry_date <= soon,
            )
        elif stock_status == "expired":
            statement = statement.where(
                Medicine.expiry_date.is_not(None),
                Medicine.expiry_date < today,
            )
        elif stock_status == "expiring_or_expired":
            soon = today + timedelta(days=60)
            statement = statement.where(
                Medicine.expiry_date.is_not(None),
                Medicine.expiry_date <= soon,
            )

        return statement

    def get(self, db: Session, medicine_id: int) -> Medicine | None:
        return db.get(Medicine, medicine_id)

    def get_by_ids(self, db: Session, ids: list[int]) -> list[Medicine]:
        statement = select(Medicine).where(Medicine.id.in_(ids))
        return list(db.scalars(statement))

    def create(self, db: Session, values: dict) -> Medicine:
        medicine = Medicine(**values)
        db.add(medicine)
        db.flush()
        self.add_movement(
            db,
            medicine_id=medicine.id,
            medicine_name=medicine.name,
            sku=medicine.sku,
            change_amount=medicine.quantity,
            previous_quantity=0,
            new_quantity=medicine.quantity,
            reason="Initial stock",
            note="Added to inventory",
        )
        db.commit()
        db.refresh(medicine)
        return medicine

    def update(self, db: Session, medicine: Medicine, values: dict) -> Medicine:
        previous_quantity = medicine.quantity
        for field, value in values.items():
            setattr(medicine, field, value)
        medicine.updated_at = datetime.now(timezone.utc)
        if medicine.quantity != previous_quantity:
            self.add_movement(
                db,
                medicine_id=medicine.id,
                medicine_name=medicine.name,
                sku=medicine.sku,
                change_amount=medicine.quantity - previous_quantity,
                previous_quantity=previous_quantity,
                new_quantity=medicine.quantity,
                reason="Product edited",
                note="Quantity updated via product edit",
            )
        db.commit()
        db.refresh(medicine)
        return medicine

    def adjust_stock(
        self,
        db: Session,
        medicine: Medicine,
        delta: int,
        reason: str,
        note: str | None = None,
    ) -> Medicine:
        previous_quantity = medicine.quantity
        medicine.quantity = previous_quantity + delta
        medicine.updated_at = datetime.now(timezone.utc)
        self.add_movement(
            db,
            medicine_id=medicine.id,
            medicine_name=medicine.name,
            sku=medicine.sku,
            change_amount=delta,
            previous_quantity=previous_quantity,
            new_quantity=medicine.quantity,
            reason=reason,
            note=note,
        )
        db.commit()
        db.refresh(medicine)
        return medicine

    def delete(self, db: Session, medicine: Medicine) -> None:
        if medicine.quantity > 0:
            self.add_movement(
                db,
                medicine_id=None,
                medicine_name=medicine.name,
                sku=medicine.sku,
                change_amount=-medicine.quantity,
                previous_quantity=medicine.quantity,
                new_quantity=0,
                reason="Item removed",
                note="Deleted from inventory",
            )
        db.delete(medicine)
        db.commit()

    def bulk_delete(self, db: Session, medicines: list[Medicine]) -> int:
        count = len(medicines)
        for medicine in medicines:
            if medicine.quantity > 0:
                self.add_movement(
                    db,
                    medicine_id=None,
                    medicine_name=medicine.name,
                    sku=medicine.sku,
                    change_amount=-medicine.quantity,
                    previous_quantity=medicine.quantity,
                    new_quantity=0,
                    reason="Bulk removed",
                    note="Deleted via bulk action",
                )
            db.delete(medicine)
        db.commit()
        return count

    def sku_exists(self, db: Session, sku: str, exclude_id: int | None = None) -> bool:
        statement = select(Medicine.id).where(
            func.lower(Medicine.sku) == sku.strip().lower()
        )
        if exclude_id is not None:
            statement = statement.where(Medicine.id != exclude_id)
        return db.scalar(statement) is not None

    def add_movement(
        self,
        db: Session,
        *,
        medicine_id: int | None,
        medicine_name: str,
        sku: str,
        change_amount: int,
        previous_quantity: int,
        new_quantity: int,
        reason: str,
        note: str | None = None,
    ) -> StockMovement:
        movement = StockMovement(
            medicine_id=medicine_id,
            medicine_name=medicine_name,
            sku=sku,
            change_amount=change_amount,
            previous_quantity=previous_quantity,
            new_quantity=new_quantity,
            reason=reason,
            note=note,
        )
        db.add(movement)
        return movement

    def list_movements(
        self, db: Session, medicine_id: int | None = None, limit: int = 50
    ) -> list[StockMovement]:
        statement = (
            select(StockMovement)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .limit(limit)
        )
        if medicine_id is not None:
            statement = statement.where(StockMovement.medicine_id == medicine_id)
        return list(db.scalars(statement))
