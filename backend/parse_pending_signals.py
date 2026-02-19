#!/usr/bin/env python3
"""
Batch process pending signals using Gemini AI.
Filters out non-trading messages and structures valid signals.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.models.session import AsyncSessionLocal
from backend.models.db import Signal
from backend.services import signal_parser
from sqlalchemy import select
import json


async def main():
    batch_size = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    
    print(f"🤖 Gemini AI Signal Parser")
    print(f"   Batch size: {batch_size}\n")
    
    # Get pending signals
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Signal)
            .where(Signal.status == "PENDING")
            .order_by(Signal.received_at.desc())
            .limit(batch_size)
        )
        signals = result.scalars().all()
        
        if not signals:
            print("✅ No pending signals to process!")
            return
        
        print(f"📥 Found {len(signals)} pending signals\n")
        
        processed = 0
        filtered = 0
        errors = 0
        
        for i, signal in enumerate(signals, 1):
            print(f"[{i}/{len(signals)}] Processing signal ID {signal.id}...")
            print(f"   Text preview: {signal.raw_text[:80]}...")
            
            try:
                # Parse with Gemini
                result = await signal_parser.parse_signal(signal.raw_text)
                
                # Check if it's a valid trading signal
                if result.get("symbol") and result.get("direction"):
                    # Valid trading signal
                    signal.status = "PARSED"
                    signal.parsed_json = json.dumps(result)
                    signal.confidence = result.get("confidence", 0.0)
                    signal.error_message = None
                    
                    print(f"   ✅ Parsed: {result['direction']} {result['symbol']} @ {result.get('entry', 'MARKET')}")
                    print(f"      SL: {result.get('sl')}, TP: {result.get('tp1')}, Confidence: {result.get('confidence', 0):.2f}")
                    processed += 1
                else:
                    # Not a valid trading signal (ad, announcement, etc.)
                    signal.status = "FILTERED"
                    signal.error_message = "Not a trading signal - missing symbol or direction"
                    
                    print(f"   🚫 Filtered: Not a trading signal")
                    filtered += 1
                
            except Exception as e:
                signal.status = "ERROR"
                signal.error_message = str(e)[:500]
                
                print(f"   ❌ Error: {e}")
                errors += 1
            
            # Commit after each signal
            await db.commit()
            print()
        
        print("=" * 80)
        print(f"✅ Batch processing complete!")
        print(f"   Parsed:   {processed}")
        print(f"   Filtered: {filtered}")
        print(f"   Errors:   {errors}")
        print(f"   Total:    {len(signals)}")


if __name__ == "__main__":
    asyncio.run(main())
