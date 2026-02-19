/**
 * React Hook for WebSocket Integration
 * Manages WebSocket connection lifecycle and event subscriptions
 */

import { useEffect, useRef, useState } from 'react';
import wsClient, { WebSocketEventType, WebSocketMessage } from '../services/websocket';

interface UseWebSocketOptions {
  autoConnect?: boolean;
  onMessage?: (message: WebSocketMessage) => void;
}

export function useWebSocket(options: UseWebSocketOptions = {}) {
  const { autoConnect = true, onMessage } = options;
  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<WebSocketMessage | null>(null);
  const unsubscribeRefs = useRef<(() => void)[]>([]);

  useEffect(() => {
    if (autoConnect) {
      wsClient.connect();
    }

    // Subscribe to connection status
    const unsubscribeStatus = wsClient.on(
      WebSocketEventType.CONNECTION_STATUS,
      (message) => {
        setIsConnected(message.data.connected);
      }
    );
    unsubscribeRefs.current.push(unsubscribeStatus);

    // Subscribe to all messages if onMessage provided
    if (onMessage) {
      const unsubscribeAll = wsClient.on('*' as WebSocketEventType, onMessage);
      unsubscribeRefs.current.push(unsubscribeAll);
    }

    // Update last message for all events
    const updateLastMessage = wsClient.on('*' as WebSocketEventType, (message) => {
      setLastMessage(message);
    });
    unsubscribeRefs.current.push(updateLastMessage);

    return () => {
      unsubscribeRefs.current.forEach((unsub) => unsub());
      unsubscribeRefs.current = [];
    };
  }, [autoConnect, onMessage]);

  const subscribe = (eventType: WebSocketEventType, callback: (message: WebSocketMessage) => void) => {
    return wsClient.on(eventType, callback);
  };

  const send = (message: any) => {
    wsClient.send(message);
  };

  return {
    isConnected,
    lastMessage,
    subscribe,
    send,
    connect: () => wsClient.connect(),
    disconnect: () => wsClient.disconnect(),
  };
}

export default useWebSocket;
