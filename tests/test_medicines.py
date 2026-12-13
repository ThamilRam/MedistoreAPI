import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.routes.medicines import (
    adjust_medicine_stock,
    bulk_delete_medicines,
    create_medicine,
    delete_medicine,
    get_inventory_summary,
    list_medicines,
    list_medicine_page,
    list_stock_movements,
    update_medicine,
)
from app.db.base import Base
from app.models.medicine import Medicine  # noqa: F401
from app.models.stock_movement import StockMovement  # noqa: F401
from app.schemas.medicine import (
    BulkDeleteRequest,
    MedicineCreate,
    MedicineUpdate,
    StockAdjustment,
)


class MedicinesApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(bind=self.engine)
        Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_create_list_update_and_case_insensitive_sku(self):
        created = create_medicine(
            MedicineCreate(
                name="  Paracetamol 500mg  ",
                category="Prescription",
                sku="RX-100",
                quantity=25,
                low_stock_threshold=10,
                unit_price=Decimal("5.50"),
                expiry_date=date.today() + timedelta(days=30),
                supplier="  PharmaCo  ",
            ),
            db=self.db,
        )
        self.assertEqual(created.name, "Paracetamol 500mg")
        self.assertEqual(created.supplier, "PharmaCo")

        # Duplicate SKU with different case should raise 409
        with self.assertRaises(HTTPException) as ctx:
            create_medicine(
                MedicineCreate(
                    name="Another Med",
                    category="Prescription",
                    sku="rx-100",
                    quantity=5,
                    unit_price=Decimal("2.00"),
                ),
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 409)

        # Update quantity records movement
        updated = update_medicine(
            created.id,
            MedicineUpdate(
                name="Paracetamol 500mg",
                category="Prescription",
                sku="RX-100",
                quantity=30,
                low_stock_threshold=10,
                unit_price=Decimal("5.50"),
                expiry_date=date.today() + timedelta(days=30),
                supplier="PharmaCo",
            ),
            db=self.db,
        )
        self.assertEqual(updated.quantity, 30)

        movements = list_stock_movements(limit=10, db=self.db)
        self.assertEqual(len(movements), 2)
        self.assertEqual(movements[0].change_amount, 5)
        self.assertEqual(movements[1].change_amount, 25)

    def test_stock_adjustment_and_insufficient_stock(self):
        item = create_medicine(
            MedicineCreate(
                name="Bandage Roll",
                category="First aid",
                sku="FA-01",
                quantity=10,
                low_stock_threshold=5,
                unit_price=Decimal("3.00"),
            ),
            db=self.db,
        )

        # Dispense 4
        adjusted = adjust_medicine_stock(
            item.id,
            StockAdjustment(delta=-4, reason="Dispensed", note="Walk-in customer"),
            db=self.db,
        )
        self.assertEqual(adjusted.quantity, 6)

        # Cannot dispense more than available
        with self.assertRaises(HTTPException) as ctx:
            adjust_medicine_stock(
                item.id,
                StockAdjustment(delta=-7, reason="Dispensed"),
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 400)

        # Summary reflects correct counts
        summary = get_inventory_summary(db=self.db)
        self.assertEqual(summary.total_products, 1)
        self.assertEqual(summary.total_units, 6)
        self.assertEqual(summary.inventory_value, Decimal("18.00"))
        self.assertEqual(summary.categories[0].category, "First aid")
        self.assertEqual(summary.categories[0].product_count, 1)
        self.assertEqual(summary.suppliers[0].name, "Unassigned supplier")

    def test_filtering_sorting_and_bulk_delete(self):
        today = date.today()
        m1 = create_medicine(
            MedicineCreate(
                name="Alpha Drops",
                category="Personal care",
                sku="PC-01",
                quantity=0,
                low_stock_threshold=10,
                unit_price=Decimal("10.00"),
                expiry_date=today - timedelta(days=1),
            ),
            db=self.db,
        )
        m2 = create_medicine(
            MedicineCreate(
                name="Beta Zinc",
                category="Vitamins",
                sku="VIT-02",
                quantity=4,
                low_stock_threshold=5,
                unit_price=Decimal("20.00"),
                expiry_date=today + timedelta(days=20),
            ),
            db=self.db,
        )

        self.assertEqual(
            len(
                list_medicines(
                    search=None,
                    category=None,
                    stock_status="out",
                    sort_by="name",
                    sort_order="asc",
                    db=self.db,
                )
            ),
            1,
        )
        self.assertEqual(
            len(
                list_medicines(
                    search=None,
                    category=None,
                    stock_status="low",
                    sort_by="name",
                    sort_order="asc",
                    db=self.db,
                )
            ),
            1,
        )
        self.assertEqual(
            len(
                list_medicines(
                    search=None,
                    category=None,
                    stock_status="expired",
                    sort_by="name",
                    sort_order="asc",
                    db=self.db,
                )
            ),
            1,
        )
        self.assertEqual(
            len(
                list_medicines(
                    search=None,
                    category=None,
                    stock_status="expiring",
                    sort_by="name",
                    sort_order="asc",
                    db=self.db,
                )
            ),
            1,
        )

        desc_items = list_medicines(
            search=None,
            category=None,
            stock_status=None,
            sort_by="unit_price",
            sort_order="desc",
            db=self.db,
        )
        self.assertEqual(desc_items[0].sku, "VIT-02")

        res = bulk_delete_medicines(BulkDeleteRequest(ids=[m1.id, m2.id]), db=self.db)
        self.assertEqual(res["deleted"], 2)
        self.assertEqual(
            len(
                list_medicines(
                    search=None,
                    category=None,
                    stock_status=None,
                    sort_by="name",
                    sort_order="asc",
                    db=self.db,
                )
            ),
            0,
        )

        with self.assertRaises(HTTPException) as ctx:
            delete_medicine(m1.id, db=self.db)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_paginated_inventory_returns_filtered_page_and_total(self):
        for name, sku in (
            ("Vitamin B Complex", "VIT-B"),
            ("Vitamin C Tablets", "VIT-C"),
            ("Cough Syrup", "PC-01"),
        ):
            create_medicine(
                MedicineCreate(
                    name=name,
                    category="Vitamins" if sku.startswith("VIT") else "Personal care",
                    sku=sku,
                    quantity=10,
                    unit_price=Decimal("5.00"),
                ),
                db=self.db,
            )

        page = list_medicine_page(
            search="Vitamin",
            category="Vitamins",
            sort_by="name",
            sort_order="desc",
            limit=1,
            offset=1,
            db=self.db,
        )
        self.assertEqual(page.total, 2)
        self.assertEqual(page.limit, 1)
        self.assertEqual(page.offset, 1)
        self.assertEqual([item.name for item in page.items], ["Vitamin B Complex"])

        empty_page = list_medicine_page(
            search="Vitamin",
            category="Vitamins",
            sort_by="name",
            sort_order="desc",
            limit=1,
            offset=2,
            db=self.db,
        )
        self.assertEqual(empty_page.items, [])
        self.assertEqual(empty_page.total, 2)


if __name__ == "__main__":
    unittest.main()
