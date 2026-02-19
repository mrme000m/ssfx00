/**
 * React Hook for Live Price Updates via WebSocket
 * 
 * Subscribes to PRICE_UPDATE events and maintains a cache of latest prices.
 * Components can subscribe to specific symbols or all price updates.
 */

import { useEffect, useState, useCallback, useRef } from 'react';
import wsClient, { WebSocketEventType, WebSocketMessage } from '../services/websocket';

export interface PriceData {
  symbol: string;
  bid: number;
  ask: number;
  mid: number;
  spread: number;
  timestamp: string;
}

interface PriceCache {
  [symbol: string]: PriceData;
}

interface UsePriceUpdatesOptions {
  symbols?: string[];  // Specific symbols to track (optional - if not provided, tracks all)
  autoSubscribe?: boolean;  // Auto-subscribe to WebSocket events (default: true)
}

export function usePriceUpdates(options: UsePriceUpdatesOptions = {}) {
  const { symbols, autoSubscribe = true } = options;
  const [prices, setPrices] = useState<PriceCache>({});
  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);
  const unsubscribeRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (!autoSubscribe) return;

    // Subscribe to price updates
    const unsubscribe = wsClient.on(WebSocketEventType.PRICE_UPDATE, (message: WebSocketMessage) => {
      const priceData = message.data as PriceData;
      
      // If symbols filter is set, only update if symbol matches
      if (symbols && symbols.length > 0 && !symbols.includes(priceData.symbol)) {
        return;
      }

      setPrices(prev => ({
        ...prev,
        [priceData.symbol]: priceData,
      }));
      setLastUpdate(new Date());
    });

    unsubscribeRef.current = unsubscribe;

    return () => {
      if (unsubscribeRef.current) {
        unsubscribeRef.current();
        unsubscribeRef.current = null;
      }
    };
  }, [autoSubscribe, symbols?.join(',')]);

  const getPrice = useCallback((symbol: string): PriceData | undefined => {
    return prices[symbol.toUpperCase()];
  }, [prices]);

  const getMidPrice = useCallback((symbol: string): number | undefined => {
    const price = prices[symbol.toUpperCase()];
    return price?.mid;
  }, [prices]);

  const getSpread = useCallback((symbol: string): number | undefined => {
    const price = prices[symbol.toUpperCase()];
    return price?.spread;
  }, [prices]);

  return {
    prices,
    lastUpdate,
    getPrice,
    getMidPrice,
    getSpread,
  };
}

export default usePriceUpdates;
