from fastapi import APIRouter
from sqlalchemy import select

from .. import schemas as s
from ..core.deps import DB, Admin, apply, get_or_404
from ..models import Trainer

router = APIRouter(prefix="/trainers", tags=["trainers"])


@router.get("", response_model=list[s.TrainerPublic])
def list_trainers(db: DB):
    return db.scalars(select(Trainer).where(Trainer.is_active).order_by(Trainer.full_name)).all()


@router.get("/all", response_model=list[s.TrainerOut])
def all_trainers(db: DB, _: Admin):
    return db.scalars(select(Trainer).order_by(Trainer.id)).all()


@router.post("", response_model=s.TrainerOut, status_code=201)
def create_trainer(data: s.TrainerIn, db: DB, _: Admin):
    trainer = Trainer(**data.model_dump())
    db.add(trainer)
    db.commit()
    return trainer


@router.put("/{ident}", response_model=s.TrainerOut)
def update_trainer(ident: int, data: s.TrainerUpdate, db: DB, _: Admin):
    trainer = get_or_404(db, Trainer, ident, "Trainer")
    apply(trainer, data)
    db.commit()
    return trainer


@router.delete("/{ident}", status_code=204)
def delete_trainer(ident: int, db: DB, _: Admin):
    get_or_404(db, Trainer, ident, "Trainer").is_active = False
    db.commit()
