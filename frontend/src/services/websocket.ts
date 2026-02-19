/**
 * WebSocket Client for Real-time Updates
 * Connects to backend WebSocket endpoint for live signals, trades, and account updates
 */

const WS_BASE_URL =
  ((import.meta as ImportMeta & { env?: Record<string, string> }).env?.VITE_WS_BASE_URL ??
    'ws://localhost:8000');

export enum WebSocketEventType {
  SIGNAL_RECEIVED = 'signal_received',
  SIGNAL_PARSED = 'signal_parsed',
  SIGNAL_UPDATED = 'signal_updated',
  TRADE_OPENED = 'trade_opened',
  TRADE_CLOSED = 'trade_closed',
  TRADE_MODIFIED = 'trade_modified',
  ACCOUNT_UPDATE = 'account_update',
  POSITIONS_RECONCILED = 'positions_reconciled',
  PRICE_UPDATE = 'price_update',
  RISK_UPDATE = 'risk_update',
  ERROR = 'error',
  CONNECTION_STATUS = 'connection_status',
  POSITION_UPDATED = 'position_updated',
}

export interface WebSocketMessage {
  type: WebSocketEventType;
  data: any;
  timestamp: string;
}

type EventCallback = (message: WebSocketMessage) => void;

class WebSocketClient {
  private ws: WebSocket | null = null;
  private reconnectTimeout: number = 3000;
  private reconnectAttempts: number = 0;
  private maxReconnectAttempts: number = 10;
  private listeners: Map<WebSocketEventType, Set<EventCallback>> = new Map();
  private url: string;
  private token: string | null = null;

  constructor(endpoint: string = '/ws') {
    this.url = `${WS_BASE_URL}${endpoint}`;
    this.token = localStorage.getItem('auth_token');
  }

  connect() {
    if (this.ws?.readyState === WebSocket.OPEN) {
      console.log('WebSocket already connected');
      return;
    }

    // Refresh token in case the user logged in after this client was constructed
    this.token = localStorage.getItem('auth_token');

    const wsUrl = this.token ? `${this.url}?token=${this.token}` : this.url;
    
    try {
      this.ws = new WebSocket(wsUrl);

      this.ws.onopen = () => {
        console.log('WebSocket connected');
        this.reconnectAttempts = 0;
        this.emit({
          type: WebSocketEventType.CONNECTION_STATUS,
          data: { connected: true },
          timestamp: new Date().toISOString(),
        });
      };

      this.ws.onmessage = (event) => {
        try {
          const message: WebSocketMessage = JSON.parse(event.data);
          this.emit(message);
        } catch (error) {
          console.error('Failed to parse WebSocket message:', error);
        }
      };

      this.ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        this.emit({
          type: WebSocketEventType.ERROR,
          data: { error: 'WebSocket connection error' },
          timestamp: new Date().toISOString(),
        });
      };

      this.ws.onclose = () => {
        console.log('WebSocket disconnected');
        this.emit({
          type: WebSocketEventType.CONNECTION_STATUS,
          data: { connected: false },
          timestamp: new Date().toISOString(),
        });

        // Attempt reconnection
        if (this.reconnectAttempts < this.maxReconnectAttempts) {
          this.reconnectAttempts++;
          console.log(`Reconnecting... (attempt ${this.reconnectAttempts}/${this.maxReconnectAttempts})`);
          setTimeout(() => this.connect(), this.reconnectTimeout);
        }
      };
    } catch (error) {
      console.error('Failed to create WebSocket connection:', error);
    }
  }

  disconnect() {
    if (this.ws) {
      this.reconnectAttempts = this.maxReconnectAttempts; // Prevent reconnection
      this.ws.close();
      this.ws = null;
    }
  }

  on(eventType: WebSocketEventType, callback: EventCallback) {
    if (!this.listeners.has(eventType)) {
      this.listeners.set(eventType, new Set());
    }
    this.listeners.get(eventType)!.add(callback);

    // Return unsubscribe function
    return () => {
      this.listeners.get(eventType)?.delete(callback);
    };
  }

  off(eventType: WebSocketEventType, callback: EventCallback) {
    this.listeners.get(eventType)?.delete(callback);
  }

  private emit(message: WebSocketMessage) {
    const callbacks = this.listeners.get(message.type);
    if (callbacks) {
      callbacks.forEach((callback) => callback(message));
    }

    // Also emit to wildcard listeners (if we add them)
    const allCallbacks = this.listeners.get('*' as WebSocketEventType);
    if (allCallbacks) {
      allCallbacks.forEach((callback) => callback(message));
    }
  }

  send(message: any) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    } else {
      console.warn('WebSocket not connected, message not sent:', message);
    }
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }
}

export const wsClient = new WebSocketClient();
export default wsClient;
