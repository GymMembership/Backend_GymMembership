from fastapi import APIRouter
from sqlalchemy import select

from .. import schemas as s
from ..core.config import settings
from ..core.deps import DB, Admin, Member, Pages, apply, get_or_404
from ..core.errors import ApiError
from ..models import Plan, Subscription, User
from ..services.subscriptions import expire_old, new_payment

router = APIRouter(prefix="/memberships", tags=["memberships"])


@router.get("/plans", response_model=list[s.PlanOut])
def plans(db: DB):
    return db.scalars(select(Plan).where(Plan.is_active).order_by(Plan.price)).all()


@router.get("/plans/all", response_model=list[s.PlanOut])
def all_plans(db: DB, _: Admin):
    return db.scalars(select(Plan).order_by(Plan.id)).all()


@router.post("/plans", response_model=s.PlanOut, status_code=201)
def create_plan(data: s.PlanIn, db: DB, _: Admin):
    plan = Plan(**data.model_dump())
    db.add(plan)
    db.commit()
    return plan


@router.put("/plans/{ident}", response_model=s.PlanOut)
def update_plan(ident: int, data: s.PlanUpdate, db: DB, _: Admin):
    plan = get_or_404(db, Plan, ident, "Plan")
    apply(plan, data)
    db.commit()
    return plan


@router.delete("/plans/{ident}", status_code=204)
def delete_plan(ident: int, db: DB, _: Admin):
    get_or_404(db, Plan, ident, "Plan").is_active = False  # history still references it
    db.commit()


@router.post("/subscribe", response_model=s.PaymentOut, status_code=201)
def subscribe(data: s.Checkout, db: DB, user: Member):
    """Subscribe or renew: returns a pending payment. Access starts once it is paid."""
    payment = new_payment(db, user.id, data.plan_id, data.payment_method)
    db.commit()
    return payment


@router.get("/my-subscription", response_model=s.MySubscription)
def my_subscription(db: DB, user: Member):
    expire_old(db)
    subs = db.scalars(select(Subscription).where(
        Subscription.user_id == user.id, Subscription.status == "active")
        .order_by(Subscription.start_date)).all()
    current = next((x for x in subs if x.start_date <= settings.today()), None)
    return {"current": current, "upcoming": [x for x in subs if x is not current]}


@router.get("/subscriptions", response_model=s.Page[s.SubscriptionOut])
def subscriptions(db: DB, pages: Pages, _: Admin, user_id: int | None = None):
    expire_old(db)
    stmt = select(Subscription).order_by(Subscription.id.desc())
    if user_id:
        stmt = stmt.where(Subscription.user_id == user_id)
    return pages.run(db, stmt)


@router.post("/subscriptions", response_model=s.SubscriptionOut, status_code=201)
def create_subscription(data: s.AdminSubscriptionCreate, db: DB, _: Admin):
    user = get_or_404(db, User, data.user_id, "Member")
    if user.role != "member" or user.status != "active":
        raise ApiError(422, "invalid_member", "Subscriptions need an active member account")
    get_or_404(db, Plan, data.plan_id, "Plan")
    subscription = Subscription(**data.model_dump())
    db.add(subscription)
    db.commit()
    db.refresh(subscription)
    return subscription


@router.put("/subscriptions/{ident}", response_model=s.SubscriptionOut)
def update_subscription(ident: int, data: s.AdminSubscriptionUpdate, db: DB, _: Admin):
    subscription = get_or_404(db, Subscription, ident, "Subscription")
    changes = data.model_dump(exclude_unset=True)
    if "plan_id" in changes:
        get_or_404(db, Plan, changes["plan_id"], "Plan")
    start_date = changes.get("start_date", subscription.start_date)
    end_date = changes.get("end_date", subscription.end_date)
    if end_date < start_date:
        raise ApiError(422, "invalid_dates", "End date must be on or after start date")
    apply(subscription, data)
    db.commit()
    db.refresh(subscription)
    return subscription


@router.post("/subscriptions/{ident}/cancel", response_model=s.SubscriptionOut)
def cancel(ident: int, db: DB, _: Admin):
    sub = get_or_404(db, Subscription, ident, "Subscription")
    sub.status = "cancelled"
    db.commit()
    return sub
