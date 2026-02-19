"""Add quote_currency to symbol_info table

Revision ID: d3f8e9c1a2b4
Revises: c9a8b7d6e5f4
Create Date: 2026-02-19 05:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd3f8e9c1a2b4'
down_revision = '9b14d90067e9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add quote_currency and category columns to symbol_info
    op.add_column('symbol_info', sa.Column('quote_currency', sa.String(10), nullable=True))
    
    # Update existing records with default quote currencies based on symbol
    op.execute("""
        UPDATE symbol_info 
        SET quote_currency = 
            CASE 
                WHEN symbol LIKE '%JPY' THEN 'JPY'
                WHEN symbol LIKE 'XAU%' THEN 'USD'
                WHEN symbol LIKE 'XAG%' THEN 'USD'
                WHEN symbol IN ('US30', 'US100', 'US500', 'SPX500', 'NAS100', 'DOW30') THEN 'USD'
                WHEN symbol IN ('UK100', 'FTSE') THEN 'GBP'
                WHEN symbol IN ('GER30', 'DAX30', 'EU50') THEN 'EUR'
                WHEN symbol IN ('JPN225', 'NIKKEI') THEN 'JPY'
                ELSE SUBSTRING(symbol, -3)
            END
        WHERE quote_currency IS NULL
    """)
    
    # Update category based on symbol type
    op.execute("""
        UPDATE symbol_info 
        SET category = 
            CASE 
                WHEN symbol LIKE '%XAU%' OR symbol LIKE '%GOLD%' THEN 'metals'
                WHEN symbol LIKE '%XAG%' OR symbol LIKE '%SILVER%' THEN 'metals'
                WHEN symbol LIKE '%WTI%' OR symbol LIKE '%BRENT%' OR symbol LIKE '%OIL%' THEN 'energy'
                WHEN symbol IN ('US30', 'US100', 'US500', 'SPX500', 'NAS100', 'DOW30', 'UK100', 'FTSE', 'GER30', 'DAX30', 'EU50', 'JPN225', 'NIKKEI') THEN 'indices'
                ELSE 'forex'
            END
        WHERE category IS NULL
    """)
    
    # Make quote_currency NOT NULL with default
    op.alter_column('symbol_info', 'quote_currency', existing_type=sa.String(10), nullable=False, server_default='USD')


def downgrade() -> None:
    op.drop_column('symbol_info', 'quote_currency')
