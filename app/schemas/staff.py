from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class StaffCreate(BaseModel):
    name: str
    team: str
    weekly_hours: float = 40.0
    max_overtime: float = 2.0
    is_manager: bool = False
    manager_rank: int = 0
    gender: str = "M"
    skill_archery: bool = False
    skill_rifles: bool = False
    skill_axe: bool = False
    is_lifeguard: bool = False
    prefers_weekends_off: bool = False
    notes: str = ""

class StaffRead(BaseModel):
    id: int
    name: str
    team: str
    weekly_hours: float
    max_overtime: float
    is_manager: bool
    manager_rank: int
    gender: str
    skill_archery: bool
    skill_rifles: bool
    skill_axe: bool
    is_lifeguard: bool
    prefers_weekends_off: bool
    notes: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}

class StaffUpdate(BaseModel):
    name: Optional[str] = None
    team: Optional[str] = None
    weekly_hours: Optional[float] = None
    max_overtime: Optional[float] = None
    is_manager: Optional[bool] = None
    manager_rank: Optional[int] = None
    gender: Optional[str] = None
    skill_archery: Optional[bool] = None
    skill_rifles: Optional[bool] = None
    skill_axe: Optional[bool] = None
    is_lifeguard: Optional[bool] = None
    prefers_weekends_off: Optional[bool] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None
