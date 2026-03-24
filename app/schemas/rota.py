from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import date, datetime

class RotaGenerateRequest(BaseModel):
    week_start: date
    time_limit_seconds: int = 60
    notes: str = ""

class ShiftInfo(BaseModel):
    staff_id: int
    staff_name: str
    date: date
    is_off: bool
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    break_time: Optional[str] = None
    hours_worked: float = 0.0
    slot_roles: Dict[str, str] = {}

class DailySlotInfo(BaseModel):
    slot: int
    time: str
    poolside: Optional[str] = None
    gym: Optional[str] = None
    reception: Optional[str] = None
    hk_male: Optional[str] = None
    hk_female: Optional[str] = None
    manager: Optional[str] = None
    activities: Dict[str, str] = {}
    present_staff: List[str] = []

class RotaDiagnostics(BaseModel):
    uncovered_poolside_slots: List[Dict] = []
    low_lifeguard_slots: List[Dict] = []
    uncovered_gym_slots: List[Dict] = []
    uncovered_reception_slots: List[Dict] = []
    no_female_slots: List[Dict] = []
    housekeeping_gaps: List[Dict] = []
    activity_gaps: List[Dict] = []
    manager_gaps: List[Dict] = []
    staff_hours: Dict[str, float] = {}
    staff_contract_hours: Dict[str, float] = {}
    solver_status: str = ""
    warnings: List[str] = []

class RotaRead(BaseModel):
    id: int
    week_start: date
    generated_at: datetime
    solver_status: str
    objective_value: Optional[float]
    rota_data: Dict[str, Any]
    diagnostics: Dict[str, Any]
    is_published: bool
    notes: str

    model_config = {"from_attributes": True}
