"""
Accounts CRUD router — /accounts
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.core.crypto import encrypt_credentials
from backend.models.db import Account
from backend.models.session import get_db
from backend.schemas.api import AccountCreate, AccountOut, AccountUpdate

router = APIRouter(prefix="/accounts", tags=["accounts"], dependencies=[Depends(require_auth)])


def _to_out(account: Account) -> AccountOut:
    return AccountOut(
        id=account.id,
        type=account.type.value,
        label=account.label,
        is_active=account.is_active,
        balance=account.balance,
        equity=account.equity,
        margin=account.margin,
        free_margin=account.free_margin,
        currency=account.currency,
        created_at=account.created_at,
    )


@router.get("", response_model=list[AccountOut])
async def list_accounts(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Account).order_by(Account.created_at.desc()))
    return [_to_out(a) for a in result.scalars().all()]


@router.get("/{account_id}", response_model=AccountOut)
async def get_account(account_id: int, db: AsyncSession = Depends(get_db)):
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return _to_out(account)


@router.post("", 
    response_model=AccountOut, 
    status_code=status.HTTP_201_CREATED,
    summary="Create Trading Account",
    description="""
    Register a new broker trading account (cTrader, MT4, or MT5).
    
    Credentials are automatically encrypted before storage. Account will be activated 
    on the next startup or can be manually started via broker endpoints.
    
    **Required Fields by Broker Type:**
    
    **cTrader:**
    - `client_id`: OAuth2 client ID from cTrader Open API
    - `client_secret`: OAuth2 client secret
    - `access_token`: OAuth2 access token
    - `account_id`: cTrader account ID (numeric)
    - `host_type`: "demo" or "live"
    
    **MT4/MT5 (Coming Soon):**
    - `account_id`: MetaAPI account ID
    - `token`: MetaAPI token
    """,
    responses={
        201: {
            "description": "Account created successfully",
            "content": {
                "application/json": {
                    "example": {
                        "id": 1,
                        "type": "ctrader",
                        "label": "My cTrader Demo",
                        "is_active": True,
                        "balance": None,
                        "equity": None,
                        "margin": None,
                        "free_margin": None,
                        "currency": None,
                        "created_at": "2024-01-15T10:30:00Z"
                    }
                }
            }
        }
    }
)
async def create_account(body: AccountCreate, db: AsyncSession = Depends(get_db)):
    account = Account(
        type=body.type,
        label=body.label,
        credentials_json=encrypt_credentials(body.credentials),
        is_active=body.is_active,
    )
    db.add(account)
    await db.flush()
    await db.refresh(account)
    return _to_out(account)


@router.patch("/{account_id}", response_model=AccountOut)
async def update_account(account_id: int, body: AccountUpdate, db: AsyncSession = Depends(get_db)):
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    if body.label is not None:
        account.label = body.label
    if body.is_active is not None:
        account.is_active = body.is_active
    if body.credentials is not None:
        account.credentials_json = encrypt_credentials(body.credentials)

    await db.flush()
    await db.refresh(account)
    return _to_out(account)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(account_id: int, db: AsyncSession = Depends(get_db)):
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    await db.delete(account)


@router.post("/{account_id}/sync-symbols")
async def sync_account_symbols(account_id: int, symbols: list[str] | None = None):
    """
    Manually trigger synchronization of symbol information from the broker.
    """
    from backend.services.trade_manager import sync_symbol_info
    import asyncio
    
    # Run in background as it can take some time
    asyncio.create_task(sync_symbol_info(account_id, symbols))
    
    return {"message": "Symbol synchronization started in background"}

