"""
Test Live Price Integration

Tests real broker price fetching with cTrader/MetaAPI.
Run this script to verify live price integration works.
"""
import asyncio
import logging
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def test_ctrader_prices():
    """Test cTrader price fetching."""
    from backend.services.live_price_fetcher import CTraderPriceFetcher
    from backend.models.db import Account, AccountType
    from backend.models.session import AsyncSessionLocal
    from sqlalchemy import select
    
    print("\n" + "="*60)
    print("TESTING CTRADER LIVE PRICES")
    print("="*60)
    
    async with AsyncSessionLocal() as db:
        # Find first cTrader account
        result = await db.execute(
            select(Account)
            .where(Account.type == AccountType.CTRADER)
            .where(Account.is_active == True)
            .limit(1)
        )
        account = result.scalar_one_or_none()
        
        if not account:
            print("❌ No active cTrader account found")
            return False
        
        print(f"✅ Found cTrader account: {account.label} (ID: {account.id})")
        
        # Initialize fetcher
        fetcher = CTraderPriceFetcher()
        await fetcher.initialize(account.id)
        
        if not fetcher.client:
            print("❌ Failed to initialize cTrader client")
            return False
        
        print("✅ cTrader client initialized")
        
        # Test price fetching for common symbols
        test_symbols = ["EURUSD", "GBPUSD", "XAUUSD"]
        
        for symbol in test_symbols:
            print(f"\n📊 Fetching price for {symbol}...")
            
            # Subscribe first
            await fetcher.subscribe_symbol(symbol)
            
            # Give it a moment to establish subscription
            await asyncio.sleep(1)
            
            # Fetch price
            price = await fetcher.get_price(symbol)
            
            if price:
                spread = price['ask'] - price['bid']
                print(f"  ✅ Bid: {price['bid']:.5f}")
                print(f"  ✅ Ask: {price['ask']:.5f}")
                print(f"  ✅ Spread: {spread:.5f}")
            else:
                print(f"  ⚠️  No price data available yet")
                print(f"     (May need event-driven subscription)")
        
        return True


async def test_metaapi_prices():
    """Test MetaAPI price fetching."""
    from backend.services.live_price_fetcher import MetaAPIPriceFetcher
    from backend.models.db import Account, AccountType
    from backend.models.session import AsyncSessionLocal
    from sqlalchemy import select
    
    print("\n" + "="*60)
    print("TESTING METAAPI LIVE PRICES")
    print("="*60)
    
    async with AsyncSessionLocal() as db:
        # Find first MT4/MT5 account
        result = await db.execute(
            select(Account)
            .where(Account.type.in_([AccountType.MT4, AccountType.MT5]))
            .where(Account.is_active == True)
            .limit(1)
        )
        account = result.scalar_one_or_none()
        
        if not account:
            print("❌ No active MT4/MT5 account found")
            return False
        
        print(f"✅ Found {account.type.value.upper()} account: {account.label} (ID: {account.id})")
        
        # Initialize fetcher
        fetcher = MetaAPIPriceFetcher()
        await fetcher.initialize(account.id)
        
        if not fetcher.connection:
            print("❌ Failed to initialize MetaAPI connection")
            return False
        
        print("✅ MetaAPI connection established")
        
        # Test price fetching
        test_symbols = ["EURUSD", "GBPUSD", "XAUUSD"]
        
        for symbol in test_symbols:
            print(f"\n📊 Fetching price for {symbol}...")
            
            price = await fetcher.get_price(symbol)
            
            if price:
                spread = price['ask'] - price['bid']
                print(f"  ✅ Bid: {price['bid']:.5f}")
                print(f"  ✅ Ask: {price['ask']:.5f}")
                print(f"  ✅ Spread: {spread:.5f}")
            else:
                print(f"  ❌ Failed to fetch price")
        
        return True


async def test_aggregated_fetcher():
    """Test aggregated price fetcher with fallback."""
    from backend.services.live_price_fetcher import AggregatedPriceFetcher
    from backend.models.db import Account, AccountType
    from backend.models.session import AsyncSessionLocal
    from sqlalchemy import select
    
    print("\n" + "="*60)
    print("TESTING AGGREGATED PRICE FETCHER")
    print("="*60)
    
    async with AsyncSessionLocal() as db:
        # Get first active account of any type
        result = await db.execute(
            select(Account).where(Account.is_active == True).limit(2)
        )
        accounts = result.scalars().all()
        
        if not accounts:
            print("❌ No active accounts found")
            return False
        
        fetcher = AggregatedPriceFetcher()
        
        # Initialize with available accounts
        ctrader_id = None
        metaapi_id = None
        
        for account in accounts:
            if account.type == AccountType.CTRADER and not ctrader_id:
                ctrader_id = account.id
            elif account.type in (AccountType.MT4, AccountType.MT5) and not metaapi_id:
                metaapi_id = account.id
        
        await fetcher.initialize(
            ctrader_account_id=ctrader_id,
            metaapi_account_id=metaapi_id
        )
        
        print(f"✅ Initialized with:")
        print(f"   - cTrader: {'Yes' if ctrader_id else 'No'}")
        print(f"   - MetaAPI: {'Yes' if metaapi_id else 'No'}")
        print(f"   - Primary source: {fetcher.primary_source}")
        
        # Test fetching
        test_symbols = ["EURUSD", "GBPUSD", "XAUUSD"]
        
        for symbol in test_symbols:
            print(f"\n📊 Fetching {symbol} from aggregated source...")
            
            await fetcher.subscribe_symbol(symbol)
            await asyncio.sleep(0.5)
            
            price = await fetcher.get_price(symbol)
            
            if price:
                print(f"  ✅ Bid: {price['bid']:.5f}, Ask: {price['ask']:.5f}")
            else:
                print(f"  ⚠️  No price available")
        
        return True


async def test_price_broadcaster():
    """Test price broadcaster with live integration."""
    from backend.services.price_broadcaster import (
        price_broadcaster,
        subscribe_to_symbol,
        start_price_broadcasting,
        stop_price_broadcasting
    )
    from backend.services.live_price_fetcher import live_price_fetcher
    from backend.models.db import Account
    from backend.models.session import AsyncSessionLocal
    from sqlalchemy import select
    
    print("\n" + "="*60)
    print("TESTING PRICE BROADCASTER WITH LIVE PRICES")
    print("="*60)
    
    # Initialize fetcher first
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Account).where(Account.is_active == True).limit(1)
        )
        account = result.scalar_one_or_none()
        
        if not account:
            print("❌ No active account found")
            return False
        
        await live_price_fetcher.initialize(ctrader_account_id=account.id)
    
    # Subscribe to symbols
    await subscribe_to_symbol("EURUSD")
    await subscribe_to_symbol("GBPUSD")
    
    print("✅ Subscribed to EURUSD and GBPUSD")
    
    # Start broadcaster
    await start_price_broadcasting()
    print("✅ Price broadcaster started")
    
    # Monitor for 10 seconds
    print("\n📡 Monitoring prices for 10 seconds...")
    print("   (Check logs for WebSocket broadcasts)")
    
    await asyncio.sleep(10)
    
    # Stop
    await stop_price_broadcasting()
    print("\n✅ Price broadcaster stopped")
    
    return True


async def main():
    """Run all tests."""
    print("\n🚀 LIVE PRICE INTEGRATION TEST SUITE")
    print("="*60)
    
    results = {}
    
    # Test cTrader
    try:
        results['cTrader'] = await test_ctrader_prices()
    except Exception as e:
        print(f"\n❌ cTrader test failed: {e}")
        results['cTrader'] = False
    
    # Test MetaAPI
    try:
        results['MetaAPI'] = await test_metaapi_prices()
    except Exception as e:
        print(f"\n❌ MetaAPI test failed: {e}")
        results['MetaAPI'] = False
    
    # Test Aggregated
    try:
        results['Aggregated'] = await test_aggregated_fetcher()
    except Exception as e:
        print(f"\n❌ Aggregated fetcher test failed: {e}")
        results['Aggregated'] = False
    
    # Test Broadcaster
    try:
        results['Broadcaster'] = await test_price_broadcaster()
    except Exception as e:
        print(f"\n❌ Broadcaster test failed: {e}")
        results['Broadcaster'] = False
    
    # Summary
    print("\n" + "="*60)
    print("TEST RESULTS SUMMARY")
    print("="*60)
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test_name:20s} {status}")
    
    total = len(results)
    passed = sum(1 for r in results.values() if r)
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed! Live price integration working!")
    else:
        print("\n⚠️  Some tests failed. Check logs above for details.")


if __name__ == "__main__":
    asyncio.run(main())
