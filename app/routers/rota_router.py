"""
Rota generation and retrieval router.

POST /api/rota/generate   — run the solver and store result
GET  /api/rota/           — list generated rotas
GET  /api/rota/{id}       — get a specific rota (full data)
GET  /api/rota/{id}/diagnostics — just the diagnostics block
PATCH /api/rota/{id}/publish   — mark rota as published
"""

from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_manager
from app.database import get_db
from app.models.availability import AvailabilityWindow, RequestOff
from app.models.rota import GeneratedRota
from app.models.staff import Staff
from app.models.user import User
from app.scheduler.constants import OPENING_HOURS, Team, time_str_to_slot
from app.scheduler.diagnostics import build_diagnostics, build_rota_output
from app.scheduler.solver import StaffMember, SolverResult, solve
from app.schemas.rota import RotaGenerateRequest, RotaRead

router = APIRouter(prefix="/api/rota", tags=["rota"])


def _load_staff_members(
    db: Session,
    week_start: date,
    week_days: int = 7,
) -> List[StaffMember]:
    """Load all active staff and attach their availability for the given week."""
    staff_rows = db.query(Staff).filter(Staff.is_active == True).all()

    # Load all availability windows
    avail_windows = db.query(AvailabilityWindow).filter(
        AvailabilityWindow.is_active == True
    ).all()
    avail_by_staff: Dict[int, List[AvailabilityWindow]] = {}
    for w in avail_windows:
        avail_by_staff.setdefault(w.staff_id, []).append(w)

    # Load requests off for this week
    week_end = week_start + timedelta(days=week_days - 1)
    requests_off = db.query(RequestOff).filter(
        RequestOff.date >= week_start,
        RequestOff.date <= week_end,
        RequestOff.approved == True,
    ).all()
    off_days_by_staff: Dict[int, set] = {}
    for r in requests_off:
        off_days_by_staff.setdefault(r.staff_id, set()).add(r.date)

    members: List[StaffMember] = []
    for row in staff_rows:
        # Build availability per day-of-week
        availability: Dict[int, List[Tuple[int, int]]] = {}
        windows_for_staff = avail_by_staff.get(row.id, [])

        for d in range(week_days):
            current_date = week_start + timedelta(days=d)
            dow = d  # day of week index (0=Mon)

            # Check if this day is requested off
            if current_date in off_days_by_staff.get(row.id, set()):
                availability[d] = []
                continue

            # Get availability windows for this day of week
            day_windows = [w for w in windows_for_staff if w.day_of_week == dow]
            if day_windows:
                avail_slots = []
                for w in day_windows:
                    s = time_str_to_slot(w.start_time)
                    e = time_str_to_slot(w.end_time)
                    if s < e:
                        avail_slots.append((s, e))
                availability[d] = avail_slots
            else:
                # No availability windows defined → treat as fully available
                open_s, open_e = OPENING_HOURS[d]
                availability[d] = [(open_s, open_e)]

        members.append(StaffMember(
            id=row.id,
            name=row.name,
            team=row.team,
            weekly_hours=row.weekly_hours,
            max_overtime=row.max_overtime,
            is_manager=row.is_manager,
            manager_rank=row.manager_rank,
            gender=row.gender,
            skill_archery=row.skill_archery,
            skill_rifles=row.skill_rifles,
            skill_axe=row.skill_axe,
            is_lifeguard=row.is_lifeguard,
            prefers_weekends_off=row.prefers_weekends_off,
            availability=availability,
        ))

    return members


@router.post("/generate", response_model=RotaRead, status_code=201)
async def generate_rota(
    payload: RotaGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """
    Generate a rota for the week starting on `week_start`.
    Runs the CP-SAT solver synchronously (use time_limit_seconds to bound runtime).
    """
    week_start = payload.week_start
    # Normalise to Monday
    if week_start.weekday() != 0:
        week_start = week_start - timedelta(days=week_start.weekday())

    staff_members = _load_staff_members(db, week_start)
    if not staff_members:
        raise HTTPException(status_code=400, detail="No active staff found. Add staff first.")

    # Run solver
    result: SolverResult = solve(
        staff_list=staff_members,
        week_days=7,
        time_limit_seconds=payload.time_limit_seconds,
    )

    # Build human-readable output and diagnostics
    rota_data = build_rota_output(result, staff_members, week_start)
    diag_data = build_diagnostics(result, staff_members)

    # Store in database
    rota = GeneratedRota(
        week_start=week_start,
        generated_by=current_user.id,
        solver_status=result.status,
        objective_value=result.objective,
        rota_data=rota_data,
        diagnostics=diag_data,
        notes=payload.notes,
    )
    db.add(rota)
    db.commit()
    db.refresh(rota)
    return rota


@router.get("/", response_model=List[RotaRead])
async def list_rotas(
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    return (
        db.query(GeneratedRota)
        .order_by(GeneratedRota.week_start.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/{rota_id}", response_model=RotaRead)
async def get_rota(
    rota_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    rota = db.query(GeneratedRota).filter(GeneratedRota.id == rota_id).first()
    if not rota:
        raise HTTPException(status_code=404, detail="Rota not found")
    return rota


@router.get("/{rota_id}/diagnostics")
async def get_diagnostics(
    rota_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    rota = db.query(GeneratedRota).filter(GeneratedRota.id == rota_id).first()
    if not rota:
        raise HTTPException(status_code=404, detail="Rota not found")
    return rota.diagnostics


@router.patch("/{rota_id}/publish")
async def publish_rota(
    rota_id: int,
    db: Session = Depends(get_db),
    _mgr: User = Depends(require_manager),
):
    rota = db.query(GeneratedRota).filter(GeneratedRota.id == rota_id).first()
    if not rota:
        raise HTTPException(status_code=404, detail="Rota not found")
    rota.is_published = True
    db.commit()
    return {"message": f"Rota {rota_id} published"}


@router.get("/{rota_id}/staff-rota")
async def get_staff_rota(
    rota_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """Return just the staff rota portion (shifts per person per day)."""
    rota = db.query(GeneratedRota).filter(GeneratedRota.id == rota_id).first()
    if not rota:
        raise HTTPException(status_code=404, detail="Rota not found")
    return rota.rota_data.get("staff_rota", [])


@router.get("/{rota_id}/daily-schedule/{day_name}")
async def get_daily_schedule(
    rota_id: int,
    day_name: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """Return the slot-by-slot role schedule for a given day name (e.g. 'Monday')."""
    rota = db.query(GeneratedRota).filter(GeneratedRota.id == rota_id).first()
    if not rota:
        raise HTTPException(status_code=404, detail="Rota not found")
    daily = rota.rota_data.get("daily_schedules", {})
    if day_name not in daily:
        raise HTTPException(status_code=404, detail=f"Day '{day_name}' not found in this rota")
    return daily[day_name]
