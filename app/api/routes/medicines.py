from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.db.session import get_db
from app.models.user import User
from app.schemas.medicine import (
    BulkDeleteRequest,
    InventorySummary,
    MedicineCreate,
    MedicinePage,
    MedicineRead,
    MedicineUpdate,
    StockAdjustment,
    StockMovementRead,
)
from app.services.medicine_service import (
    DuplicateSkuError,
    InsufficientStockError,
    MedicineService,
)

router = APIRouter(prefix="/medicines", tags=["medicines"])
service = MedicineService()


@router.get("", response_model=list[MedicineRead])
def list_medicines(
    search: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=80),
    stock_status: Literal["in", "low", "out", "expiring", "expired"] | None = Query(
        default=None
    ),
    sort_by: Literal[
        "name", "sku", "category", "quantity", "unit_price", "expiry_date", "updated_at"
    ] = Query(default="name"),
    sort_order: Literal["asc", "desc"] = Query(default="asc"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return service.list(
        db,
        search=search,
        category=category,
        stock_status=stock_status,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/page", response_model=MedicinePage)
def list_medicine_page(
    search: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=80),
    stock_status: Literal[
        "in", "low", "out", "expiring", "expired", "expiring_or_expired"
    ] | None = Query(default=None),
    sort_by: Literal[
        "name", "sku", "category", "quantity", "unit_price", "expiry_date", "updated_at"
    ] = Query(default="name"),
    sort_order: Literal["asc", "desc"] = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    items, total = service.list_page(
        db,
        limit=limit,
        offset=offset,
        search=search,
        category=category,
        stock_status=stock_status,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return MedicinePage(items=items, total=total, limit=limit, offset=offset)


@router.get("/summary", response_model=InventorySummary)
def get_inventory_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return service.get_summary(db)


@router.get("/movements", response_model=list[StockMovementRead])
def list_stock_movements(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return service.list_movements(db, limit=limit)


@router.post("/bulk-delete")
def bulk_delete_medicines(
    payload: BulkDeleteRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    deleted = service.bulk_delete(db, payload.ids)
    return {"deleted": deleted}


@router.get("/{medicine_id}", response_model=MedicineRead)
def get_medicine(
    medicine_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        return service.get(db, medicine_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{medicine_id}/movements", response_model=list[StockMovementRead])
def get_medicine_movements(
    medicine_id: int,
    limit: int = Query(default=30, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        return service.list_movements(db, medicine_id=medicine_id, limit=limit)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("", response_model=MedicineRead, status_code=status.HTTP_201_CREATED)
def create_medicine(
    data: MedicineCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist")),
):
    try:
        return service.create(db, data)
    except DuplicateSkuError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.put("/{medicine_id}", response_model=MedicineRead)
def update_medicine(
    medicine_id: int,
    data: MedicineUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist")),
):
    try:
        return service.update(db, medicine_id, data)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except DuplicateSkuError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/{medicine_id}/stock", response_model=MedicineRead)
def adjust_medicine_stock(
    medicine_id: int,
    adjustment: StockAdjustment,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist")),
):
    try:
        return service.adjust_stock(db, medicine_id, adjustment)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InsufficientStockError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/{medicine_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_medicine(
    medicine_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    try:
        service.delete(db, medicine_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
