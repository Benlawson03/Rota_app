from sqlalchemy import Column, Integer, String, Boolean, Date, Float, ForeignKey, JSON, DateTime
from sqlalchemy.sql import func
from app.database import Base

class GeneratedRota(Base):
    __tablename__ = "generated_rotas"

    id = Column(Integer, primary_key=True, index=True)
    week_start = Column(Date, nullable=False)
    generated_at = Column(DateTime(timezone=True), server_default=func.now())
    generated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    solver_status = Column(String, default="UNKNOWN")
    objective_value = Column(Float, nullable=True)
    rota_data = Column(JSON, nullable=False, default={})     # Full rota JSON
    diagnostics = Column(JSON, nullable=False, default={})   # Diagnostics JSON
    is_published = Column(Boolean, default=False)
    notes = Column(String, default="")

class ShiftAssignment(Base):
    """Individual shift assignment within a generated rota."""
    __tablename__ = "shift_assignments"

    id = Column(Integer, primary_key=True, index=True)
    rota_id = Column(Integer, ForeignKey("generated_rotas.id"), nullable=False)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    date = Column(Date, nullable=False)
    start_time = Column(String, nullable=True)   # "HH:MM" or None if OFF
    end_time = Column(String, nullable=True)
    break_time = Column(String, nullable=True)   # "HH:MM" break start
    hours_worked = Column(Float, default=0.0)
    is_off = Column(Boolean, default=False)
    slot_roles = Column(JSON, nullable=False, default={})  # {slot: role}
    manually_edited = Column(Boolean, default=False)
