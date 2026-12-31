"""Idempotent: safe to run on every start."""
import os
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import GymClass, Plan, Trainer, User

PLANS = [
    ("Basic", "Gym floor access", 30, "25.00", ["Gym floor", "Locker room"]),
    ("Standard", "Gym floor and group classes", 90, "65.00", ["Gym floor", "Group classes"]),
    ("Premium", "Full year, all inclusive", 365, "220.00", ["All classes", "Sauna", "PT session"]),
]
TRAINERS = [
    ("Alex Rivera", "HIIT", "alex@gym.example.com"),
    ("Sam Chen", "Strength", "sam@gym.example.com"),
    ("Maya Patel", "Mobility", "maya@gym.example.com"),
]
CLASSES = [("HIIT Blast", "HIIT", 0, 7), ("Barbell Basics", "Strength", 1, 12),
           ("Mobility Flow", "Mobility", 2, 18)]


def main():
    email = os.getenv("ADMIN_EMAIL", "admin@gym.example.com").lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    with SessionLocal() as db:
        if not db.scalar(select(User.id).where(User.role == "admin")):
            if not 12 <= len(password.encode()) <= 72:
                raise SystemExit("Set ADMIN_PASSWORD (12 to 72 characters) to create the admin")
            db.add(User(full_name="Gym Admin", email=email, role="admin",
                        password_hash=hash_password(password)))
        if not db.scalar(select(Plan.id).limit(1)):
            db.add_all(Plan(name=n, description=d, duration_days=days, price=Decimal(p), features=f)
                       for n, d, days, p, f in PLANS)
        if not db.scalar(select(Trainer.id).limit(1)):
            trainers = [Trainer(full_name=n, specialty=sp, email=e, bio=f"{sp} coach.")
                        for n, sp, e in TRAINERS]
            db.add_all(trainers)
            db.flush()
            tz = ZoneInfo(settings.gym_timezone)
            for day in range(1, 15):
                title, category, t, hour = CLASSES[day % 3]
                when = datetime.combine(settings.today() + timedelta(days=day), time(hour), tz)
                db.add(GymClass(title=title, category=category, trainer_id=trainers[t].id,
                                schedule_time=when, duration_minutes=60, capacity=20))
        db.commit()
    print("Seed complete")


if __name__ == "__main__":
    main()
