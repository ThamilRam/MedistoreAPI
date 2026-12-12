from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.session import get_db
from app.models.user import User
from app.schemas.bill import BillCreate, BillPaymentUpdate, BillRead
from app.services.bill_service import BillService
from app.services.medicine_service import InsufficientStockError

router = APIRouter(prefix="/bills", tags=["bills"])
service = BillService()


@router.get("", response_model=list[BillRead])
def list_bills(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist", "cashier")),
):
    return service.list(db, limit=limit)


@router.get("/{bill_id}", response_model=BillRead)
def get_bill(
    bill_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist", "cashier")),
):
    try:
        return service.get(db, bill_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("", response_model=BillRead, status_code=status.HTTP_201_CREATED)
def create_bill(
    data: BillCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist", "cashier")),
):
    try:
        return service.create(db, data)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InsufficientStockError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.patch("/{bill_id}/status", response_model=BillRead)
def update_bill_payment_status(
    bill_id: int,
    data: BillPaymentUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "pharmacist", "cashier")),
):
    try:
        return service.update_payment(db, bill_id, data)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
