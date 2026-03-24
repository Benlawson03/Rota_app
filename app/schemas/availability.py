from pydantic import BaseModel
from typing import Optional
from datetime import date

class AvailabilityWindowCreate(BaseModel):
    staff_id: int
    day_of_week: int  # 0-6
    start_time: str   # "HH:MM"
    end_time: str

class AvailabilityWindowRead(BaseModel):
    id: int
    staff_id: int
    day_of_week: int
    start_time: str
    end_time: str
    is_active: bool

    model_config = {"from_attributes": True}

class RequestOffCreate(BaseModel):
    staff_id: int
    date: date
    reason: str = ""

class RequestOffRead(BaseModel):
    id: int
    staff_id: int
    date: date
    reason: str
    approved: bool

    model_config = {"from_attributes": True}
