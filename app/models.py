from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (JSON, CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .core.database import Base

TS = DateTime(timezone=True)


def one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"ck_{column}_{values[0]}")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", "admin", "member"), one_of("status", "active", "inactive"))
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    role: Mapped[str] = mapped_column(String(10), default="member")
    status: Mapped[str] = mapped_column(String(10), default="active")
    emergency_contact: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    jti: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(TS)
    revoked: Mapped[bool] = mapped_column(default=False)


class Plan(Base):
    __tablename__ = "membership_plans"
    __table_args__ = (CheckConstraint("duration_days > 0", name="ck_plan_duration"),
                      CheckConstraint("price >= 0", name="ck_plan_price"))
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    duration_days: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    features: Mapped[list] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(default=True)


class Subscription(Base):
    __tablename__ = "member_subscriptions"
    __table_args__ = (one_of("status", "active", "expired", "cancelled"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("membership_plans.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="active")
    plan: Mapped[Plan] = relationship(lazy="joined")


class Trainer(Base):
    __tablename__ = "trainers"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    specialty: Mapped[str] = mapped_column(String(80))
    bio: Mapped[str] = mapped_column(Text, default="")
    email: Mapped[str] = mapped_column(String(254), unique=True)
    phone: Mapped[str | None] = mapped_column(String(30))
    photo_url: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(default=True)


class GymClass(Base):
    __tablename__ = "classes"
    __table_args__ = (
        CheckConstraint("capacity > 0 AND enrolled_count >= 0 AND enrolled_count <= capacity",
                        name="ck_class_capacity"),
        CheckConstraint("duration_minutes > 0", name="ck_class_duration"))
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40), index=True)
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainers.id"), index=True)
    schedule_time: Mapped[datetime] = mapped_column(TS, index=True)
    duration_minutes: Mapped[int]
    studio: Mapped[str] = mapped_column(String(80), default="Main Gym")
    description: Mapped[str] = mapped_column(Text, default="")
    capacity: Mapped[int]
    enrolled_count: Mapped[int] = mapped_column(default=0)
    trainer: Mapped[Trainer] = relationship(lazy="joined")


class Booking(Base):
    __tablename__ = "class_bookings"
    __table_args__ = (UniqueConstraint("class_id", "user_id", name="uq_booking_class_user"),
                      one_of("status", "booked", "attended", "cancelled"))
    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    booking_date: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    status: Mapped[str] = mapped_column(String(10), default="booked")
    gym_class: Mapped[GymClass] = relationship(lazy="joined")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (one_of("status", "paid", "pending", "failed"),
                      CheckConstraint("amount >= 0", name="ck_payment_amount"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # plan_id records what is being bought: the subscription exists only once paid
    plan_id: Mapped[int] = mapped_column(ForeignKey("membership_plans.id"))
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("member_subscriptions.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3))
    payment_method: Mapped[str] = mapped_column(String(20))
    transaction_ref: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    paid_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
