"""
Shift pattern generation.

A ShiftPattern defines a valid contiguous working block for a staff member on a given day:
  - start_slot: first slot of shift (inclusive)
  - end_slot:   last slot of shift  (exclusive)
  - break_slot: slot index of the unpaid break (None if not required)

Working slots = range(start_slot, end_slot) minus break_slot.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from app.scheduler.constants import (
    OPENING_HOURS,
    MIN_SHIFT_SLOTS,
    MAX_SHIFT_SLOTS,
    BREAK_THRESHOLD_SLOTS,
    open_slots,
    slot_to_time,
)


@dataclass(frozen=True)
class ShiftPattern:
    start_slot: int
    end_slot: int          # exclusive
    break_slot: Optional[int] = None  # slot is present but not assignable

    @property
    def total_slots(self) -> int:
        """Slots from start to end (including break)."""
        return self.end_slot - self.start_slot

    @property
    def working_slots_count(self) -> int:
        """Productive slots (excluding break)."""
        return self.total_slots - (1 if self.break_slot is not None else 0)

    @property
    def hours_worked(self) -> float:
        return self.working_slots_count * 0.5

    @property
    def working_slots(self) -> List[int]:
        """All slots where staff is available for role assignment."""
        return [
            t for t in range(self.start_slot, self.end_slot)
            if t != self.break_slot
        ]

    @property
    def all_slots(self) -> List[int]:
        """All slots where staff is physically present (including break)."""
        return list(range(self.start_slot, self.end_slot))

    def __repr__(self) -> str:
        brk = f" break@{slot_to_time(self.break_slot)}" if self.break_slot else ""
        return f"ShiftPattern({slot_to_time(self.start_slot)}–{slot_to_time(self.end_slot)}{brk}, {self.hours_worked}h)"


def _pick_break_slot(start_slot: int, end_slot: int) -> int:
    """
    Choose a break slot near the middle of the shift.
    Avoids the first 2 and last 2 slots so there is always some working time at edges.
    """
    mid = (start_slot + end_slot) // 2
    # Keep break away from edges
    earliest = start_slot + 2
    latest = end_slot - 3
    return max(earliest, min(latest, mid))


def generate_patterns_for_day(
    day: int,
    availability_windows: List[Tuple[int, int]],  # list of (avail_start, avail_end) in slots
) -> List[ShiftPattern]:
    """
    Generate all valid ShiftPattern objects for a staff member on a given day.

    Args:
        day: 0-6 (Mon-Sun)
        availability_windows: list of (start_slot_inclusive, end_slot_exclusive) the staff
            is available. Multiple windows are supported (e.g. morning + evening).
            Pass [(open, close)] to mean "fully available during opening hours".

    Returns:
        List of valid ShiftPattern objects.
    """
    if not availability_windows:
        return []

    facility_open, facility_close = OPENING_HOURS[day]

    # Clamp availability windows to facility opening hours
    clamped = []
    for avail_start, avail_end in availability_windows:
        s = max(avail_start, facility_open)
        e = min(avail_end, facility_close)
        if s < e:
            clamped.append((s, e))

    if not clamped:
        return []

    patterns: List[ShiftPattern] = []
    seen = set()

    for avail_start, avail_end in clamped:
        window_len = avail_end - avail_start
        if window_len < MIN_SHIFT_SLOTS:
            continue  # Not enough time in this window

        for start in range(avail_start, avail_end - MIN_SHIFT_SLOTS + 1):
            min_end = start + MIN_SHIFT_SLOTS
            max_end = min(start + MAX_SHIFT_SLOTS, avail_end)

            for end in range(min_end, max_end + 1):
                total = end - start
                if total < MIN_SHIFT_SLOTS or total > MAX_SHIFT_SLOTS:
                    continue

                needs_break = total > BREAK_THRESHOLD_SLOTS
                break_slot = _pick_break_slot(start, end) if needs_break else None

                key = (start, end, break_slot)
                if key not in seen:
                    seen.add(key)
                    patterns.append(ShiftPattern(start, end, break_slot))

    return patterns


def default_availability(day: int) -> List[Tuple[int, int]]:
    """Full availability during facility opening hours."""
    open_slot, close_slot = OPENING_HOURS[day]
    return [(open_slot, close_slot)]


def filter_patterns_by_min_hours(
    patterns: List[ShiftPattern], min_hours: float
) -> List[ShiftPattern]:
    """Keep only patterns that provide at least min_hours of work."""
    return [p for p in patterns if p.hours_worked >= min_hours]
