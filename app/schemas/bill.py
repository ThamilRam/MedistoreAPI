from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BillItemCreate(BaseModel):
    medicine_id: int
    quantity: int = Field(ge=1, le=10000)
    discount_percentage: Decimal = Field(
        default=Decimal("0.00"), ge=0, le=100, max_digits=5, decimal_places=2
    )


class BillCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    customer_name: str = Field(default="Walk-in Customer", min_length=1, max_length=120)
    customer_phone: str | None = Field(default=None, max_length=30)
    delivery_address: str | None = Field(default=None, max_length=500)
    payment_method: Literal["COD", "QR"]
    payment_status: Literal["PAID", "PENDING"] | None = None
    upi_reference: str | None = Field(default=None, max_length=80)
    discount_percentage: Decimal = Field(
        default=Decimal("0.00"), ge=0, le=100, max_digits=5, decimal_places=2
    )
    discount: Decimal | None = Field(
        default=None, ge=0, max_digits=10, decimal_places=2
    )
    notes: str | None = Field(default=None, max_length=500)
    items: list[BillItemCreate] = Field(min_length=1, max_length=100)

    @field_validator("customer_phone", "delivery_address", "upi_reference", "notes", mode="before")
    @classmethod
    def empty_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class BillPaymentUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    payment_status: Literal["PAID", "PENDING"]
    upi_reference: str | None = Field(default=None, max_length=80)


class BillItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    medicine_id: int | None
    medicine_name: str
    sku: str
    quantity: int
    unit_price: Decimal
    discount_percentage: Decimal
    discount_amount: Decimal
    line_total: Decimal


class BillRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    bill_number: str
    customer_name: str
    customer_phone: str | None
    delivery_address: str | None
    payment_method: str
    payment_status: str
    upi_reference: str | None
    subtotal: Decimal
    discount_percentage: Decimal
    discount: Decimal
    total_amount: Decimal
    notes: str | None
    created_at: datetime
    items: list[BillItemRead]
