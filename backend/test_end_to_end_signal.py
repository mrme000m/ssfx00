#!/usr/bin/env python3
"""
End-to-end signal test: Parse → Execute → Track

Tests the full signal flow from raw text to executed trade.
"""
import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.models.session import AsyncSessionLocal
from backend.models.db import Signal, Trade, Account
from backend.services import signal_parser
from backend.services.trade_manager import process_signal
from sqlalchemy import select
import json


# Test signal
TEST_SIGNAL = """XAUUSD BUY 5050.00

SL: 5040.00
TP: 5070.00
--Trade by TestBot"""


async def main():
    print("🧪 End-to-End Signal Test")
    print("=" * 80)
    print()
    
    # ========== STEP 1: Parse Signal ==========
    print("📝 STEP 1: Parsing Signal with Gemini AI")
    print("-" * 80)
    print(f"Raw Signal:\n{TEST_SIGNAL}\n")
    
    try:
        parsed = await signal_parser.parse_signal(TEST_SIGNAL)
        
        if not parsed.get("symbol") or not parsed.get("direction"):
            print("❌ Parsing failed - not a valid trading signal")
            return
        
        print("✅ Parsed Successfully!")
        print(f"   Symbol: {parsed['symbol']}")
        print(f"   Direction: {parsed['direction']}")
        print(f"   Entry: {parsed.get('entry', 'MARKET')}")
        print(f"   Stop Loss: {parsed.get('sl')}")
        print(f"   Take Profit: {parsed.get('tp1')}")
        print(f"   Confidence: {parsed.get('confidence', 0):.2%}")
        print()
        
    except Exception as e:
        print(f"❌ Parsing Error: {e}")
        return
    
    # ========== STEP 2: Store in Database ==========
    print("💾 STEP 2: Storing Signal in Database")
    print("-" * 80)
    
    async with AsyncSessionLocal() as db:
        # Create signal record
        signal = Signal(
            channel_id=3,  # Using the existing channel
            channel_name="Test Channel",
            raw_text=TEST_SIGNAL,
            received_at=datetime.now(timezone.utc),
            parsed_json=json.dumps(parsed),
            status="PARSED",
            confidence=parsed.get("confidence", 0.0),
        )
        db.add(signal)
        await db.flush()
        await db.refresh(signal)
        
        signal_id = signal.id
        print(f"✅ Signal stored with ID: {signal_id}")
        print()
        
        # ========== STEP 3: Execute on cTrader ==========
        print("🚀 STEP 3: Executing Signal on cTrader Demo")
        print("-" * 80)
        
        # Check if cTrader account is available
        result = await db.execute(
            select(Account).where(Account.type == 'ctrader', Account.is_active == True)
        )
        ctrader_account = result.scalar_one_or_none()
        
        if not ctrader_account:
            print("⚠️  No active cTrader account found")
            print("   Signal will be stored but not executed")
            await db.commit()
            return
        
        print(f"   Using account: {ctrader_account.label} (ID: {ctrader_account.id})")
        
        await db.commit()
    
    # Execute the signal
    try:
        trade_ids = await process_signal(signal_id, parsed)
        
        if trade_ids:
            print(f"✅ Trade(s) created: {trade_ids}")
            print()
            
            # ========== STEP 4: Verify Trade ==========
            print("✅ STEP 4: Verifying Trade in Database")
            print("-" * 80)
            
            async with AsyncSessionLocal() as db:
                for trade_id in trade_ids:
                    trade = await db.get(Trade, trade_id)
                    if trade:
                        print(f"   Trade ID: {trade.id}")
                        print(f"   Account: {trade.account_id}")
                        print(f"   Symbol: {trade.symbol}")
                        print(f"   Direction: {trade.direction}")
                        print(f"   Volume: {trade.volume}")
                        print(f"   Entry Price: {trade.entry_price}")
                        print(f"   Stop Loss: {trade.stop_loss}")
                        print(f"   Take Profit: {trade.take_profit}")
                        print(f"   Status: {trade.status}")
                        print(f"   Broker Position ID: {trade.broker_position_id or 'N/A'}")
                        print()
        else:
            print("⚠️  No trades created")
            print("   Check routing rules and account configuration")
            
    except Exception as e:
        print(f"❌ Execution Error: {e}")
        import traceback
        traceback.print_exc()
        return
    
    # ========== Summary ==========
    print("=" * 80)
    print("🎉 End-to-End Test Complete!")
    print()
    print("Summary:")
    print(f"  ✅ Signal parsed: {parsed['symbol']} {parsed['direction']}")
    print(f"  ✅ Signal stored: ID {signal_id}")
    print(f"  ✅ Trades created: {len(trade_ids) if trade_ids else 0}")
    print()
    print("Next Steps:")
    print("  1. Check the Signals view in the web UI")
    print("  2. Check the Trades view to see execution status")
    print("  3. Monitor cTrader demo account for the position")


if __name__ == "__main__":
    asyncio.run(main())
