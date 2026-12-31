from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Booking, GymClass, RefreshToken, User


def revoke_sessions(db: Session, user_id: int) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id).values(revoked=True))


def deactivate(db: Session, user: User) -> None:
    """Keeps payment history; frees the member's upcoming class seats."""
    user.status = "inactive"
    revoke_sessions(db, user.id)
    # Lock classes before changing bookings (same order as booking/cancelling)
    classes = db.scalars(select(GymClass).join(Booking, Booking.class_id == GymClass.id).where(
        Booking.user_id == user.id, Booking.status == "booked",
        GymClass.schedule_time > datetime.now(timezone.utc))
        .order_by(GymClass.id).with_for_update(of=GymClass)).unique().all()
    for gym_class in classes:
        booking = db.scalar(select(Booking).where(Booking.class_id == gym_class.id,
                                                  Booking.user_id == user.id))
        if booking.status == "booked":
            booking.status = "cancelled"
            gym_class.enrolled_count -= 1
