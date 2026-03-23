from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime
from sqlalchemy.sql import func
from app.database import Base

class Staff(Base):
    __tablename__ = "staff"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    team = Column(String, nullable=False)  # LEISURE, MANAGEMENT, GYM, RECEPTION, RECEPTION_MAIN, HOUSEKEEP
    weekly_hours = Column(Float, nullable=False, default=40.0)
    max_overtime = Column(Float, default=2.0)
    is_manager = Column(Boolean, default=False)
    manager_rank = Column(Integer, default=0)
    gender = Column(String, nullable=False, default="M")  # M or F
    skill_archery = Column(Boolean, default=False)
    skill_rifles = Column(Boolean, default=False)
    skill_axe = Column(Boolean, default=False)
    is_lifeguard = Column(Boolean, default=False)
    prefers_weekends_off = Column(Boolean, default=False)
    notes = Column(String, default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
