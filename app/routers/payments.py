import hashlib
import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from pydantic import ValidationError
from sqlalchemy import select

from .. import schemas as s
from ..core.config import settings
from ..core.deps import DB, Admin, CurrentUser, Member, Pages, get_or_404
from ..core.errors import ApiError, not_found
from ..models import Payment, User
from ..services.subscriptions import new_payment, settle

router = APIRouter(prefix="/payments", tags=["payments"])


def by_ref(db, ref: str) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.transaction_ref == ref))
    if not payment:
        raise not_found("Payment")
    return payment


async def raw_body(request: Request) -> bytes:
    return await request.body()


RawBody = Annotated[bytes, Depends(raw_body)]


@router.get("", response_model=s.Page[s.PaymentOut])
def list_payments(db: DB, _: Admin, pages: Pages, status: s.PayStatus | None = None,
                  user_id: int | None = None):
    stmt = select(Payment).order_by(Payment.id.desc())
    if status:
        stmt = stmt.where(Payment.status == status)
    if user_id:
        stmt = stmt.where(Payment.user_id == user_id)
    return pages.run(db, stmt)


@router.get("/my-payments", response_model=s.Page[s.PaymentOut])
def my_payments(db: DB, user: Member, pages: Pages):
    return pages.run(db, select(Payment).where(Payment.user_id == user.id).order_by(Payment.id.desc()))


@router.get("/{ident}", response_model=s.PaymentOut)
def get_payment(ident: int, db: DB, _: Admin):
    return get_or_404(db, Payment, ident, "Payment")


@router.post("", response_model=s.PaymentOut, status_code=201)
def record_payment(data: s.PaymentCreate, db: DB, _: Admin):
    """Front-desk payment (e.g. cash)."""
    member = get_or_404(db, User, data.user_id, "Member")
    if member.role != "member" or member.status != "active":
        raise ApiError(422, "invalid_member", "Payments need an active member account")
    payment = new_payment(db, member.id, data.plan_id, data.payment_method)
    if data.status != "pending":
        payment = settle(db, payment.id, data.status)
        if data.status == "paid" and data.paid_at:
            payment.paid_at = data.paid_at
    db.commit()
    db.refresh(payment)
    return payment


@router.put("/{ident}", response_model=s.PaymentOut)
def update_payment(ident: int, data: s.PaymentUpdate, db: DB, _: Admin):
    payment = get_or_404(db, Payment, ident, "Payment", lock=True)
    if data.payment_method:
        payment.payment_method = data.payment_method
        db.flush()
    if data.status:
        payment = settle(db, ident, data.status) if data.status != payment.status else payment
    db.commit()
    return payment


@router.delete("/{ident}", status_code=204)
def delete_payment(ident: int, db: DB, _: Admin):
    payment = get_or_404(db, Payment, ident, "Payment", lock=True)
    if payment.status == "paid":
        raise ApiError(409, "payment_final", "Paid records are kept for accounting")
    db.delete(payment)
    db.commit()


@router.post("/checkout", response_model=s.PaymentOut, status_code=201)
def checkout(data: s.Checkout, db: DB, user: Member):
    payment = new_payment(db, user.id, data.plan_id, data.payment_method)
    db.commit()
    db.refresh(payment)
    return payment


@router.post("/webhook")
def webhook(raw: RawBody, db: DB, x_signature: str = Header("")):
    """Body signed with HMAC-SHA256(WEBHOOK_SECRET), hex, in the X-Signature header."""
    expected = hmac.new(settings.webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), x_signature.encode()):
        raise ApiError(401, "bad_signature", "Invalid webhook signature")
    try:
        event = s.WebhookEvent.model_validate_json(raw)
    except ValidationError:
        raise ApiError(422, "validation_error", "Invalid webhook payload")
    payment = by_ref(db, event.transaction_ref)
    if event.amount != payment.amount or event.currency != payment.currency:
        raise ApiError(409, "amount_mismatch", "Amount or currency does not match")
    settle(db, payment.id, event.status)
    db.commit()
    return {"received": True}


@router.post("/{transaction_ref}/mock-confirm", response_model=s.PaymentOut)
def mock_confirm(transaction_ref: str, data: s.MockConfirm, db: DB, user: CurrentUser):
    """Development only: stands in for the payment gateway."""
    if not settings.enable_mock_payments:
        raise not_found("Endpoint")
    payment = by_ref(db, transaction_ref)
    if user.role != "admin" and payment.user_id != user.id:
        raise not_found("Payment")
    payment = settle(db, payment.id, data.status)
    db.commit()
    db.refresh(payment)
    return payment
