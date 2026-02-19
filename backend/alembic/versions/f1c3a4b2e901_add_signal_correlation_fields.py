"""Add signal correlation fields

Revision ID: f1c3a4b2e901
Revises: 2f725335b851
Create Date: 2026-02-18 13:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1c3a4b2e901'
down_revision: Union[str, Sequence[str], None] = '2f725335b851'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('signals', sa.Column('telegram_message_id', sa.Integer(), nullable=True))
    op.add_column('signals', sa.Column('telegram_reply_to_message_id', sa.Integer(), nullable=True))
    op.add_column('signals', sa.Column('is_edit', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('signals', sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('signals', sa.Column('message_intent', sa.String(length=16), nullable=False, server_default='ENTRY'))
    op.add_column('signals', sa.Column('update_type', sa.String(length=32), nullable=True))
    op.add_column('signals', sa.Column('parent_signal_id', sa.Integer(), nullable=True))
    op.add_column('signals', sa.Column('correlation_note', sa.Text(), nullable=True))

    op.create_index('ix_signals_telegram_message_id', 'signals', ['telegram_message_id'], unique=False)
    op.create_index('ix_signals_channel_message', 'signals', ['channel_id', 'telegram_message_id'], unique=False)
    op.create_foreign_key(
        'fk_signals_parent_signal_id',
        'signals',
        'signals',
        ['parent_signal_id'],
        ['id'],
        ondelete='SET NULL',
    )

    op.alter_column('signals', 'is_edit', server_default=None)
    op.alter_column('signals', 'message_intent', server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_signals_parent_signal_id', 'signals', type_='foreignkey')
    op.drop_index('ix_signals_channel_message', table_name='signals')
    op.drop_index('ix_signals_telegram_message_id', table_name='signals')

    op.drop_column('signals', 'correlation_note')
    op.drop_column('signals', 'parent_signal_id')
    op.drop_column('signals', 'update_type')
    op.drop_column('signals', 'message_intent')
    op.drop_column('signals', 'edited_at')
    op.drop_column('signals', 'is_edit')
    op.drop_column('signals', 'telegram_reply_to_message_id')
    op.drop_column('signals', 'telegram_message_id')
