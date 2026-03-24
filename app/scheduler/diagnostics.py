"""
Diagnostics: analyse a SolverResult to produce human-readable coverage reports.
"""

from typing import Any, Dict, List, Optional
from app.scheduler.constants import (
    ACTIVITIES,
    ACTIVITY_ROLES,
    DAY_NAMES,
    OPENING_HOURS,
    Role,
    Team,
    open_slots,
    slot_to_time,
)
from app.scheduler.patterns import ShiftPattern
from app.scheduler.solver import SolverResult, StaffMember


def build_diagnostics(
    result: SolverResult,
    staff_list: List[StaffMember],
    week_days: int = 7,
) -> Dict[str, Any]:
    """
    Produce a diagnostics dictionary from a solved rota.

    Returns a dict suitable for JSON storage with keys:
      - uncovered_poolside_slots
      - low_lifeguard_slots
      - uncovered_gym_slots
      - uncovered_reception_slots
      - no_female_slots
      - housekeeping_gaps
      - activity_gaps
      - manager_gaps
      - staff_hours_summary
      - warnings
    """
    staff_by_id = {s.id: s for s in staff_list}
    lifeguard_ids = [s.id for s in staff_list if s.is_lifeguard and not s.is_manager]
    non_hk_female_ids = [s.id for s in staff_list if s.is_non_hk_female]
    manager_ids = [s.id for s in staff_list if s.is_manager]
    reception_ids = [
        s.id for s in staff_list
        if Team(s.team) in {Team.RECEPTION, Team.RECEPTION_MAIN, Team.MANAGEMENT}
    ]
    gym_ids = [s.id for s in staff_list if Team(s.team) == Team.GYM]

    uncovered_poolside: List[Dict] = []
    low_lifeguard: List[Dict] = []
    uncovered_gym: List[Dict] = []
    uncovered_reception: List[Dict] = []
    no_female: List[Dict] = []
    housekeeping_gaps: List[Dict] = []
    activity_gaps: List[Dict] = []
    manager_gaps: List[Dict] = []
    warnings = list(result.warnings)

    for d in range(week_days):
        day_name = DAY_NAMES[d]
        slots = open_slots(d)

        for t in slots:
            time_str = slot_to_time(t)

            # Who is present in this slot?
            present_ids = [
                sid for sid, day_roles in result.role_assignments.items()
                if t in day_roles.get(d, {}) or _is_present_in_slot(result, sid, d, t)
            ]

            # Who has a role assigned?
            roles_in_slot = {
                sid: result.role_assignments.get(sid, {}).get(d, {}).get(t)
                for sid in result.role_assignments
            }
            roles_in_slot = {k: v for k, v in roles_in_slot.items() if v}

            poolside_staff = [
                staff_by_id[sid].name for sid, role in roles_in_slot.items()
                if role == Role.POOLSIDE.value and sid in staff_by_id
            ]
            lg_present = [
                staff_by_id[sid].name for sid in lifeguard_ids
                if _is_present_in_slot(result, sid, d, t)
            ]
            gym_staff = [
                staff_by_id[sid].name for sid, role in roles_in_slot.items()
                if role == Role.GYM.value and sid in staff_by_id
            ]
            reception_staff = [
                staff_by_id[sid].name for sid, role in roles_in_slot.items()
                if role == Role.RECEPTION.value and sid in staff_by_id
            ]
            female_present = [
                staff_by_id[sid].name for sid in non_hk_female_ids
                if _is_present_in_slot(result, sid, d, t)
            ]
            manager_present = [
                staff_by_id[sid].name for sid, role in roles_in_slot.items()
                if role == Role.MANAGER.value and sid in staff_by_id
            ]

            slot_info = {"day": day_name, "slot": t, "time": time_str}

            if not poolside_staff:
                uncovered_poolside.append({**slot_info, "lifeguards_present": lg_present})

            if len(lg_present) < 2:
                low_lifeguard.append({**slot_info, "count": len(lg_present)})

            if not gym_staff:
                uncovered_gym.append(slot_info)

            if not reception_staff:
                uncovered_reception.append(slot_info)

            if not female_present:
                no_female.append(slot_info)

            if not manager_present:
                manager_gaps.append(slot_info)

            # Housekeeping
            hkm_staff = [
                staff_by_id[sid].name for sid, role in roles_in_slot.items()
                if role == Role.HK_M.value and sid in staff_by_id
            ]
            hkf_staff = [
                staff_by_id[sid].name for sid, role in roles_in_slot.items()
                if role == Role.HK_F.value and sid in staff_by_id
            ]
            if not hkm_staff or not hkf_staff:
                housekeeping_gaps.append({
                    **slot_info,
                    "male_covered": bool(hkm_staff),
                    "female_covered": bool(hkf_staff),
                })

        # Activity coverage
        for skill, act_start, act_end in ACTIVITIES.get(d, []):
            act_role = ACTIVITY_ROLES[skill]
            for t in range(act_start, act_end):
                if t not in slots:
                    continue
                covered = any(
                    result.role_assignments.get(sid, {}).get(d, {}).get(t) == act_role.value
                    for sid in result.role_assignments
                )
                if not covered:
                    activity_gaps.append({
                        "day": day_name,
                        "slot": t,
                        "time": slot_to_time(t),
                        "activity": skill,
                    })

    # Hours summary
    hours_summary: Dict[str, Any] = {}
    under_hours_warnings = []
    for staff in staff_list:
        actual = result.staff_hours.get(staff.id, 0.0)
        contract = staff.weekly_hours
        diff = actual - contract
        hours_summary[staff.name] = {
            "actual_hours": actual,
            "contract_hours": contract,
            "difference": round(diff, 1),
            "status": "OK" if abs(diff) <= staff.max_overtime else ("UNDER" if diff < 0 else "OVER"),
        }
        if diff < -0.5:
            under_hours_warnings.append(
                f"{staff.name}: scheduled {actual}h vs contract {contract}h ({diff:+.1f}h)"
            )

    if under_hours_warnings:
        warnings.append("Under-hours: " + "; ".join(under_hours_warnings))

    return {
        "solver_status": result.status,
        "objective_value": result.objective,
        "uncovered_poolside_slots": uncovered_poolside,
        "low_lifeguard_slots": low_lifeguard,
        "uncovered_gym_slots": uncovered_gym,
        "uncovered_reception_slots": uncovered_reception,
        "no_female_slots": no_female,
        "housekeeping_gaps": housekeeping_gaps,
        "activity_gaps": activity_gaps,
        "manager_gaps": manager_gaps,
        "staff_hours_summary": hours_summary,
        "warnings": warnings,
        "summary": {
            "poolside_gap_slots": len(uncovered_poolside),
            "low_lifeguard_slots": len(low_lifeguard),
            "gym_gap_slots": len(uncovered_gym),
            "reception_gap_slots": len(uncovered_reception),
            "no_female_slots": len(no_female),
            "hk_gap_slots": len(housekeeping_gaps),
            "activity_gap_slots": len(activity_gaps),
            "manager_gap_slots": len(manager_gaps),
        },
    }


def build_rota_output(
    result: SolverResult,
    staff_list: List[StaffMember],
    week_start_date: Any,  # datetime.date
    week_days: int = 7,
) -> Dict[str, Any]:
    """
    Build a human-readable rota output from the solver result.

    Returns:
      {
        "week_start": "YYYY-MM-DD",
        "staff_rota": [
          {
            "staff_id": int,
            "staff_name": str,
            "team": str,
            "days": [
              { "date": "YYYY-MM-DD", "day_name": str, "start": "HH:MM" or null,
                "end": "HH:MM" or null, "break": "HH:MM" or null,
                "hours": float, "off": bool }
            ]
          }
        ],
        "daily_schedules": {
          "Monday": {
            "slots": [
              {
                "slot": int, "time": "HH:MM",
                "poolside": name or null, "off_pool": name or null,
                "gym": name or null, "reception": name or null,
                "hk_male": name or null, "hk_female": name or null,
                "manager": name or null,
                "activities": { "archery": name, ... },
                "all_present": [names]
              }
            ]
          }
        }
      }
    """
    from datetime import timedelta

    staff_by_id = {s.id: s for s in staff_list}

    # Staff rota (weekly summary per person)
    staff_rota = []
    for staff in staff_list:
        days_info = []
        for d in range(week_days):
            date = week_start_date + timedelta(days=d)
            pattern: Optional[ShiftPattern] = result.shifts.get(staff.id, {}).get(d)
            if pattern:
                days_info.append({
                    "date": str(date),
                    "day_name": DAY_NAMES[d],
                    "start": slot_to_time(pattern.start_slot),
                    "end": slot_to_time(pattern.end_slot),
                    "break": slot_to_time(pattern.break_slot) if pattern.break_slot else None,
                    "hours": pattern.hours_worked,
                    "off": False,
                })
            else:
                days_info.append({
                    "date": str(date),
                    "day_name": DAY_NAMES[d],
                    "start": None,
                    "end": None,
                    "break": None,
                    "hours": 0.0,
                    "off": True,
                })

        staff_rota.append({
            "staff_id": staff.id,
            "staff_name": staff.name,
            "team": staff.team,
            "weekly_hours_scheduled": result.staff_hours.get(staff.id, 0.0),
            "weekly_hours_contract": staff.weekly_hours,
            "days": days_info,
        })

    # Daily slot-by-slot schedule
    daily_schedules = {}
    for d in range(week_days):
        date = week_start_date + timedelta(days=d)
        day_name = DAY_NAMES[d]
        slots = []

        for t in open_slots(d):
            slot_info: Dict[str, Any] = {
                "slot": t,
                "time": slot_to_time(t),
                "poolside": None,
                "off_pool": None,
                "gym": None,
                "reception": None,
                "hk_male": None,
                "hk_female": None,
                "manager": None,
                "activities": {},
                "all_present": [],
            }

            for staff in staff_list:
                pattern = result.shifts.get(staff.id, {}).get(d)
                if pattern and t in pattern.working_slots:
                    slot_info["all_present"].append(staff.name)
                    role_str = result.role_assignments.get(staff.id, {}).get(d, {}).get(t)
                    if role_str:
                        if role_str == Role.POOLSIDE.value:
                            slot_info["poolside"] = staff.name
                        elif role_str == Role.OFF_POOL.value:
                            slot_info["off_pool"] = staff.name
                        elif role_str == Role.GYM.value:
                            slot_info["gym"] = staff.name
                        elif role_str == Role.RECEPTION.value:
                            slot_info["reception"] = staff.name
                        elif role_str == Role.HK_M.value:
                            slot_info["hk_male"] = staff.name
                        elif role_str == Role.HK_F.value:
                            slot_info["hk_female"] = staff.name
                        elif role_str == Role.MANAGER.value:
                            slot_info["manager"] = staff.name
                        elif role_str in (
                            Role.ACTIVITY_ARCHERY.value,
                            Role.ACTIVITY_RIFLES.value,
                            Role.ACTIVITY_AXE.value,
                        ):
                            act_name = role_str.replace("ACTIVITY_", "").lower()
                            slot_info["activities"][act_name] = staff.name

            slots.append(slot_info)

        daily_schedules[day_name] = {
            "date": str(date),
            "open": slot_to_time(OPENING_HOURS[d][0]),
            "close": slot_to_time(OPENING_HOURS[d][1]),
            "slots": slots,
        }

    return {
        "week_start": str(week_start_date),
        "staff_rota": staff_rota,
        "daily_schedules": daily_schedules,
    }


def _is_present_in_slot(result: SolverResult, staff_id: int, day: int, slot: int) -> bool:
    """Check if a staff member is present (working) in a given slot."""
    pattern = result.shifts.get(staff_id, {}).get(day)
    if pattern is None:
        return False
    return slot in pattern.working_slots
