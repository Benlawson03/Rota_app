"""
Seed the database with initial staff data and an admin user.

Usage:
  python seed_data.py

Creates:
  - admin user (username: admin, password: admin123 — CHANGE IN PRODUCTION)
  - All known staff members with their teams, hours, skills, and genders
"""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from app.database import SessionLocal, create_tables
from app.auth import hash_password
from app.models.user import User
from app.models.staff import Staff


STAFF_DATA = [
    # ── HOUSEKEEPING ──────────────────────────────────────────────────────────
    {"name": "Arthur", "team": "HOUSEKEEP", "weekly_hours": 40, "gender": "M",
     "is_lifeguard": False, "is_manager": False},
    {"name": "Ala",    "team": "HOUSEKEEP", "weekly_hours": 40, "gender": "F",
     "is_lifeguard": False, "is_manager": False},

    # ── MANAGEMENT ────────────────────────────────────────────────────────────
    # (Add real managers here — example placeholders)
    {"name": "Manager A", "team": "MANAGEMENT", "weekly_hours": 40, "gender": "M",
     "is_lifeguard": False, "is_manager": True, "manager_rank": 2},
    {"name": "Manager B", "team": "MANAGEMENT", "weekly_hours": 40, "gender": "F",
     "is_lifeguard": False, "is_manager": True, "manager_rank": 1},

    # ── LEISURE (lifeguards) ──────────────────────────────────────────────────
    {"name": "Tom L",   "team": "LEISURE", "weekly_hours": 40, "gender": "M",
     "is_lifeguard": True, "skill_archery": True, "skill_rifles": True,
     "prefers_weekends_off": True},
    {"name": "Sam",     "team": "LEISURE", "weekly_hours": 40, "gender": "M",
     "is_lifeguard": True, "skill_archery": True, "skill_axe": True},
    {"name": "Jordan",  "team": "LEISURE", "weekly_hours": 32, "gender": "F",
     "is_lifeguard": True, "skill_archery": True},
    {"name": "Alex",    "team": "LEISURE", "weekly_hours": 32, "gender": "M",
     "is_lifeguard": True, "skill_rifles": True, "skill_axe": True},
    {"name": "Casey",   "team": "LEISURE", "weekly_hours": 24, "gender": "F",
     "is_lifeguard": True},
    {"name": "Riley",   "team": "LEISURE", "weekly_hours": 16, "gender": "M",
     "is_lifeguard": True},

    # ── GYM ───────────────────────────────────────────────────────────────────
    {"name": "Gym Inst A", "team": "GYM", "weekly_hours": 40, "gender": "M",
     "is_lifeguard": False},
    {"name": "Gym Inst B", "team": "GYM", "weekly_hours": 32, "gender": "F",
     "is_lifeguard": False},

    # ── RECEPTION ─────────────────────────────────────────────────────────────
    {"name": "Recept A", "team": "RECEPTION", "weekly_hours": 32, "gender": "F",
     "is_lifeguard": False},
    {"name": "Recept B", "team": "RECEPTION", "weekly_hours": 24, "gender": "F",
     "is_lifeguard": False},
    {"name": "Recept C", "team": "RECEPTION_MAIN", "weekly_hours": 40, "gender": "M",
     "is_lifeguard": False},
]


def seed():
    create_tables()
    db = SessionLocal()
    try:
        # Admin user
        if not db.query(User).filter(User.username == "admin").first():
            admin = User(
                username="admin",
                email="admin@spa.local",
                hashed_password=hash_password("admin123"),
                is_active=True,
                is_admin=True,
                is_manager=True,
            )
            db.add(admin)
            print("Created admin user (password: admin123 — change this!)")

        # Staff
        added = 0
        for s in STAFF_DATA:
            if not db.query(Staff).filter(Staff.name == s["name"]).first():
                staff = Staff(
                    name=s["name"],
                    team=s["team"],
                    weekly_hours=s.get("weekly_hours", 40),
                    max_overtime=s.get("max_overtime", 2.0),
                    is_manager=s.get("is_manager", False),
                    manager_rank=s.get("manager_rank", 0),
                    gender=s.get("gender", "M"),
                    skill_archery=s.get("skill_archery", False),
                    skill_rifles=s.get("skill_rifles", False),
                    skill_axe=s.get("skill_axe", False),
                    is_lifeguard=s.get("is_lifeguard", False),
                    prefers_weekends_off=s.get("prefers_weekends_off", False),
                )
                db.add(staff)
                added += 1

        db.commit()
        print(f"Seeded {added} staff members.")
        print("\nStaff in database:")
        for s in db.query(Staff).order_by(Staff.team, Staff.name).all():
            print(f"  [{s.team:16s}] {s.name} ({s.weekly_hours}h, {s.gender})"
                  f"{'  [LG]' if s.is_lifeguard else ''}"
                  f"{'  [MGR]' if s.is_manager else ''}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
