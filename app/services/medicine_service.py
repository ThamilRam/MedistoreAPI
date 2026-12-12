from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.medicine import Medicine
from app.models.stock_movement import StockMovement
from app.repositories.medicine_repository import MedicineRepository
from app.schemas.medicine import (
    CategoryBreakdown,
    InventorySummary,
    MedicineCreate,
    MedicineUpdate,
    StockAdjustment,
)


class DuplicateSkuError(ValueError):
    pass


class InsufficientStockError(ValueError):
    pass


class MedicineService:
    def __init__(self, repository: MedicineRepository | None = None):
        self.repository = repository or MedicineRepository()

    def list(
        self,
        db: Session,
        search: str | None = None,
        category: str | None = None,
        stock_status: str | None = None,
        sort_by: str = "name",
        sort_order: str = "asc",
    ) -> list[Medicine]:
        return self.repository.list(
            db,
            search=search,
            category=category,
            stock_status=stock_status,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    def get(self, db: Session, medicine_id: int) -> Medicine:
        medicine = self.repository.get(db, medicine_id)
        if medicine is None:
            raise LookupError("Medicine not found")
        return medicine

    def create(self, db: Session, data: MedicineCreate) -> Medicine:
        values = data.model_dump()
        self._ensure_unique_sku(db, values["sku"])
        try:
            return self.repository.create(db, values)
        except IntegrityError as error:
            db.rollback()
            raise DuplicateSkuError("A medicine with this SKU already exists") from error

    def update(
        self, db: Session, medicine_id: int, data: MedicineUpdate
    ) -> Medicine:
        medicine = self.get(db, medicine_id)
        values = data.model_dump()
        self._ensure_unique_sku(db, values["sku"], medicine_id)
        try:
            return self.repository.update(db, medicine, values)
        except IntegrityError as error:
            db.rollback()
            raise DuplicateSkuError("A medicine with this SKU already exists") from error

    def adjust_stock(
        self, db: Session, medicine_id: int, adjustment: StockAdjustment
    ) -> Medicine:
        medicine = self.get(db, medicine_id)
        if medicine.quantity + adjustment.delta < 0:
            raise InsufficientStockError(
                f"Cannot reduce stock by {abs(adjustment.delta)} when only {medicine.quantity} units are available"
            )
        return self.repository.adjust_stock(
            db,
            medicine,
            delta=adjustment.delta,
            reason=adjustment.reason,
            note=adjustment.note,
        )

    def delete(self, db: Session, medicine_id: int) -> None:
        self.repository.delete(db, self.get(db, medicine_id))

    def bulk_delete(self, db: Session, ids: list[int]) -> int:
        medicines = self.repository.get_by_ids(db, ids)
        if not medicines:
            return 0
        return self.repository.bulk_delete(db, medicines)

    def list_movements(
        self, db: Session, medicine_id: int | None = None, limit: int = 50
    ) -> list[StockMovement]:
        if medicine_id is not None:
            self.get(db, medicine_id)
        return self.repository.list_movements(db, medicine_id=medicine_id, limit=limit)

    def get_summary(self, db: Session) -> InventorySummary:
        medicines = self.repository.list(db)
        today = date.today()
        soon = today + timedelta(days=60)

        total_units = 0
        inventory_value = Decimal("0.00")
        low_stock_count = 0
        out_of_stock_count = 0
        expiring_soon_count = 0
        expired_count = 0
        by_category: dict[str, dict] = defaultdict(
            lambda: {"product_count": 0, "total_units": 0, "total_value": Decimal("0.00")}
        )

        for item in medicines:
            item_value = Decimal(item.unit_price) * item.quantity
            total_units += item.quantity
            inventory_value += item_value

            if item.quantity == 0:
                out_of_stock_count += 1
            elif item.quantity <= item.low_stock_threshold:
                low_stock_count += 1

            if item.expiry_date is not None:
                if item.expiry_date < today:
                    expired_count += 1
                elif item.expiry_date <= soon:
                    expiring_soon_count += 1

            bucket = by_category[item.category]
            bucket["product_count"] += 1
            bucket["total_units"] += item.quantity
            bucket["total_value"] += item_value

        categories = [
            CategoryBreakdown(
                category=category,
                product_count=stats["product_count"],
                total_units=stats["total_units"],
                total_value=stats["total_value"],
            )
            for category, stats in sorted(
                by_category.items(), key=lambda pair: pair[1]["total_value"], reverse=True
            )
        ]

        return InventorySummary(
            total_products=len(medicines),
            total_units=total_units,
            inventory_value=inventory_value,
            low_stock_count=low_stock_count,
            out_of_stock_count=out_of_stock_count,
            expiring_soon_count=expiring_soon_count,
            expired_count=expired_count,
            categories=categories,
        )

    def _ensure_unique_sku(
        self, db: Session, sku: str, exclude_id: int | None = None
    ) -> None:
        if self.repository.sku_exists(db, sku, exclude_id):
            raise DuplicateSkuError("A medicine with this SKU already exists")
