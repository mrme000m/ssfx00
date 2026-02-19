"""add context state to signals

Revision ID: 20260219_053813
Revises: c9a8b7d6e5f4
Create Date: 2026-02-19 05:38:13.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260219_053813'
down_revision = 'c9a8b7d6e5f4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add context_state_json column to signals table for persistent lifecycle state
    op.add_column('signals', sa.Column('context_state_json', sa.Text(), nullable=True))
    
    # Add index for querying signals with/without context state
    op.create_index('ix_signals_context_state', 'signals', ['context_state_json'])
    
    # Add comment explaining the column
    op.execute("""
        COMMENT ON COLUMN signals.context_state_json IS 
        'Persistent SignalContextState JSON for Vertex AI lifecycle management'
    """)


def downgrade() -> None:
    op.drop_index('ix_signals_context_state', 'signals')
    op.drop_column('signals', 'context_state_json')
