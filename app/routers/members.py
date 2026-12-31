from typing import Literal

from fastapi import APIRouter
from sqlalchemy import or_, select

from .. import schemas as s
from ..core.deps import DB, Admin, CurrentUser, Pages, get_or_404
from ..core.errors import ApiError
from ..core.security import hash_password
from ..models import User
from ..services.members import deactivate, revoke_sessions

router = APIRouter(prefix="/members", tags=["members"])
SELF_EDITABLE = {"full_name", "phone", "emergency_contact", "password"}


def own_or_admin(user: User, ident: int):
    if user.role != "admin" and user.id != ident:
        raise ApiError(403, "forbidden", "You can only access your own profile")


@router.get("", response_model=s.Page[s.UserOut])
def list_members(db: DB, _: Admin, pages: Pages, search: str | None = None,
                 status: Literal["active", "inactive"] | None = None,
                 role: Literal["admin", "member"] | None = None):
    stmt = select(User).order_by(User.id)
    if search:
        stmt = stmt.where(or_(User.full_name.icontains(search, autoescape=True),
                              User.email.icontains(search, autoescape=True)))
    if status:
        stmt = stmt.where(User.status == status)
    if role:
        stmt = stmt.where(User.role == role)
    return pages.run(db, stmt)


@router.get("/{ident}", response_model=s.UserOut)
def get_member(ident: int, db: DB, user: CurrentUser):
    own_or_admin(user, ident)
    return get_or_404(db, User, ident, "Member")


@router.post("", response_model=s.UserOut, status_code=201)
def create_member(data: s.MemberCreate, db: DB, _: Admin):
    member = User(**data.model_dump(exclude={"password"}), password_hash=hash_password(data.password))
    db.add(member)
    db.commit()
    return member


@router.put("/{ident}", response_model=s.UserOut)
def update_member(ident: int, data: s.MemberUpdate, db: DB, user: CurrentUser):
    own_or_admin(user, ident)
    changes = data.model_dump(exclude_unset=True)
    if user.role != "admin" and set(changes) - SELF_EDITABLE:
        raise ApiError(403, "forbidden", "Only an admin can change those fields")
    if user.id == ident and (changes.get("role", user.role) != user.role
                             or changes.get("status") == "inactive"):
        raise ApiError(409, "self_lockout", "You can't demote or deactivate yourself")
    member = get_or_404(db, User, ident, "Member")
    if password := changes.pop("password", None):
        member.password_hash = hash_password(password)
        revoke_sessions(db, ident)
    if changes.get("status") == "inactive":
        deactivate(db, member)
    for key, value in changes.items():
        setattr(member, key, value)
    db.commit()
    return member


@router.delete("/{ident}", status_code=204)
def delete_member(ident: int, db: DB, admin: Admin):
    if admin.id == ident:
        raise ApiError(409, "self_lockout", "You can't delete yourself")
    deactivate(db, get_or_404(db, User, ident, "Member"))
    db.commit()
