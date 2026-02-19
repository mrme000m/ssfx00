"""add lifecycle phase to signals

Revision ID: c9a8b7d6e5f4
Revises: 22ea0e612df0
Create Date: 2026-02-19 05:10:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c9a8b7d6e5f4'
down_revision = '22ea0e612df0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add lifecycle_phase column to signals table
    op.add_column('signals', sa.Column('lifecycle_phase', sa.String(16), nullable=True))
    
    # Add index for querying by phase
    op.create_index('ix_signals_lifecycle_phase', 'signals', ['lifecycle_phase'])
    
    # Backfill existing signals: ENTRY intent → ENTRY phase
    op.execute("""
        UPDATE signals 
        SET lifecycle_phase = 'ENTRY' 
        WHERE message_intent = 'ENTRY' AND lifecycle_phase IS NULL
    """)
    
    # UPDATE/MODIFY → MODIFIED phase
    op.execute("""
        UPDATE signals 
        SET lifecycle_phase = 'MODIFIED' 
        WHERE message_intent IN ('UPDATE', 'MODIFY') AND lifecycle_phase IS NULL
    """)
    
    # CLOSE → CLOSED phase
    op.execute("""
        UPDATE signals 
        SET lifecycle_phase = 'CLOSED' 
        WHERE message_intent = 'CLOSE' AND lifecycle_phase IS NULL
    """)


def downgrade() -> None:
    op.drop_index('ix_signals_lifecycle_phase', 'signals')
    op.drop_column('signals', 'lifecycle_phase')
