from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_manager
from app.database import get_db
from app.models.availability import AvailabilityWindow, RequestOff
from app.models.user import User
from app.schemas.availability import (
    AvailabilityWindowCreate,
    AvailabilityWindowRead,
    RequestOffCreate,
    RequestOffRead,
)

router = APIRouter(prefix="/api/availability", tags=["availability"])


# ── Availability Windows ────────────────────────────────────────────────────

@router.get("/windows", response_model=List[AvailabilityWindowRead])
async def list_windows(
    staff_id: int = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(AvailabilityWindow).filter(AvailabilityWindow.is_active == True)
    if staff_id:
        q = q.filter(AvailabilityWindow.staff_id == staff_id)
    return q.all()


@router.post("/windows", response_model=AvailabilityWindowRead, status_code=201)
async def create_window(
    payload: AvailabilityWindowCreate,
    db: Session = Depends(get_db),
    _mgr: User = Depends(require_manager),
):
    window = AvailabilityWindow(**payload.model_dump())
    db.add(window)
    db.commit()
    db.refresh(window)
    return window


@router.delete("/windows/{window_id}", status_code=204)
async def delete_window(
    window_id: int,
    db: Session = Depends(get_db),
    _mgr: User = Depends(require_manager),
):
    window = db.query(AvailabilityWindow).filter(AvailabilityWindow.id == window_id).first()
    if not window:
        raise HTTPException(status_code=404, detail="Availability window not found")
    window.is_active = False
    db.commit()


# ── Requests Off ────────────────────────────────────────────────────────────

@router.get("/requests-off", response_model=List[RequestOffRead])
async def list_requests_off(
    staff_id: int = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = db.query(RequestOff)
    if staff_id:
        q = q.filter(RequestOff.staff_id == staff_id)
    return q.all()


@router.post("/requests-off", response_model=RequestOffRead, status_code=201)
async def create_request_off(
    payload: RequestOffCreate,
    db: Session = Depends(get_db),
    _mgr: User = Depends(require_manager),
):
    req = RequestOff(**payload.model_dump())
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


@router.delete("/requests-off/{request_id}", status_code=204)
async def delete_request_off(
    request_id: int,
    db: Session = Depends(get_db),
    _mgr: User = Depends(require_manager),
):
    req = db.query(RequestOff).filter(RequestOff.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    db.delete(req)
    db.commit()
