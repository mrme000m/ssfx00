"""add_pending_trade_status

Revision ID: 824fb5866ef2
Revises: 41977bd156e1
Create Date: 2026-02-18 17:03:34.836859

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '824fb5866ef2'
down_revision: Union[str, Sequence[str], None] = '41977bd156e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Adds 'pending' value to the trades.status enum.

    Notes:
    - PostgreSQL requires ALTER TYPE.
    - SQLite stores enums as strings; no action needed.
    """
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        # Add enum value if it doesn't exist
        op.execute("ALTER TYPE tradestatus ADD VALUE IF NOT EXISTS 'pending'")


def downgrade() -> None:
    """Downgrade schema.

    PostgreSQL cannot easily remove enum values; we leave it as-is.
    """
    # No-op
    return
