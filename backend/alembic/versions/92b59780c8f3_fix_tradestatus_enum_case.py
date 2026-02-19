"""fix_tradestatus_enum_case

Revision ID: 92b59780c8f3
Revises: 824fb5866ef2
Create Date: 2026-02-18 18:26:32.456789

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '92b59780c8f3'
down_revision: Union[str, Sequence[str], None] = '824fb5866ef2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        # Ensure all enum values are uppercase to match Python Enum member names and majority of existing values
        # We add 'PENDING' which was missing in uppercase
        op.execute("ALTER TYPE tradestatus ADD VALUE IF NOT EXISTS 'PENDING'")
        
        # Also ensure 'OPEN', 'CLOSED', 'ERROR', 'CANCELLED' exist (they should from initial migration)
        # But we don't need to add them if they already exist.
        
        # Optional: Rename 'pending' to 'PENDING' if it exists and we want to clean up
        # However, ADD VALUE is safer.


def downgrade() -> None:
    """Downgrade schema."""
    # No-op as PostgreSQL doesn't support removing enum values easily
    pass
