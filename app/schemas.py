from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import (AfterValidator, AwareDatetime, BaseModel, ConfigDict, EmailStr, Field,
                      HttpUrl, StringConstraints, model_validator)


def bcrypt_limit(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("Password must be at most 72 bytes")
    return value


Email = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, Field(min_length=8), AfterValidator(bcrypt_limit)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 ()\-]{6,30}$")]
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Method = Literal["cash", "card", "bank_transfer", "mobile_wallet"]
PayStatus = Literal["paid", "pending", "failed"]
T = TypeVar("T")


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Patch(In):
    """PUT bodies may be partial; an explicit null is allowed only for nullable fields."""

    @model_validator(mode="before")
    @classmethod
    def no_nulls(cls, data):
        if isinstance(data, dict):
            ok = {"phone", "emergency_contact", "photo_url"}
            bad = [k for k, v in data.items() if v is None and k not in ok]
            if bad:
                raise ValueError(f"Fields cannot be null: {', '.join(bad)}")
        return data


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(Out, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class Register(In):
    full_name: Name
    email: Email
    password: Password
    phone: Phone | None = None
    emergency_contact: str | None = Field(None, max_length=200)


class Login(In):
    email: Email
    password: str = Field(max_length=200)


class MemberCreate(Register):
    role: Literal["admin", "member"] = "member"
    status: Literal["active", "inactive"] = "active"


class MemberUpdate(Patch):
    full_name: Name | None = None
    email: Email | None = None
    password: Password | None = None
    phone: Phone | None = None
    emergency_contact: str | None = Field(None, max_length=200)
    role: Literal["admin", "member"] | None = None
    status: Literal["active", "inactive"] | None = None


class UserOut(Out):
    id: int
    full_name: str
    email: str
    phone: str | None
    role: str
    status: str
    emergency_contact: str | None
    created_at: datetime


class TokenOut(Out):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class PlanIn(In):
    name: Short
    description: str = Field("", max_length=2000)
    duration_days: int = Field(gt=0, le=3660)
    price: Money
    features: list[Short] = Field(default_factory=list, max_length=30)
    is_active: bool = True


class PlanUpdate(Patch):
    name: Short | None = None
    description: str | None = Field(None, max_length=2000)
    duration_days: int | None = Field(None, gt=0, le=3660)
    price: Money | None = None
    features: list[Short] | None = Field(None, max_length=30)
    is_active: bool | None = None


class PlanOut(Out):
    id: int
    name: str
    description: str
    duration_days: int
    price: Decimal
    features: list[str]
    is_active: bool


class SubscriptionOut(Out):
    id: int
    user_id: int
    plan_id: int
    start_date: date
    end_date: date
    status: str
    plan: PlanOut


class AdminSubscriptionCreate(In):
    user_id: int
    plan_id: int
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")
        return self


class AdminSubscriptionUpdate(Patch):
    plan_id: int | None = None
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def end_after_start(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date")
        return self


class MySubscription(Out):
    current: SubscriptionOut | None
    upcoming: list[SubscriptionOut]


class TrainerIn(In):
    full_name: Name
    specialty: Short
    bio: str = Field("", max_length=2000)
    email: Email
    phone: Phone | None = None
    photo_url: Annotated[HttpUrl, AfterValidator(str)] | None = None
    is_active: bool = True


class TrainerUpdate(Patch):
    full_name: Name | None = None
    specialty: Short | None = None
    bio: str | None = Field(None, max_length=2000)
    email: Email | None = None
    phone: Phone | None = None
    photo_url: Annotated[HttpUrl, AfterValidator(str)] | None = None
    is_active: bool | None = None


class TrainerPublic(Out):
    id: int
    full_name: str
    specialty: str
    bio: str
    photo_url: str | None
    is_active: bool


class TrainerOut(TrainerPublic):
    email: str
    phone: str | None


class ClassIn(In):
    title: Name
    category: Short
    trainer_id: int
    schedule_time: AwareDatetime
    duration_minutes: int = Field(gt=0, le=480)
    studio: Short = "Main Gym"
    description: str = Field("", max_length=2000)
    capacity: int = Field(gt=0, le=1000)


class ClassUpdate(Patch):
    title: Name | None = None
    category: Short | None = None
    trainer_id: int | None = None
    schedule_time: AwareDatetime | None = None
    duration_minutes: int | None = Field(None, gt=0, le=480)
    studio: Short | None = None
    description: str | None = Field(None, max_length=2000)
    capacity: int | None = Field(None, gt=0, le=1000)


class ClassOut(Out):
    id: int
    title: str
    category: str
    trainer_id: int
    trainer: TrainerPublic
    schedule_time: datetime
    duration_minutes: int
    studio: str
    description: str
    capacity: int
    enrolled_count: int


class BookingOut(Out):
    id: int
    class_id: int
    user_id: int
    booking_date: datetime
    status: str


class MyBookingOut(BookingOut):
    gym_class: ClassOut


class BookingUpdate(In):
    status: Literal["booked", "attended"]


class Checkout(In):
    plan_id: int
    payment_method: Method = "card"


class PaymentCreate(Checkout):
    user_id: int
    status: PayStatus = "paid"
    paid_at: AwareDatetime | None = None


class PaymentUpdate(Patch):
    payment_method: Method | None = None
    status: PayStatus | None = None


class WebhookEvent(In):
    transaction_ref: str
    status: Literal["paid", "failed"]
    amount: Money
    currency: str


class MockConfirm(In):
    status: Literal["paid", "failed"] = "paid"


class PaymentOut(Out):
    id: int
    user_id: int
    plan_id: int
    subscription_id: int | None
    amount: Decimal
    currency: str
    payment_method: str
    transaction_ref: str
    status: str
    paid_at: datetime | None
    created_at: datetime
