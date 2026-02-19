"""add_activity_log_table

Revision ID: f024ae09029d
Revises: 7d89542f0824
Create Date: 2026-02-19 02:08:21.514153

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f024ae09029d'
down_revision: Union[str, Sequence[str], None] = '7d89542f0824'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create activity_logs table for audit trail."""
    op.create_table(
        'activity_logs',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
        sa.Column('source', sa.String(50), nullable=False),
        sa.Column('event_type', sa.String(100), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('NOW()')),
        sa.Column('status', sa.String(50), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=True),
        sa.Column('signal_id', sa.Integer(), nullable=True),
        sa.Column('trade_id', sa.Integer(), nullable=True),
        sa.Column('symbol', sa.String(50), nullable=True),
        sa.Column('direction', sa.String(10), nullable=True),
        sa.Column('extra_data', sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['signal_id'], ['signals.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['trade_id'], ['trades.id'], ondelete='SET NULL'),
    )
    
    op.create_index('idx_activity_logs_timestamp', 'activity_logs', ['timestamp'])
    op.create_index('idx_activity_logs_source', 'activity_logs', ['source'])
    op.create_index('idx_activity_logs_status', 'activity_logs', ['status'])
    op.create_index('idx_activity_logs_account_id', 'activity_logs', ['account_id'])


def downgrade() -> None:
    """Drop activity_logs table."""
    op.drop_index('idx_activity_logs_account_id', table_name='activity_logs')
    op.drop_index('idx_activity_logs_status', table_name='activity_logs')
    op.drop_index('idx_activity_logs_source', table_name='activity_logs')
    op.drop_index('idx_activity_logs_timestamp', table_name='activity_logs')
    op.drop_table('activity_logs')
