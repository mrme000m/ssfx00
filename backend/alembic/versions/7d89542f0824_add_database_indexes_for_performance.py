"""add_database_indexes_for_performance

Revision ID: 7d89542f0824
Revises: 92b59780c8f3
Create Date: 2026-02-19 02:06:52.992207

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7d89542f0824'
down_revision: Union[str, Sequence[str], None] = '92b59780c8f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema - add performance indexes."""
    # Signals table indexes
    op.create_index('idx_signals_status', 'signals', ['status'])
    op.create_index('idx_signals_channel_id', 'signals', ['channel_id'])
    op.create_index('idx_signals_received_at', 'signals', ['received_at'])
    
    # Trades table indexes
    op.create_index('idx_trades_status', 'trades', ['status'])
    op.create_index('idx_trades_account_id', 'trades', ['account_id'])
    op.create_index('idx_trades_signal_id', 'trades', ['signal_id'])
    op.create_index('idx_trades_account_status', 'trades', ['account_id', 'status'])
    op.create_index('idx_trades_open_time', 'trades', ['open_time'])
    
    # Channels table indexes
    op.create_index('idx_channels_is_enabled', 'channels', ['is_enabled'])
    op.create_index('idx_channels_tg_channel_id', 'channels', ['tg_channel_id'])
    
    # Accounts table indexes
    op.create_index('idx_accounts_is_active', 'accounts', ['is_active'])
    op.create_index('idx_accounts_type', 'accounts', ['type'])
    
    # RoutingRules table indexes
    op.create_index('idx_routing_rules_channel_id', 'routing_rules', ['channel_id'])
    op.create_index('idx_routing_rules_account_id', 'routing_rules', ['account_id'])
    op.create_index('idx_routing_rules_is_enabled', 'routing_rules', ['is_enabled'])


def downgrade() -> None:
    """Downgrade schema - remove performance indexes."""
    # RoutingRules
    op.drop_index('idx_routing_rules_is_enabled', table_name='routing_rules')
    op.drop_index('idx_routing_rules_account_id', table_name='routing_rules')
    op.drop_index('idx_routing_rules_channel_id', table_name='routing_rules')
    
    # Accounts
    op.drop_index('idx_accounts_type', table_name='accounts')
    op.drop_index('idx_accounts_is_active', table_name='accounts')
    
    # Channels
    op.drop_index('idx_channels_tg_channel_id', table_name='channels')
    op.drop_index('idx_channels_is_enabled', table_name='channels')
    
    # Trades
    op.drop_index('idx_trades_open_time', table_name='trades')
    op.drop_index('idx_trades_account_status', table_name='trades')
    op.drop_index('idx_trades_signal_id', table_name='trades')
    op.drop_index('idx_trades_account_id', table_name='trades')
    op.drop_index('idx_trades_status', table_name='trades')
    
    # Signals
    op.drop_index('idx_signals_received_at', table_name='signals')
    op.drop_index('idx_signals_channel_id', table_name='signals')
    op.drop_index('idx_signals_status', table_name='signals')
