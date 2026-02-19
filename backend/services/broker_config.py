"""
Broker Auto-Configuration from Environment Variables

Automatically creates/updates broker accounts from .env settings.
"""
import logging
from typing import Any

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.core.crypto import encrypt_credentials
from backend.models.db import Account, AccountType
from backend.models.session import AsyncSessionLocal

logger = logging.getLogger(__name__)


async def auto_configure_brokers() -> dict[str, Any]:
    """
    Auto-configure broker accounts from environment variables.
    
    Returns:
        Dict with status of each broker configuration attempt.
    """
    results = {
        "ctrader": {"configured": False, "message": ""},
        "metaapi": {"configured": False, "message": ""},
    }
    
    async with AsyncSessionLocal() as db:
        # Configure cTrader
        if await _should_configure_ctrader():
            try:
                account_id = await _configure_ctrader_account(db)
                results["ctrader"]["configured"] = True
                results["ctrader"]["message"] = f"cTrader account configured (ID: {account_id})"
                results["ctrader"]["account_id"] = account_id
                logger.info("✅ Auto-configured cTrader account from .env")
            except Exception as e:
                results["ctrader"]["message"] = f"Failed: {str(e)}"
                logger.error("❌ Failed to auto-configure cTrader: %s", e)
        else:
            results["ctrader"]["message"] = "No valid cTrader credentials in .env"
        
        # Configure MetaAPI (future)
        # if await _should_configure_metaapi():
        #     ...
        
        await db.commit()
    
    return results


async def _should_configure_ctrader() -> bool:
    """Check if cTrader credentials are present and valid in .env"""
    return bool(
        settings.CTRADER_CLIENT_ID
        and settings.CTRADER_CLIENT_SECRET
        and settings.CTRADER_ACCESS_TOKEN
        and settings.CTRADER_ACCOUNT_ID
        and settings.CTRADER_CLIENT_ID != "x"  # Not placeholder
    )


async def _configure_ctrader_account(db: AsyncSession) -> int:
    """
    Create or update cTrader account from .env settings.
    
    Returns:
        Account ID
    """
    # Deactivate any other cTrader accounts that are not auto-configured
    # This prevents conflicts with manually created accounts that have empty credentials
    await db.execute(
        select(Account).where(
            Account.type == AccountType.CTRADER,
            Account.is_active == True,
            ~Account.label.like("%env%") & ~Account.label.like("%auto%")
        )
    )
    other_accounts = await db.execute(
        select(Account).where(
            Account.type == AccountType.CTRADER,
            Account.is_active == True,
            ~Account.label.like("%env%") & ~Account.label.like("%auto%")
        )
    )
    for acct in other_accounts.scalars().all():
        acct.is_active = False
        logger.info("Deactivated manual cTrader account %d (%s) to prevent conflicts with auto-configured account", acct.id, acct.label)
    
    # Check if auto-configured account already exists
    result = await db.execute(
        select(Account).where(
            Account.type == AccountType.CTRADER,
            Account.label.like("%env%") | Account.label.like("%auto%")
        )
    )
    account = result.scalar_one_or_none()
    
    # Prepare credentials
    credentials = {
        "client_id": settings.CTRADER_CLIENT_ID,
        "client_secret": settings.CTRADER_CLIENT_SECRET,
        "access_token": settings.CTRADER_ACCESS_TOKEN,
        "account_id": settings.CTRADER_ACCOUNT_ID,
    }
    
    # Determine label based on host type
    is_demo = settings.CTRADER_HOST_TYPE.lower() == "demo"
    default_label = f"cTrader {'Demo' if is_demo else 'Live'} (auto-configured)"
    
    if account:
        # Update existing account
        account.credentials_json = encrypt_credentials(credentials)
        account.is_active = True
        # Set realistic Pepperstone defaults if not set
        if account.leverage is None or account.leverage == 50:
            account.leverage = 30 # Pepperstone Retail Default for Majors
        logger.info("Updated existing cTrader account ID %d", account.id)
    else:
        # Create new account
        account = Account(
            type=AccountType.CTRADER,
            label=default_label,
            credentials_json=encrypt_credentials(credentials),
            is_active=True,
            leverage=30, # Pepperstone Retail Default for Majors
            currency="USD"
        )
        db.add(account)
        await db.flush()
        await db.refresh(account)
        logger.info("Created new cTrader account ID %d", account.id)
    
    # Pre-populate some Pepperstone symbol defaults to avoid invalid values from the start
    await _prepopulate_pepperstone_symbols(db, account.id)
    
    return account.id


async def _prepopulate_pepperstone_symbols(db: AsyncSession, account_id: int):
    """Pre-populate SymbolInfo with realistic Pepperstone defaults."""
    from backend.models.db import SymbolInfo
    
    # Common Pepperstone symbols with their standard specs
    # Format: (symbol, pip_size, contract_size, leverage_override)
    defaults = [
        ("EURUSD", 0.0001, 100000, 30),
        ("GBPUSD", 0.0001, 100000, 30),
        ("USDJPY", 0.01, 100000, 30),
        ("AUDUSD", 0.0001, 100000, 30),
        ("XAUUSD", 0.01, 100, 20),   # Gold leverage is usually lower (20:1)
        ("XAGUSD", 0.01, 5000, 20),  # Silver
        ("US30", 1.0, 10, 20),       # Dow Jones
        ("NAS100", 1.0, 10, 20),     # Nasdaq
    ]
    
    for sym, pip, contract, leverage in defaults:
        # Check if already exists
        stmt = select(SymbolInfo).where(
            and_(
                SymbolInfo.account_id == account_id,
                SymbolInfo.symbol == sym
            )
        )
        res = await db.execute(stmt)
        if res.scalar_one_or_none():
            continue
            
        db_info = SymbolInfo(
            account_id=account_id,
            symbol=sym,
            pip_size=pip,
            contract_size=contract,
            min_volume=0.01,
            volume_step=0.01,
            leverage=leverage,
            digits=2 if "JPY" in sym or "XAU" in sym or "XAG" in sym else 5
        )
        db.add(db_info)
    
    await db.flush()


async def validate_broker_config() -> dict[str, Any]:
    """
    Validate broker configurations and return status.
    
    Returns:
        Dict with validation status for each broker type.
    """
    status = {
        "ctrader": {
            "env_configured": await _should_configure_ctrader(),
            "credentials": {
                "client_id": bool(settings.CTRADER_CLIENT_ID and settings.CTRADER_CLIENT_ID != "x"),
                "client_secret": bool(settings.CTRADER_CLIENT_SECRET and settings.CTRADER_CLIENT_SECRET != "x"),
                "access_token": bool(settings.CTRADER_ACCESS_TOKEN and settings.CTRADER_ACCESS_TOKEN != "x"),
                "account_id": bool(settings.CTRADER_ACCOUNT_ID and settings.CTRADER_ACCOUNT_ID != "999"),
            },
            "host_type": settings.CTRADER_HOST_TYPE,
        },
        "metaapi": {
            "env_configured": False,
            "credentials": {},
        },
    }
    
    # Check if accounts exist in database
    async with AsyncSessionLocal() as db:
        # Check cTrader accounts
        result = await db.execute(
            select(Account).where(Account.type == AccountType.CTRADER, Account.is_active == True)
        )
        ctrader_accounts = result.scalars().all()
        status["ctrader"]["db_accounts"] = len(ctrader_accounts)
        status["ctrader"]["accounts"] = [
            {
                "id": acc.id,
                "label": acc.label,
                "active": acc.is_active,
            }
            for acc in ctrader_accounts
        ]
        
        # Check MetaAPI accounts
        result = await db.execute(
            select(Account).where(
                Account.type.in_([AccountType.MT4, AccountType.MT5]),
                Account.is_active == True
            )
        )
        mt_accounts = result.scalars().all()
        status["metaapi"]["db_accounts"] = len(mt_accounts)
        status["metaapi"]["accounts"] = [
            {
                "id": acc.id,
                "label": acc.label,
                "type": acc.type.value,
                "active": acc.is_active,
            }
            for acc in mt_accounts
        ]
    
    return status
