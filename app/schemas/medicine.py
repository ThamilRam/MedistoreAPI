from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MedicineBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=80)
    sku: str = Field(min_length=2, max_length=40)
    quantity: int = Field(ge=0)
    low_stock_threshold: int = Field(default=10, ge=0, le=100000)
    unit_price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    expiry_date: date | None = None
    supplier: str | None = Field(default=None, max_length=120)
    description: str | None = None

    @field_validator("supplier", "description", mode="before")
    @classmethod
    def empty_string_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class MedicineCreate(MedicineBase):
    pass


class MedicineUpdate(MedicineBase):
    pass


class MedicineRead(MedicineBase):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: int
    updated_at: datetime | None = None


class MedicinePage(BaseModel):
    items: list[MedicineRead]
    total: int
    limit: int
    offset: int


class StockAdjustment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    delta: int
    reason: str = Field(default="Adjustment", min_length=2, max_length=60)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("delta")
    @classmethod
    def delta_non_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Stock change delta cannot be zero")
        return value

    @field_validator("note", mode="before")
    @classmethod
    def empty_note_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class StockMovementRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    medicine_id: int | None
    medicine_name: str
    sku: str
    change_amount: int
    previous_quantity: int
    new_quantity: int
    reason: str
    note: str | None
    created_at: datetime


class BulkDeleteRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)


class CategoryBreakdown(BaseModel):
    category: str
    product_count: int
    total_units: int
    total_value: Decimal


class SupplierSummary(BaseModel):
    name: str
    products: int
    units: int
    value: Decimal
    alerts: int


class InventorySummary(BaseModel):
    total_products: int
    total_units: int
    inventory_value: Decimal
    low_stock_count: int
    out_of_stock_count: int
    expiring_soon_count: int
    expired_count: int
    categories: list[CategoryBreakdown]
    suppliers: list[SupplierSummary]
    alerts: list[MedicineRead]
