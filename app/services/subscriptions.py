import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.deps import get_or_404
from ..core.errors import ApiError, not_found
from ..models import Payment, Plan, Subscription, User


def expire_old(db: Session) -> None:
    """Lazy expiry, so no cron job is needed."""
    db.execute(update(Subscription).where(Subscription.status == "active",
                                          Subscription.end_date < settings.today())
               .values(status="expired"))
    db.commit()


def covers(db: Session, user_id: int, day: date) -> bool:
    return db.scalar(select(Subscription.id).where(
        Subscription.user_id == user_id, Subscription.status == "active",
        Subscription.start_date <= day, Subscription.end_date >= day).limit(1)) is not None


def new_payment(db: Session, user_id: int, plan_id: int, method: str) -> Payment:
    plan = db.get(Plan, plan_id)
    if not plan or not plan.is_active:
        raise not_found("Active plan")
    payment = Payment(user_id=user_id, plan_id=plan.id, amount=plan.price, currency=settings.currency,
                      payment_method=method, transaction_ref=f"TXN-{uuid.uuid4().hex}", status="pending")
    db.add(payment)
    db.flush()
    return payment


def settle(db: Session, payment_id: int, status: str) -> Payment:
    """Move a pending payment to paid/failed. Safe to call twice. The caller commits."""
    payment = get_or_404(db, Payment, payment_id, "Payment", lock=True)
    if payment.status == status:
        return payment
    if payment.status != "pending":
        raise ApiError(409, "payment_final", f"Payment is already {payment.status}")
    if status == "paid":
        activate(db, payment)
    payment.status = status
    return payment


def activate(db: Session, payment: Payment) -> None:
    # Locking the user serialises renewals, so two payments can't get the same dates
    get_or_404(db, User, payment.user_id, "Member", lock=True)
    plan = db.get(Plan, payment.plan_id)
    today = settings.today()
    latest = db.scalar(select(Subscription.end_date).where(
        Subscription.user_id == payment.user_id, Subscription.status == "active",
        Subscription.end_date >= today).order_by(Subscription.end_date.desc()).limit(1))
    start = latest + timedelta(days=1) if latest else today
    sub = Subscription(user_id=payment.user_id, plan_id=plan.id, start_date=start,
                       end_date=start + timedelta(days=plan.duration_days - 1))
    db.add(sub)
    db.flush()
    payment.subscription_id = sub.id
    payment.paid_at = datetime.now(timezone.utc)
