"""
CP-SAT based rota solver.

Model overview
──────────────
For each staff member s, day d:
  • Generate valid ShiftPatterns (start/end/break).
  • BoolVar works[s, d, p] = 1 if staff s works pattern p on day d.
  • At most one pattern per (staff, day).

For each (staff, day, slot):
  • present[s, d, t] = 1  iff the chosen pattern for (s,d) covers slot t as a working slot
                           (not a break).

For each (staff, day, slot, role):
  • role_var[s, d, t, r] = 1  iff staff s is assigned role r in slot t on day d.

Hard constraints
  • ≤ 1 shift/day per staff
  • Shift hours: MIN_SHIFT_SLOTS ≤ total_slots ≤ MAX_SHIFT_SLOTS
  • Break if shift > BREAK_THRESHOLD_SLOTS
  • Staff only present when available (baked into pattern generation)
  • Role only if present
  • At most 1 role per (staff, slot)
  • Managers cannot be assigned POOLSIDE
  • Activity roles only by qualified staff
  • Lifeguard alternation: no lifeguard poolside for 2+ consecutive slots

Soft constraints (penalised in objective)
  • Exactly 1 POOLSIDE lifeguard per open slot
  • ≥ 2 lifeguards present per open slot
  • ≥ 1 reception cover per open slot
  • ≥ 1 gym cover per open slot
  • ≥ 1 manager on duty per open slot
  • ≥ 1 non-housekeeper female on duty per open slot
  • Male/female housekeeping coverage
  • Activity coverage
  • Weekly hours targets
  • Weekend preferences
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ortools.sat.python import cp_model

from app.scheduler.constants import (
    ACTIVITIES,
    ACTIVITY_ROLES,
    BREAK_THRESHOLD_SLOTS,
    DAY_NAMES,
    MAX_SHIFT_SLOTS,
    MIN_SHIFT_SLOTS,
    OPENING_HOURS,
    PENALTY_ACTIVITY_UNCOVERED,
    PENALTY_GYM_MANAGER,
    PENALTY_GYM_NON_GYM,
    PENALTY_LOW_LIFEGUARDS,
    PENALTY_NO_FEMALE,
    PENALTY_NO_GYM,
    PENALTY_NO_HK_F,
    PENALTY_NO_HK_M,
    PENALTY_NO_MANAGER,
    PENALTY_NO_POOLSIDE,
    PENALTY_NO_RECEPTION,
    PENALTY_OVERTIME,
    PENALTY_UNDER_HOURS,
    PENALTY_WEEKEND_PREF,
    Role,
    SAT,
    SUN,
    Team,
    open_slots,
    slot_to_time,
)
from app.scheduler.patterns import ShiftPattern, generate_patterns_for_day

logger = logging.getLogger(__name__)


@dataclass
class StaffMember:
    """Lightweight representation of a staff member used by the solver."""
    id: int
    name: str
    team: str
    weekly_hours: float
    max_overtime: float
    is_manager: bool
    manager_rank: int
    gender: str          # "M" or "F"
    skill_archery: bool
    skill_rifles: bool
    skill_axe: bool
    is_lifeguard: bool
    prefers_weekends_off: bool
    # availability[day] = list of (start_slot, end_slot) windows; empty = unavailable
    availability: Dict[int, List[Tuple[int, int]]] = field(default_factory=dict)

    @property
    def is_housekeeper(self) -> bool:
        return self.team == Team.HOUSEKEEP

    @property
    def is_non_hk_female(self) -> bool:
        return self.gender == "F" and not self.is_housekeeper

    def skill_for(self, activity: str) -> bool:
        return {
            "archery": self.skill_archery,
            "rifles": self.skill_rifles,
            "axe": self.skill_axe,
        }.get(activity, False)

    def can_be_poolside(self) -> bool:
        return self.is_lifeguard and not self.is_manager

    def gym_priority(self) -> int:
        """Lower = more preferred for gym cover. 0 = GYM team, 1 = LEISURE, 2 = other."""
        if self.team == Team.GYM:
            return 0
        if self.team == Team.LEISURE:
            return 1
        if self.is_manager:
            return 3
        return 2


@dataclass
class SolverResult:
    status: str           # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN
    objective: Optional[float]
    # shifts[staff_id][day] = ShiftPattern or None (day off)
    shifts: Dict[int, Dict[int, Optional[ShiftPattern]]]
    # role_assignments[staff_id][day][slot] = Role string
    role_assignments: Dict[int, Dict[int, Dict[int, str]]]
    staff_hours: Dict[int, float]
    warnings: List[str]


def _make_present_var(model, works, s_idx, d, patterns, slot):
    """Return an IntVar (0/1) = 1 iff staff s works a pattern covering slot as a working slot."""
    covering = [
        works[(s_idx, d, p_idx)]
        for p_idx, pat in enumerate(patterns)
        if slot in pat.working_slots
    ]
    if not covering:
        return model.NewConstant(0)
    if len(covering) == 1:
        return covering[0]
    # Sum is 0 or 1 since patterns are mutually exclusive
    var = model.NewBoolVar(f"pres_s{s_idx}_d{d}_t{slot}")
    model.Add(sum(covering) == var)
    return var


def solve(
    staff_list: List[StaffMember],
    week_days: int = 7,
    time_limit_seconds: int = 60,
) -> SolverResult:
    """
    Build and solve the CP-SAT model for one week.

    Args:
        staff_list: list of StaffMember objects with availability filled in.
        week_days: number of days to schedule (default 7).
        time_limit_seconds: solver time limit.

    Returns:
        SolverResult with the best solution found.
    """
    model = cp_model.CpModel()
    warnings: List[str] = []

    N = len(staff_list)
    D = week_days

    # ── 1. Generate shift patterns ──────────────────────────────────────────
    # patterns[s_idx][day] = List[ShiftPattern]
    patterns: Dict[Tuple[int, int], List[ShiftPattern]] = {}
    for s_idx, staff in enumerate(staff_list):
        for d in range(D):
            avail = staff.availability.get(d, [])
            pats = generate_patterns_for_day(d, avail)
            patterns[(s_idx, d)] = pats

    # ── 2. Decision variables ────────────────────────────────────────────────
    # works[(s_idx, day, pat_idx)] = BoolVar
    works: Dict[Tuple[int, int, int], cp_model.IntVar] = {}
    for s_idx in range(N):
        for d in range(D):
            for p_idx, _ in enumerate(patterns[(s_idx, d)]):
                works[(s_idx, d, p_idx)] = model.NewBoolVar(f"w_s{s_idx}_d{d}_p{p_idx}")

    # ── 3. At most one shift per staff per day ───────────────────────────────
    for s_idx in range(N):
        for d in range(D):
            pats = patterns[(s_idx, d)]
            if pats:
                model.Add(sum(works[(s_idx, d, p_idx)] for p_idx in range(len(pats))) <= 1)

    # ── 4. Build presence cache ──────────────────────────────────────────────
    # present[(s_idx, d, t)] = IntVar (0/1)
    present: Dict[Tuple[int, int, int], Any] = {}
    for s_idx in range(N):
        for d in range(D):
            for t in open_slots(d):
                present[(s_idx, d, t)] = _make_present_var(
                    model, works, s_idx, d, patterns[(s_idx, d)], t
                )

    # ── 5. Role assignment variables ─────────────────────────────────────────
    all_roles = list(Role)
    role_idx = {r: i for i, r in enumerate(all_roles)}

    # role_var[(s_idx, d, t, r)] = BoolVar
    role_var: Dict[Tuple[int, int, int, Role], cp_model.IntVar] = {}
    for s_idx in range(N):
        for d in range(D):
            for t in open_slots(d):
                for r in all_roles:
                    role_var[(s_idx, d, t, r)] = model.NewBoolVar(
                        f"role_s{s_idx}_d{d}_t{t}_r{r.value}"
                    )

    # ── 6. Role requires presence ────────────────────────────────────────────
    for s_idx in range(N):
        for d in range(D):
            for t in open_slots(d):
                pres = present[(s_idx, d, t)]
                for r in all_roles:
                    model.Add(role_var[(s_idx, d, t, r)] <= pres)

    # ── 7. At most one role per (staff, slot) ────────────────────────────────
    for s_idx in range(N):
        for d in range(D):
            for t in open_slots(d):
                model.Add(
                    sum(role_var[(s_idx, d, t, r)] for r in all_roles) <= 1
                )

    # ── 8. Managers cannot cover POOLSIDE ────────────────────────────────────
    for s_idx, staff in enumerate(staff_list):
        if staff.is_manager:
            for d in range(D):
                for t in open_slots(d):
                    model.Add(role_var[(s_idx, d, t, Role.POOLSIDE)] == 0)

    # ── 9. POOLSIDE only by lifeguards ───────────────────────────────────────
    for s_idx, staff in enumerate(staff_list):
        if not staff.can_be_poolside():
            for d in range(D):
                for t in open_slots(d):
                    model.Add(role_var[(s_idx, d, t, Role.POOLSIDE)] == 0)

    # ── 10. Lifeguard alternation: no consecutive poolside slots ─────────────
    lifeguard_indices = [s for s, staff in enumerate(staff_list) if staff.is_lifeguard and not staff.is_manager]
    for s_idx in lifeguard_indices:
        for d in range(D):
            slots = open_slots(d)
            for i in range(len(slots) - 1):
                t, t1 = slots[i], slots[i + 1]
                if t1 == t + 1:  # consecutive slots
                    model.Add(
                        role_var[(s_idx, d, t, Role.POOLSIDE)] +
                        role_var[(s_idx, d, t1, Role.POOLSIDE)] <= 1
                    )

    # ── 11. Activity roles only by qualified staff ───────────────────────────
    for d in range(D):
        for skill, act_start, act_end in ACTIVITIES.get(d, []):
            act_role = ACTIVITY_ROLES[skill]
            for t in range(act_start, act_end):
                if t not in open_slots(d):
                    continue
                for s_idx, staff in enumerate(staff_list):
                    if not staff.skill_for(skill):
                        model.Add(role_var[(s_idx, d, t, act_role)] == 0)

    # ── 12. Reception roles ──────────────────────────────────────────────────
    reception_teams = {Team.RECEPTION, Team.RECEPTION_MAIN, Team.MANAGEMENT}
    for s_idx, staff in enumerate(staff_list):
        if Team(staff.team) not in reception_teams:
            for d in range(D):
                for t in open_slots(d):
                    model.Add(role_var[(s_idx, d, t, Role.RECEPTION)] == 0)

    # ── 13. Housekeeping role gender constraints ─────────────────────────────
    for s_idx, staff in enumerate(staff_list):
        for d in range(D):
            for t in open_slots(d):
                # HK_M only by males who are housekeeper or lifeguard (same gender fallback)
                if staff.gender != "M" or (not staff.is_housekeeper and not staff.is_lifeguard):
                    model.Add(role_var[(s_idx, d, t, Role.HK_M)] == 0)
                # HK_F only by females who are housekeeper or lifeguard
                if staff.gender != "F" or (not staff.is_housekeeper and not staff.is_lifeguard):
                    model.Add(role_var[(s_idx, d, t, Role.HK_F)] == 0)

    # ── 14. Gym role constraints ─────────────────────────────────────────────
    # GYM role: any non-housekeeper who is present can cover, but we penalise non-gym staff
    for s_idx, staff in enumerate(staff_list):
        if staff.is_housekeeper:
            for d in range(D):
                for t in open_slots(d):
                    model.Add(role_var[(s_idx, d, t, Role.GYM)] == 0)

    # ── 15. Manager role ─────────────────────────────────────────────────────
    for s_idx, staff in enumerate(staff_list):
        if not staff.is_manager:
            for d in range(D):
                for t in open_slots(d):
                    model.Add(role_var[(s_idx, d, t, Role.MANAGER)] == 0)

    # ── 16. OFF_POOL only by lifeguards ──────────────────────────────────────
    for s_idx, staff in enumerate(staff_list):
        if not staff.is_lifeguard:
            for d in range(D):
                for t in open_slots(d):
                    model.Add(role_var[(s_idx, d, t, Role.OFF_POOL)] == 0)

    # ── 17. SOFT CONSTRAINT PENALTIES ────────────────────────────────────────
    penalty_terms: List[Any] = []

    for d in range(D):
        slots = open_slots(d)
        is_weekend = d in (SAT, SUN)

        for t in slots:
            # ── a) Poolside coverage ─────────────────────────────────────────
            poolside_sum = sum(
                role_var[(s_idx, d, t, Role.POOLSIDE)]
                for s_idx in lifeguard_indices
                if (s_idx, d, t, Role.POOLSIDE) in role_var
            )
            no_poolside = model.NewBoolVar(f"no_ps_d{d}_t{t}")
            model.Add(poolside_sum >= 1).OnlyEnforceIf(no_poolside.Not())
            model.Add(poolside_sum == 0).OnlyEnforceIf(no_poolside)
            penalty_terms.append(PENALTY_NO_POOLSIDE * no_poolside)

            # ── b) Lifeguard count ───────────────────────────────────────────
            lg_present = sum(
                present[(s_idx, d, t)]
                for s_idx in lifeguard_indices
            )
            # Penalise if < 2 lifeguards present (per missing lifeguard)
            lg_shortage = model.NewIntVar(0, max(2, len(lifeguard_indices)), f"lg_short_d{d}_t{t}")
            model.Add(lg_shortage >= 2 - lg_present)
            model.Add(lg_shortage >= 0)
            penalty_terms.append(PENALTY_LOW_LIFEGUARDS * lg_shortage)

            # ── c) Reception coverage ────────────────────────────────────────
            reception_indices = [
                s_idx for s_idx, staff in enumerate(staff_list)
                if Team(staff.team) in reception_teams
            ]
            recept_sum = sum(
                role_var[(s_idx, d, t, Role.RECEPTION)]
                for s_idx in reception_indices
                if (s_idx, d, t, Role.RECEPTION) in role_var
            )
            no_reception = model.NewBoolVar(f"no_rec_d{d}_t{t}")
            model.Add(recept_sum >= 1).OnlyEnforceIf(no_reception.Not())
            model.Add(recept_sum == 0).OnlyEnforceIf(no_reception)
            penalty_terms.append(PENALTY_NO_RECEPTION * no_reception)

            # ── d) Gym coverage ──────────────────────────────────────────────
            gym_indices = [
                s_idx for s_idx, staff in enumerate(staff_list)
                if not staff.is_housekeeper
            ]
            gym_sum = sum(
                role_var[(s_idx, d, t, Role.GYM)]
                for s_idx in gym_indices
                if (s_idx, d, t, Role.GYM) in role_var
            )
            no_gym = model.NewBoolVar(f"no_gym_d{d}_t{t}")
            model.Add(gym_sum >= 1).OnlyEnforceIf(no_gym.Not())
            model.Add(gym_sum == 0).OnlyEnforceIf(no_gym)
            penalty_terms.append(PENALTY_NO_GYM * no_gym)

            # Non-gym staff covering gym penalty
            for s_idx, staff in enumerate(staff_list):
                if Team(staff.team) != Team.GYM and not staff.is_housekeeper:
                    is_manager_flag = staff.is_manager
                    pen = PENALTY_GYM_MANAGER if is_manager_flag else PENALTY_GYM_NON_GYM
                    if Team(staff.team) == Team.LEISURE and not is_manager_flag:
                        pen = PENALTY_GYM_NON_GYM // 2  # leisure is preferred fallback
                    penalty_terms.append(
                        pen * role_var[(s_idx, d, t, Role.GYM)]
                    )

            # ── e) Manager on duty ───────────────────────────────────────────
            manager_indices = [
                s_idx for s_idx, staff in enumerate(staff_list)
                if staff.is_manager
            ]
            if manager_indices:
                mgr_sum = sum(
                    role_var[(s_idx, d, t, Role.MANAGER)]
                    for s_idx in manager_indices
                    if (s_idx, d, t, Role.MANAGER) in role_var
                )
                no_manager = model.NewBoolVar(f"no_mgr_d{d}_t{t}")
                model.Add(mgr_sum >= 1).OnlyEnforceIf(no_manager.Not())
                model.Add(mgr_sum == 0).OnlyEnforceIf(no_manager)
                penalty_terms.append(PENALTY_NO_MANAGER * no_manager)

            # ── f) Female presence (non-housekeeper) ─────────────────────────
            female_indices = [
                s_idx for s_idx, staff in enumerate(staff_list)
                if staff.is_non_hk_female
            ]
            if female_indices:
                fem_present = sum(
                    present[(s_idx, d, t)]
                    for s_idx in female_indices
                )
                no_female = model.NewBoolVar(f"no_fem_d{d}_t{t}")
                model.Add(fem_present >= 1).OnlyEnforceIf(no_female.Not())
                model.Add(fem_present == 0).OnlyEnforceIf(no_female)
                penalty_terms.append(PENALTY_NO_FEMALE * no_female)

            # ── g) Male housekeeping ─────────────────────────────────────────
            hkm_capable = [
                s_idx for s_idx, staff in enumerate(staff_list)
                if staff.gender == "M" and (staff.is_housekeeper or staff.is_lifeguard)
            ]
            if hkm_capable:
                hkm_sum = sum(
                    role_var[(s_idx, d, t, Role.HK_M)]
                    for s_idx in hkm_capable
                    if (s_idx, d, t, Role.HK_M) in role_var
                )
                no_hkm = model.NewBoolVar(f"no_hkm_d{d}_t{t}")
                model.Add(hkm_sum >= 1).OnlyEnforceIf(no_hkm.Not())
                model.Add(hkm_sum == 0).OnlyEnforceIf(no_hkm)
                penalty_terms.append(PENALTY_NO_HK_M * no_hkm)

            # ── h) Female housekeeping ───────────────────────────────────────
            hkf_capable = [
                s_idx for s_idx, staff in enumerate(staff_list)
                if staff.gender == "F" and (staff.is_housekeeper or staff.is_lifeguard)
            ]
            if hkf_capable:
                hkf_sum = sum(
                    role_var[(s_idx, d, t, Role.HK_F)]
                    for s_idx in hkf_capable
                    if (s_idx, d, t, Role.HK_F) in role_var
                )
                no_hkf = model.NewBoolVar(f"no_hkf_d{d}_t{t}")
                model.Add(hkf_sum >= 1).OnlyEnforceIf(no_hkf.Not())
                model.Add(hkf_sum == 0).OnlyEnforceIf(no_hkf)
                penalty_terms.append(PENALTY_NO_HK_F * no_hkf)

        # ── i) Activity coverage ─────────────────────────────────────────────
        for skill, act_start, act_end in ACTIVITIES.get(d, []):
            act_role = ACTIVITY_ROLES[skill]
            for t in range(act_start, act_end):
                if t not in slots:
                    continue
                qualified = [
                    s_idx for s_idx, staff in enumerate(staff_list)
                    if staff.skill_for(skill)
                ]
                if qualified:
                    act_sum = sum(
                        role_var[(s_idx, d, t, act_role)]
                        for s_idx in qualified
                        if (s_idx, d, t, act_role) in role_var
                    )
                    no_act = model.NewBoolVar(f"no_act_{skill}_d{d}_t{t}")
                    model.Add(act_sum >= 1).OnlyEnforceIf(no_act.Not())
                    model.Add(act_sum == 0).OnlyEnforceIf(no_act)
                    penalty_terms.append(PENALTY_ACTIVITY_UNCOVERED * no_act)

    # ── 18. Hours tracking ────────────────────────────────────────────────────
    # Scale hours to half-hours (integer) for CP-SAT
    for s_idx, staff in enumerate(staff_list):
        contract_half_hours = int(staff.weekly_hours * 2)  # convert to 30-min units
        max_allowed_half_hours = int((staff.weekly_hours + staff.max_overtime) * 2)

        actual_half_hours = sum(
            pat.working_slots_count * works[(s_idx, d, p_idx)]
            for d in range(D)
            for p_idx, pat in enumerate(patterns[(s_idx, d)])
        )

        # Under-hours penalty
        under = model.NewIntVar(0, contract_half_hours, f"under_s{s_idx}")
        model.Add(under >= contract_half_hours - actual_half_hours)
        penalty_terms.append(PENALTY_UNDER_HOURS * under)

        # Overtime penalty (hours over contract + max_overtime)
        over = model.NewIntVar(0, max_allowed_half_hours + 20, f"over_s{s_idx}")
        model.Add(over >= actual_half_hours - max_allowed_half_hours)
        penalty_terms.append(PENALTY_OVERTIME * over)

    # ── 19. Weekend preferences ───────────────────────────────────────────────
    for s_idx, staff in enumerate(staff_list):
        if staff.prefers_weekends_off:
            for d in (SAT, SUN):
                if d < D:
                    worked_weekend = model.NewBoolVar(f"wknd_s{s_idx}_d{d}")
                    pats = patterns[(s_idx, d)]
                    if pats:
                        model.Add(
                            sum(works[(s_idx, d, p_idx)] for p_idx in range(len(pats))) >= 1
                        ).OnlyEnforceIf(worked_weekend)
                        model.Add(
                            sum(works[(s_idx, d, p_idx)] for p_idx in range(len(pats))) == 0
                        ).OnlyEnforceIf(worked_weekend.Not())
                        penalty_terms.append(PENALTY_WEEKEND_PREF * worked_weekend)

    # ── 20. Objective ──────────────────────────────────────────────────────────
    if penalty_terms:
        model.Minimize(sum(penalty_terms))

    # ── 21. Solve ──────────────────────────────────────────────────────────────
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_workers = 4
    solver.parameters.log_search_progress = False

    logger.info("Starting CP-SAT solve (time limit: %ds)...", time_limit_seconds)
    status = solver.Solve(model)

    status_str = {
        cp_model.OPTIMAL: "OPTIMAL",
        cp_model.FEASIBLE: "FEASIBLE",
        cp_model.INFEASIBLE: "INFEASIBLE",
        cp_model.MODEL_INVALID: "MODEL_INVALID",
        cp_model.UNKNOWN: "UNKNOWN",
    }.get(status, "UNKNOWN")

    logger.info("Solver status: %s  objective: %s", status_str, solver.ObjectiveValue() if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else "N/A")

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        warnings.append(f"Solver returned {status_str}. No valid schedule could be built.")
        return SolverResult(
            status=status_str,
            objective=None,
            shifts={s.id: {d: None for d in range(D)} for s in staff_list},
            role_assignments={s.id: {d: {} for d in range(D)} for s in staff_list},
            staff_hours={s.id: 0.0 for s in staff_list},
            warnings=warnings,
        )

    # ── 22. Extract solution ───────────────────────────────────────────────────
    shifts: Dict[int, Dict[int, Optional[ShiftPattern]]] = {}
    role_assignments: Dict[int, Dict[int, Dict[int, str]]] = {}
    staff_hours: Dict[int, float] = {}

    for s_idx, staff in enumerate(staff_list):
        shifts[staff.id] = {}
        role_assignments[staff.id] = {}
        total_hours = 0.0

        for d in range(D):
            chosen_pattern: Optional[ShiftPattern] = None
            for p_idx, pat in enumerate(patterns[(s_idx, d)]):
                if solver.Value(works[(s_idx, d, p_idx)]) == 1:
                    chosen_pattern = pat
                    total_hours += pat.hours_worked
                    break
            shifts[staff.id][d] = chosen_pattern

            role_assignments[staff.id][d] = {}
            if chosen_pattern:
                for t in open_slots(d):
                    for r in all_roles:
                        if (s_idx, d, t, r) in role_var:
                            if solver.Value(role_var[(s_idx, d, t, r)]) == 1:
                                role_assignments[staff.id][d][t] = r.value
                                break

        staff_hours[staff.id] = total_hours

    if solver.ObjectiveValue() > 0:
        warnings.append(
            f"Schedule is not perfect (objective={solver.ObjectiveValue():.0f}). "
            "Check diagnostics for coverage gaps."
        )

    return SolverResult(
        status=status_str,
        objective=solver.ObjectiveValue(),
        shifts=shifts,
        role_assignments=role_assignments,
        staff_hours=staff_hours,
        warnings=warnings,
    )
