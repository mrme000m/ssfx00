/**
 * React Hook for Position/Order Updates via WebSocket
 * 
 * Subscribes to POSITION_UPDATED, TRADE_OPENED, TRADE_CLOSED, TRADE_MODIFIED events
 * and maintains a real-time view of positions.
 */

import { useEffect, useState, useCallback, useRef } from 'react';
import wsClient, { WebSocketEventType, WebSocketMessage } from '../services/websocket';

interface PositionUpdateData {
  broker_position_id: string;
  position_id: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  volume: number;
  entry_price: number;
  current_price?: number;
  stop_loss?: number;
  take_profit?: number;
  pnl_gross?: number;
  pnl_net?: number;
  swap?: number;
  commission?: number;
  account_db_id?: number;
  account_id?: number;
}

interface TradeOpenedData {
  deal_id: string;
  position_id: string;
  symbol: string;
  side: string;
  volume: number;
  price: number;
  account_db_id: number;
}

interface TradeClosedData {
  deal_id: string;
  position_id: string;
  symbol: string;
  pnl: number;
  account_db_id: number;
}

interface UsePositionUpdatesOptions {
  accountId?: number;  // Filter by account ID (optional)
  autoSubscribe?: boolean;  // Auto-subscribe to WebSocket events (default: true)
  onPositionOpened?: (data: TradeOpenedData) => void;
  onPositionClosed?: (data: TradeClosedData) => void;
  onPositionModified?: (data: PositionUpdateData) => void;
}

export function usePositionUpdates(options: UsePositionUpdatesOptions = {}) {
  const { 
    accountId, 
    autoSubscribe = true,
    onPositionOpened,
    onPositionClosed,
    onPositionModified,
  } = options;
  
  const [positions, setPositions] = useState<Map<string, PositionUpdateData>>(new Map());
  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);
  const unsubscribeRefs = useRef<(() => void)[]>([]);

  useEffect(() => {
    if (!autoSubscribe) return;

    const unsubscribers: (() => void)[] = [];

    // Subscribe to position updates
    const unsubPosition = wsClient.on(WebSocketEventType.POSITION_UPDATED, (message: WebSocketMessage) => {
      const data = message.data as PositionUpdateData;
      
      // Filter by account if specified
      if (accountId && data.account_db_id !== accountId) {
        return;
      }

      setPositions(prev => {
        const newMap = new Map(prev);
        newMap.set(data.position_id, data);
        return newMap;
      });
      setLastUpdate(new Date());
      
      if (onPositionModified) {
        onPositionModified(data);
      }
    });
    unsubscribers.push(unsubPosition);

    // Subscribe to trade opened events
    const unsubOpened = wsClient.on(WebSocketEventType.TRADE_OPENED, (message: WebSocketMessage) => {
      const data = message.data as TradeOpenedData;
      
      if (accountId && data.account_db_id !== accountId) {
        return;
      }

      setLastUpdate(new Date());
      
      if (onPositionOpened) {
        onPositionOpened(data);
      }
    });
    unsubscribers.push(unsubOpened);

    // Subscribe to trade closed events
    const unsubClosed = wsClient.on(WebSocketEventType.TRADE_CLOSED, (message: WebSocketMessage) => {
      const data = message.data as TradeClosedData;
      
      if (accountId && data.account_db_id !== accountId) {
        return;
      }

      // Remove position from cache
      setPositions(prev => {
        const newMap = new Map(prev);
        newMap.delete(String(data.position_id));
        return newMap;
      });
      setLastUpdate(new Date());
      
      if (onPositionClosed) {
        onPositionClosed(data);
      }
    });
    unsubscribers.push(unsubClosed);

    // Subscribe to trade modified events
    const unsubModified = wsClient.on(WebSocketEventType.TRADE_MODIFIED, (message: WebSocketMessage) => {
      const data = message.data as PositionUpdateData;
      
      if (accountId && data.account_db_id !== accountId) {
        return;
      }

      setPositions(prev => {
        const newMap = new Map(prev);
        newMap.set(data.position_id, data);
        return newMap;
      });
      setLastUpdate(new Date());
      
      if (onPositionModified) {
        onPositionModified(data);
      }
    });
    unsubscribers.push(unsubModified);

    unsubscribeRefs.current = unsubscribers;

    return () => {
      unsubscribers.forEach(unsub => unsub());
      unsubscribeRefs.current = [];
    };
  }, [autoSubscribe, accountId, onPositionOpened, onPositionClosed, onPositionModified]);

  const getPosition = useCallback((positionId: string): PositionUpdateData | undefined => {
    return positions.get(positionId);
  }, [positions]);

  const getPositionsBySymbol = useCallback((symbol: string): PositionUpdateData[] => {
    const upperSymbol = symbol.toUpperCase();
    return Array.from(positions.values()).filter(p => p.symbol === upperSymbol);
  }, [positions]);

  const getAllPositions = useCallback((): PositionUpdateData[] => {
    return Array.from(positions.values());
  }, [positions]);

  const getTotalPnL = useCallback((): number => {
    return Array.from(positions.values()).reduce((sum, p) => sum + (p.pnl_net || 0), 0);
  }, [positions]);

  return {
    positions: getAllPositions(),
    positionsMap: positions,
    lastUpdate,
    getPosition,
    getPositionsBySymbol,
    getAllPositions,
    getTotalPnL,
  };
}

export default usePositionUpdates;
