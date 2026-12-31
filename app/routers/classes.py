from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from sqlalchemy import func, select

from .. import schemas as s
from ..core.config import settings
from ..core.deps import DB, Admin, Member, Pages, apply, get_or_404
from ..core.errors import ApiError, not_found
from ..models import Booking, GymClass, Trainer
from ..services.subscriptions import covers, expire_old

router = APIRouter(prefix="/classes", tags=["classes"])


def now() -> datetime:
    return datetime.now(timezone.utc)


def active_trainer(db, ident: int):
    trainer = db.get(Trainer, ident)
    if not trainer or not trainer.is_active:
        raise ApiError(422, "invalid_trainer", "Trainer does not exist or is inactive")


@router.get("", response_model=s.Page[s.ClassOut])
def list_classes(db: DB, pages: Pages, category: str | None = None,
                 trainer_id: int | None = None, upcoming: bool = True):
    stmt = select(GymClass).order_by(GymClass.schedule_time)
    if category:
        stmt = stmt.where(func.lower(GymClass.category) == category.lower())
    if trainer_id:
        stmt = stmt.where(GymClass.trainer_id == trainer_id)
    if upcoming:
        stmt = stmt.where(GymClass.schedule_time > now())
    return pages.run(db, stmt)


@router.get("/my-bookings", response_model=list[s.MyBookingOut])
def my_bookings(db: DB, user: Member):
    return db.scalars(select(Booking).where(Booking.user_id == user.id)
                      .order_by(Booking.booking_date.desc())).unique().all()


@router.get("/{ident}", response_model=s.ClassOut)
def get_class(ident: int, db: DB):
    return get_or_404(db, GymClass, ident, "Class")


@router.post("", response_model=s.ClassOut, status_code=201)
def create_class(data: s.ClassIn, db: DB, _: Admin):
    active_trainer(db, data.trainer_id)
    gym_class = GymClass(**data.model_dump())
    db.add(gym_class)
    db.commit()
    db.refresh(gym_class)
    return gym_class


@router.put("/{ident}", response_model=s.ClassOut)
def update_class(ident: int, data: s.ClassUpdate, db: DB, _: Admin):
    gym_class = get_or_404(db, GymClass, ident, "Class", lock=True)
    if data.trainer_id is not None and data.trainer_id != gym_class.trainer_id:
        active_trainer(db, data.trainer_id)
    if data.capacity is not None and data.capacity < gym_class.enrolled_count:
        raise ApiError(409, "capacity_too_low", "Capacity is below current enrolment")
    apply(gym_class, data)
    db.commit()
    db.refresh(gym_class)
    return gym_class


@router.delete("/{ident}", status_code=204)
def delete_class(ident: int, db: DB, _: Admin):
    db.delete(get_or_404(db, GymClass, ident, "Class", lock=True))
    db.commit()


def find_booking(db, class_id: int, user_id: int) -> Booking | None:
    return db.scalar(select(Booking).where(Booking.class_id == class_id, Booking.user_id == user_id))


@router.post("/{ident}/book", response_model=s.BookingOut, status_code=201)
def book(ident: int, db: DB, user: Member):
    expire_old(db)
    gym_class = get_or_404(db, GymClass, ident, "Class", lock=True)
    if gym_class.schedule_time <= now():
        raise ApiError(409, "class_started", "This class has already started")
    day = gym_class.schedule_time.astimezone(ZoneInfo(settings.gym_timezone)).date()
    if not covers(db, user.id, day):
        raise ApiError(403, "subscription_required", "You need a membership valid on the class date")
    booking = find_booking(db, ident, user.id)
    if booking and booking.status != "cancelled":
        raise ApiError(409, "already_booked", "You have already booked this class")
    if gym_class.enrolled_count >= gym_class.capacity:
        raise ApiError(409, "class_full", "This class is full")
    if booking:
        booking.status, booking.booking_date = "booked", now()
    else:
        booking = Booking(class_id=ident, user_id=user.id)
        db.add(booking)
    gym_class.enrolled_count += 1
    db.commit()
    db.refresh(booking)
    return booking


@router.delete("/{ident}/book", status_code=204)
def cancel_booking(ident: int, db: DB, user: Member):
    gym_class = get_or_404(db, GymClass, ident, "Class", lock=True)
    booking = find_booking(db, ident, user.id)
    if not booking or booking.status != "booked":
        raise not_found("Booking")
    if gym_class.schedule_time <= now():
        raise ApiError(409, "class_started", "Started classes can't be cancelled")
    booking.status = "cancelled"
    gym_class.enrolled_count -= 1
    db.commit()


@router.get("/{ident}/bookings", response_model=list[s.BookingOut])
def class_bookings(ident: int, db: DB, _: Admin):
    get_or_404(db, GymClass, ident, "Class")
    return db.scalars(select(Booking).where(Booking.class_id == ident).order_by(Booking.id)).unique().all()


@router.put("/{ident}/bookings/{booking_id}", response_model=s.BookingOut)
def mark_attendance(ident: int, booking_id: int, data: s.BookingUpdate, db: DB, _: Admin):
    booking = get_or_404(db, Booking, booking_id, "Booking")
    if booking.class_id != ident:
        raise not_found("Booking")
    if booking.status == "cancelled":
        raise ApiError(409, "booking_cancelled", "Booking was cancelled")
    booking.status = data.status
    db.commit()
    return booking
