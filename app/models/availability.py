from sqlalchemy import Column, Integer, String, Boolean, Date, Time, ForeignKey
from app.database import Base

class AvailabilityWindow(Base):
    """Recurring weekly availability: staff can work from start_time to end_time on day_of_week."""
    __tablename__ = "availability_windows"

    id = Column(Integer, primary_key=True, index=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    day_of_week = Column(Integer, nullable=False)  # 0=Mon ... 6=Sun
    start_time = Column(String, nullable=False)    # "HH:MM"
    end_time = Column(String, nullable=False)      # "HH:MM"
    is_active = Column(Boolean, default=True)

class RequestOff(Base):
    """Specific date request off / holiday."""
    __tablename__ = "requests_off"

    id = Column(Integer, primary_key=True, index=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    date = Column(Date, nullable=False)
    reason = Column(String, default="")
    approved = Column(Boolean, default=True)
