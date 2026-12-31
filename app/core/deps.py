from typing import Annotated

from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import User
from .database import get_db
from .errors import ApiError, not_found
from .security import decode_token

bearer = HTTPBearer(auto_error=False)
DB = Annotated[Session, Depends(get_db)]


def current_user(db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    if not creds:
        raise ApiError(401, "not_authenticated", "Authentication required")
    user = db.get(User, int(decode_token(creds.credentials, "access")["sub"]))
    if not user or user.status != "active":
        raise ApiError(401, "account_inactive", "Account is unavailable")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise ApiError(403, "forbidden", "Admin access required")
    return user


def require_member(user: CurrentUser) -> User:
    if user.role != "member":
        raise ApiError(403, "forbidden", "This action is for member accounts")
    return user


Admin = Annotated[User, Depends(require_admin)]
Member = Annotated[User, Depends(require_member)]


class Paging:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        self.page, self.size = page, page_size

    def run(self, db: Session, stmt) -> dict:
        total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        items = db.scalars(stmt.offset((self.page - 1) * self.size).limit(self.size)).unique().all()
        return {"items": items, "total": total, "page": self.page, "page_size": self.size}


Pages = Annotated[Paging, Depends()]


def get_or_404(db: Session, model, ident: int, what: str, lock: bool = False):
    obj = db.get(model, ident, with_for_update={"of": model} if lock else None,
                 populate_existing=lock)
    if not obj:
        raise not_found(what)
    return obj


def apply(obj, data) -> None:
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(obj, key, value)
