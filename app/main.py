from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.api.routes.auth import router as auth_router
from app.api.routes.bills import router as bills_router
from app.api.routes.medicines import router as medicines_router
from app.core import config
from app.core.config import CORS_ORIGINS
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.bill import Bill, BillItem  # noqa: F401
from app.models.medicine import Medicine
from app.models.refresh_token import RefreshToken  # noqa: F401
from app.models.stock_movement import StockMovement
from app.models.user import User

allowed_origins = list(CORS_ORIGINS) if isinstance(CORS_ORIGINS, (list, tuple, set)) else [CORS_ORIGINS]

def _ensure_medicine_columns() -> None:
    """Safely add new columns to an existing medicines table without Alembic."""
    inspector = inspect(engine)
    if not inspector.has_table("medicines"):
        return
    existing_columns = {col["name"] for col in inspector.get_columns("medicines")}
    statements = []
    if "low_stock_threshold" not in existing_columns:
        statements.append(
            "ALTER TABLE medicines ADD COLUMN low_stock_threshold INTEGER NOT NULL DEFAULT 10"
        )
    if "updated_at" not in existing_columns:
        if engine.dialect.name == "postgresql":
            statements.append(
                "ALTER TABLE medicines ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()"
            )
        else:
            statements.append(
                "ALTER TABLE medicines ADD COLUMN updated_at DATETIME"
            )
    if statements:
        with engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))


def _ensure_bill_discount_columns() -> None:
    inspector = inspect(engine)
    statements = []
    if inspector.has_table("bills"):
        columns = {col["name"] for col in inspector.get_columns("bills")}
        if "discount_percentage" not in columns:
            statements.append(
                "ALTER TABLE bills ADD COLUMN discount_percentage NUMERIC(5, 2) NOT NULL DEFAULT 0.00"
            )
    if inspector.has_table("bill_items"):
        columns = {col["name"] for col in inspector.get_columns("bill_items")}
        if "discount_percentage" not in columns:
            statements.append(
                "ALTER TABLE bill_items ADD COLUMN discount_percentage NUMERIC(5, 2) NOT NULL DEFAULT 0.00"
            )
        if "discount_amount" not in columns:
            statements.append(
                "ALTER TABLE bill_items ADD COLUMN discount_amount NUMERIC(10, 2) NOT NULL DEFAULT 0.00"
            )
    if statements:
        with engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_medicine_columns()
    _ensure_bill_discount_columns()
    with SessionLocal() as db:
        if db.query(Medicine).count() == 0:
            today = date.today()
            sample_items = [
                Medicine(
                    name="Vitamin C 500mg",
                    category="Vitamins",
                    sku="VIT-2041",
                    quantity=128,
                    low_stock_threshold=15,
                    unit_price=Decimal("8.50"),
                    expiry_date=today + timedelta(days=365),
                    supplier="Wellness Labs",
                ),
                Medicine(
                    name="First Aid Bandages",
                    category="First aid",
                    sku="FA-1082",
                    quantity=14,
                    low_stock_threshold=15,
                    unit_price=Decimal("4.25"),
                    expiry_date=today + timedelta(days=540),
                    supplier="CarePlus Supply",
                ),
                Medicine(
                    name="Digital Thermometer",
                    category="Devices",
                    sku="DEV-3306",
                    quantity=6,
                    low_stock_threshold=10,
                    unit_price=Decimal("12.99"),
                    expiry_date=None,
                    supplier="MedTech",
                ),
                Medicine(
                    name="Daily Multivitamin",
                    category="Vitamins",
                    sku="VIT-2098",
                    quantity=42,
                    low_stock_threshold=10,
                    unit_price=Decimal("15.00"),
                    expiry_date=today + timedelta(days=35),
                    supplier="Wellness Labs",
                ),
                Medicine(
                    name="Reusable Hot & Cold Pack",
                    category="First aid",
                    sku="FA-1140",
                    quantity=3,
                    low_stock_threshold=10,
                    unit_price=Decimal("9.75"),
                    expiry_date=None,
                    supplier="CarePlus Supply",
                ),
                Medicine(
                    name="Saline Nasal Spray",
                    category="Personal care",
                    sku="PC-5203",
                    quantity=86,
                    low_stock_threshold=10,
                    unit_price=Decimal("6.20"),
                    expiry_date=today + timedelta(days=420),
                    supplier="Everyday Health",
                ),
            ]
            db.add_all(sample_items)
            db.flush()
            for item in sample_items:
                db.add(
                    StockMovement(
                        medicine_id=item.id,
                        medicine_name=item.name,
                        sku=item.sku,
                        change_amount=item.quantity,
                        previous_quantity=0,
                        new_quantity=item.quantity,
                        reason="Initial stock",
                        note="Seeded sample inventory",
                    )
                )
            db.commit()

        if db.query(User).count() == 0:
            db.add(
                User(
                    full_name="Jamie Davis",
                    email="admin@medistore.in",
                    password_hash=hash_password("admin123"),
                    role="admin",
                )
            )
            db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="Medistore API",
    description="Inventory management API for a medical store.",
    version="1.1.0",
    lifespan=lifespan,
)


# @app.middleware("http")
# async def add_security_headers(request: Request, call_next):
#     response = await call_next(request)
#     response.headers["X-Content-Type-Options"] = "nosniff"
#     response.headers["X-Frame-Options"] = "DENY"
#     response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
#     response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
#     response.headers["Content-Security-Policy"] = (
#         "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
#     )
#     if request.url.path.startswith("/api/auth"):
#         response.headers["Cache-Control"] = "no-store"
#         response.headers["Pragma"] = "no-cache"
#     return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["*"],
)


app.include_router(auth_router, prefix="/api")
app.include_router(medicines_router, prefix="/api")
app.include_router(bills_router, prefix="/api")


@app.get("/health")
def health_check():
    return {"status": "ok"}
