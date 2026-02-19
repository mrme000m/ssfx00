#!/usr/bin/env python3
"""
Test Event-Driven Price Streaming

Tests the new cTrader ProtoOASpotEvent subscription system.
"""
import asyncio
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from backend.services.ctrader_price_streamer import ctrader_price_streamer
from backend.services.live_price_fetcher import live_price_fetcher


async def test_event_driven_streaming():
    """Test event-driven price streaming."""
    print("=== Testing cTrader Event-Driven Price Streaming ===\n")
    
    # Start the price streamer
    print("1. Starting price streamer...")
    await ctrader_price_streamer.start()
    
    # Subscribe to symbols
    symbols = ["EURUSD", "GBPUSD", "XAUUSD"]
    print(f"\n2. Subscribing to symbols: {symbols}")
    
    for symbol in symbols:
        await ctrader_price_streamer.subscribe(symbol)
    
    # Monitor prices for 30 seconds
    print("\n3. Monitoring live prices for 30 seconds...")
    print("-" * 60)
    
    for i in range(30):
        print(f"\n[{i+1}s] Current Prices:")
        
        for symbol in symbols:
            price = ctrader_price_streamer.get_cached_price(symbol)
            if price:
                print(f"  {symbol:8s} | Bid: {price['bid']:10.5f} | Ask: {price['ask']:10.5f} | Spread: {price['spread']:.5f}")
            else:
                print(f"  {symbol:8s} | No price data yet")
        
        await asyncio.sleep(1)
    
    print("\n" + "-" * 60)
    print("\n4. Unsubscribing...")
    
    for symbol in symbols:
        await ctrader_price_streamer.unsubscribe(symbol)
    
    await ctrader_price_streamer.stop()
    
    print("\n✅ Test complete!")


async def test_aggregated_fetcher():
    """Test the aggregated price fetcher with event-driven backend."""
    print("\n=== Testing Aggregated Price Fetcher ===\n")
    
    # The aggregated fetcher will use the streamer internally
    symbols = ["EURUSD", "USDJPY"]
    
    print("Subscribing and fetching prices...")
    for symbol in symbols:
        await live_price_fetcher.subscribe_symbol(symbol)
    
    # Wait a bit for subscriptions
    await asyncio.sleep(2)
    
    for symbol in symbols:
        price = await live_price_fetcher.get_price(symbol)
        if price:
            print(f"  {symbol}: Bid={price['bid']:.5f}, Ask={price['ask']:.5f}")
        else:
            print(f"  {symbol}: No price available")
    
    print("\n✅ Aggregated fetcher test complete!")


if __name__ == "__main__":
    print("cTrader Event-Driven Price Streaming Test\n")
    print("=" * 60)
    
    try:
        asyncio.run(test_event_driven_streaming())
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
