"""
Scheduling constants: slot math, opening hours, activities, roles.

Slot numbering:
  slot n covers the 30-minute window starting at n*30 minutes from midnight.
  e.g.  slot 12 = 06:00–06:30
        slot 15 = 07:30–08:00
        slot 43 = 21:30–22:00
"""

from enum import Enum
from typing import Dict, List, Tuple, Optional

SLOT_DURATION_MINS = 30
SLOTS_PER_DAY = 48  # 24h * 2


def time_to_slot(h: int, m: int) -> int:
    """Convert HH:MM to slot index."""
    return (h * 60 + m) // SLOT_DURATION_MINS


def slot_to_time(slot: int) -> str:
    """Convert slot index to 'HH:MM' string."""
    total = slot * SLOT_DURATION_MINS
    h, m = divmod(total, 60)
    return f"{h:02d}:{m:02d}"


def time_str_to_slot(time_str: str) -> int:
    """Convert 'HH:MM' string to slot index."""
    h, m = map(int, time_str.split(":"))
    return time_to_slot(h, m)


# Day indices
MON, TUE, WED, THU, FRI, SAT, SUN = 0, 1, 2, 3, 4, 5, 6
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Opening hours per day: (open_slot_inclusive, close_slot_exclusive)
# close_slot_exclusive means the last active slot is close_slot_exclusive - 1
OPENING_HOURS: Dict[int, Tuple[int, int]] = {
    MON: (time_to_slot(6, 0),  time_to_slot(21, 30)),   # 12, 43
    TUE: (time_to_slot(6, 0),  time_to_slot(22, 0)),    # 12, 44
    WED: (time_to_slot(6, 0),  time_to_slot(21, 30)),   # 12, 43
    THU: (time_to_slot(6, 0),  time_to_slot(22, 0)),    # 12, 44
    FRI: (time_to_slot(6, 0),  time_to_slot(21, 30)),   # 12, 43
    SAT: (time_to_slot(7, 30), time_to_slot(22, 0)),    # 15, 44
    SUN: (time_to_slot(7, 30), time_to_slot(20, 0)),    # 15, 40
}


def open_slots(day: int) -> List[int]:
    """Return list of active slot indices for given day."""
    start, end = OPENING_HOURS[day]
    return list(range(start, end))


class Team(str, Enum):
    LEISURE = "LEISURE"
    MANAGEMENT = "MANAGEMENT"
    GYM = "GYM"
    RECEPTION = "RECEPTION"
    RECEPTION_MAIN = "RECEPTION_MAIN"
    HOUSEKEEP = "HOUSEKEEP"


class Role(str, Enum):
    POOLSIDE = "POOLSIDE"
    OFF_POOL = "OFF_POOL"      # lifeguard off-pool duty (pool tests, monitoring)
    GYM = "GYM"
    RECEPTION = "RECEPTION"
    HK_M = "HK_M"             # male housekeeping
    HK_F = "HK_F"             # female housekeeping
    MANAGER = "MANAGER"
    ACTIVITY_ARCHERY = "ACTIVITY_ARCHERY"
    ACTIVITY_RIFLES = "ACTIVITY_RIFLES"
    ACTIVITY_AXE = "ACTIVITY_AXE"
    GENERAL = "GENERAL"        # unassigned productive time


ACTIVITY_ROLES = {
    "archery": Role.ACTIVITY_ARCHERY,
    "rifles": Role.ACTIVITY_RIFLES,
    "axe": Role.ACTIVITY_AXE,
}

# Activities per day: list of (skill_key, start_slot, end_slot_exclusive)
ACTIVITIES: Dict[int, List[Tuple[str, int, int]]] = {
    TUE: [
        ("archery", time_to_slot(10, 30), time_to_slot(12, 30)),  # slots 21–24
        ("axe",     time_to_slot(13, 0),  time_to_slot(15, 0)),   # slots 26–29
        ("rifles",  time_to_slot(14, 30), time_to_slot(16, 30)),  # slots 29–32
    ],
    WED: [
        ("archery", time_to_slot(10, 30), time_to_slot(12, 30)),
        ("axe",     time_to_slot(13, 0),  time_to_slot(15, 0)),
        ("rifles",  time_to_slot(14, 30), time_to_slot(16, 30)),
    ],
    THU: [
        ("rifles",  time_to_slot(9, 30),  time_to_slot(12, 30)),  # slots 19–24
        ("axe",     time_to_slot(13, 0),  time_to_slot(15, 0)),
        ("archery", time_to_slot(14, 30), time_to_slot(16, 30)),
    ],
    SAT: [
        ("archery", time_to_slot(9, 30),  time_to_slot(12, 30)),  # slots 19–24
        ("axe",     time_to_slot(12, 0),  time_to_slot(14, 0)),   # slots 24–27
        ("rifles",  time_to_slot(13, 30), time_to_slot(16, 30)),  # slots 27–33
    ],
    SUN: [
        ("archery", time_to_slot(9, 30),  time_to_slot(12, 30)),
        ("axe",     time_to_slot(12, 0),  time_to_slot(14, 0)),
        ("rifles",  time_to_slot(13, 30), time_to_slot(16, 30)),
    ],
}

# Shift duration constraints (in slots)
MIN_SHIFT_SLOTS = 8    # 4 hours minimum
MAX_SHIFT_SLOTS = 18   # 9 hours maximum
BREAK_THRESHOLD_SLOTS = 9  # shifts > 4.5h require a 30-min unpaid break

# Penalty weights for the objective function
PENALTY_NO_POOLSIDE = 10000        # per slot: no poolside lifeguard
PENALTY_LOW_LIFEGUARDS = 8000      # per slot: fewer than 2 lifeguards present
PENALTY_NO_RECEPTION = 5000        # per slot: no reception cover
PENALTY_NO_GYM = 4000              # per slot: no gym cover
PENALTY_NO_FEMALE = 3000           # per slot: no non-housekeeper female on duty
PENALTY_NO_MANAGER = 2000          # per slot: no manager on duty
PENALTY_ACTIVITY_UNCOVERED = 6000  # per slot: activity without qualified cover
PENALTY_NO_HK_M = 500              # per slot: no male housekeeping
PENALTY_NO_HK_F = 500              # per slot: no female housekeeping
PENALTY_GYM_NON_GYM = 300          # per slot: gym covered by non-gym staff
PENALTY_GYM_MANAGER = 600          # per slot: gym covered by manager
PENALTY_UNDER_HOURS = 200          # per 0.5h under contract
PENALTY_OVERTIME = 150             # per 0.5h over contract + overtime allowance
PENALTY_WEEKEND_PREF = 400         # per day: preferred-weekend-off staff works SAT/SUN

# Dedicated housekeepers
DEDICATED_HK_NAMES = {"arthur": "M", "ala": "F"}  # lowercase name → gender
