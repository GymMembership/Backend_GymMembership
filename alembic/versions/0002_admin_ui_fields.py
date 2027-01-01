"""Add class fields used by the admin workspace.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "classes",
        sa.Column("studio", sa.String(length=80), server_default="Main Gym", nullable=False),
    )
    op.add_column(
        "classes",
        sa.Column("description", sa.Text(), server_default="", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("classes", "description")
    op.drop_column("classes", "studio")
