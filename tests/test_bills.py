import sys
import unittest
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.routes.bills import create_bill, list_bills, update_bill_payment_status
from app.api.routes.medicines import create_medicine, get_medicine, list_stock_movements
from app.db.base import Base
from app.models.bill import Bill, BillItem  # noqa: F401
from app.models.medicine import Medicine  # noqa: F401
from app.models.stock_movement import StockMovement  # noqa: F401
from app.schemas.bill import BillCreate, BillItemCreate, BillPaymentUpdate, BillRead
from app.schemas.medicine import MedicineCreate


class BillsApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(bind=self.engine)
        Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_create_cod_and_qr_bills_deducts_stock(self):
        med = create_medicine(
            MedicineCreate(
                name="Dolo 650",
                category="Prescription",
                sku="RX-650",
                quantity=20,
                unit_price=Decimal("32.50"),
            ),
            db=self.db,
        )

        # COD bill defaults to PENDING
        cod_bill = create_bill(
            BillCreate(
                customer_name="Aarav Sharma",
                customer_phone="9876543210",
                delivery_address="MG Road, Bengaluru",
                payment_method="COD",
                discount=Decimal("5.00"),
                items=[BillItemCreate(medicine_id=med.id, quantity=2)],
            ),
            db=self.db,
        )
        self.assertEqual(cod_bill.payment_method, "COD")
        self.assertEqual(cod_bill.payment_status, "PENDING")
        self.assertEqual(cod_bill.subtotal, Decimal("65.00"))
        self.assertEqual(cod_bill.total_amount, Decimal("60.00"))

        updated_med = get_medicine(med.id, db=self.db)
        self.assertEqual(updated_med.quantity, 18)

        # Mark COD bill as PAID
        paid_bill = update_bill_payment_status(
            cod_bill.id,
            BillPaymentUpdate(payment_status="PAID"),
            db=self.db,
        )
        self.assertEqual(paid_bill.payment_status, "PAID")

        # QR bill defaults to PAID
        qr_bill = create_bill(
            BillCreate(
                customer_name="Priya Nair",
                payment_method="QR",
                upi_reference="UPI-998877",
                items=[BillItemCreate(medicine_id=med.id, quantity=3)],
            ),
            db=self.db,
        )
        self.assertEqual(qr_bill.payment_method, "QR")
        self.assertEqual(qr_bill.payment_status, "PAID")
        self.assertEqual(qr_bill.total_amount, Decimal("97.50"))
        self.assertEqual(get_medicine(med.id, db=self.db).quantity, 15)

        self.assertEqual(len(list_bills(limit=10, db=self.db)), 2)
        self.assertEqual(len(list_stock_movements(limit=10, db=self.db)), 3)

    def test_insufficient_stock_blocks_bill(self):
        med = create_medicine(
            MedicineCreate(
                name="Cough Syrup",
                category="Personal care",
                sku="PC-90",
                quantity=2,
                unit_price=Decimal("120.00"),
            ),
            db=self.db,
        )

        with self.assertRaises(HTTPException) as ctx:
            create_bill(
                BillCreate(
                    payment_method="QR",
                    items=[BillItemCreate(medicine_id=med.id, quantity=5)],
                ),
                db=self.db,
            )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(get_medicine(med.id, db=self.db).quantity, 2)

    def test_bill_applies_item_and_overall_discount_percentages(self):
        med = create_medicine(
            MedicineCreate(
                name="Vitamin D",
                category="Vitamins",
                sku="VIT-D-100",
                quantity=10,
                unit_price=Decimal("32.50"),
            ),
            db=self.db,
        )

        bill = create_bill(
            BillCreate(
                payment_method="QR",
                discount_percentage=Decimal("10.00"),
                items=[
                    BillItemCreate(
                        medicine_id=med.id,
                        quantity=2,
                        discount_percentage=Decimal("10.00"),
                    )
                ],
            ),
            db=self.db,
        )

        self.assertEqual(bill.subtotal, Decimal("65.00"))
        self.assertEqual(bill.discount_percentage, Decimal("10.00"))
        self.assertEqual(bill.items[0].discount_percentage, Decimal("10.00"))
        self.assertEqual(bill.items[0].discount_amount, Decimal("6.50"))
        self.assertEqual(bill.items[0].line_total, Decimal("58.50"))
        self.assertEqual(bill.discount, Decimal("12.35"))
        self.assertEqual(bill.total_amount, Decimal("52.65"))
        bill_response = BillRead.model_validate(bill)
        self.assertEqual(bill_response.discount_percentage, Decimal("10.00"))
        self.assertEqual(bill_response.items[0].discount_amount, Decimal("6.50"))


if __name__ == "__main__":
    unittest.main()
