from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from sqlalchemy import func, select

from ..core.config import settings
from ..core.deps import DB, Admin
from ..models import Booking, GymClass, Payment, Plan, Subscription, User
from ..services.subscriptions import expire_old

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/dashboard")
def dashboard(db: DB, _: Admin):
    expire_old(db)
    today = settings.today()
    paid = Payment.status == "paid"
    # Amounts are only summed for the configured currency
    mine = Payment.currency == settings.currency
    total = func.coalesce(func.sum(Payment.amount), 0)
    month = func.to_char(func.timezone(settings.gym_timezone, Payment.paid_at), "YYYY-MM")
    booking_month = func.to_char(
        func.timezone(settings.gym_timezone, Booking.booking_date), "YYYY-MM"
    )
    index = today.year * 12 + today.month - 1
    months = [f"{i // 12}-{i % 12 + 1:02}" for i in range(index - 5, index + 1)]
    since = datetime(int(months[0][:4]), int(months[0][5:]), 1, tzinfo=ZoneInfo(settings.gym_timezone))
    by_month = dict(db.execute(select(month, total).where(paid, mine, Payment.paid_at >= since)
                               .group_by(month)).all())
    bookings_by_month = dict(db.execute(
        select(booking_month, func.count(Booking.id))
        .where(Booking.booking_date >= since)
        .group_by(booking_month)
    ).all())

    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where))

    return {
        "currency": settings.currency,
        "total_members": count(User, User.role == "member"),
        "active_members": count(User, User.role == "member", User.status == "active"),
        "active_subscribers": db.scalar(select(func.count(func.distinct(Subscription.user_id))).where(
            Subscription.status == "active", Subscription.start_date <= today)),
        "upcoming_classes": count(GymClass, GymClass.schedule_time > datetime.now(timezone.utc)),
        "pending_payments": count(Payment, Payment.status == "pending"),
        "total_revenue": float(db.scalar(select(total).where(paid, mine))),
        "revenue_this_month": float(by_month.get(months[-1], 0)),
        "revenue_by_month": [
            {
                "month": m,
                "revenue": float(by_month.get(m, 0)),
                "bookings": int(bookings_by_month.get(m, 0)),
            }
            for m in months
        ],
        "revenue_by_plan": [{"plan": n, "revenue": float(v)} for n, v in db.execute(
            select(Plan.name, total).join(Payment, Payment.plan_id == Plan.id)
            .where(paid, mine).group_by(Plan.name).order_by(total.desc())).all()],
    }
