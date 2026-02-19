import WebSocket, { RawData } from 'ws';
import { CTraderConnectionOptions } from './types';
import { CTraderConnectionError, CTraderRateLimitError } from './errors';
import { DispatchTransport } from './protocol';

interface QueueItem {
  payload: Uint8Array;
  resolve: () => void;
  reject: (reason?: unknown) => void;
  enqueuedAt: number;
}

type BinaryListener = (payload: Uint8Array) => void;
type ConnectionListener = (connected: boolean) => void;

type ErrorListener = (error: Error) => void;

export interface CTraderSocketClientOptions extends CTraderConnectionOptions {
  authToken?: string;
  allowInsecureWs?: boolean;
}

export class CTraderSocketClient implements DispatchTransport {
  private ws: WebSocket | null = null;
  private readonly binaryListeners = new Set<BinaryListener>();
  private readonly connectionListeners = new Set<ConnectionListener>();
  private readonly errorListeners = new Set<ErrorListener>();

  private reconnectAttempts = 0;
  private intentionalClose = false;
  private queue: QueueItem[] = [];
  private tokenBucket: number;
  private tokenRefillTimer?: ReturnType<typeof setInterval>;
  private heartbeatTimer?: ReturnType<typeof setInterval>;
  private heartbeatTimeoutTimer?: ReturnType<typeof setTimeout>;

  constructor(private readonly options: CTraderSocketClientOptions) {
    if (!options.allowInsecureWs && !options.wsUrl.startsWith('wss://')) {
      throw new CTraderConnectionError('Secure WebSocket required: use wss:// URL');
    }

    this.tokenBucket = Math.max(1, options.rateLimit.maxRequestsPerSecond);
  }

  async connect(): Promise<void> {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.intentionalClose = false;
    await this.openSocket();
    this.startTokenRefill();
    this.startHeartbeat();
  }

  async disconnect(): Promise<void> {
    this.intentionalClose = true;
    this.stopHeartbeat();
    this.stopTokenRefill();

    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }

    const pending = this.queue;
    this.queue = [];
    pending.forEach((item) => item.reject(new CTraderConnectionError('Disconnected while request was queued')));
  }

  subscribeBinary(onMessage: (payload: Uint8Array) => void): () => void {
    this.binaryListeners.add(onMessage);
    return () => this.binaryListeners.delete(onMessage);
  }

  onConnection(listener: ConnectionListener): () => void {
    this.connectionListeners.add(listener);
    return () => this.connectionListeners.delete(listener);
  }

  onError(listener: ErrorListener): () => void {
    this.errorListeners.add(listener);
    return () => this.errorListeners.delete(listener);
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }

  async sendBinary(payload: Uint8Array): Promise<void> {
    if (this.queue.length >= this.options.rateLimit.queueLimit) {
      throw new CTraderRateLimitError('Outbound queue limit reached', 1000);
    }

    return new Promise<void>((resolve, reject) => {
      this.queue.push({ payload, resolve, reject, enqueuedAt: Date.now() });
      this.flushQueue();
    });
  }

  private async openSocket(): Promise<void> {
    const url = this.options.authToken
      ? `${this.options.wsUrl}${this.options.wsUrl.includes('?') ? '&' : '?'}token=${encodeURIComponent(this.options.authToken)}`
      : this.options.wsUrl;

    await new Promise<void>((resolve, reject) => {
      const ws = new WebSocket(url);
      this.ws = ws;

      ws.on('open', () => {
        this.reconnectAttempts = 0;
        this.connectionListeners.forEach((listener) => listener(true));
        resolve();
        this.flushQueue();
      });

      ws.on('message', (message: RawData) => {
        const payload = normalizeRawData(message);

        this.binaryListeners.forEach((listener) => listener(payload));
      });

      ws.on('pong', () => {
        if (this.heartbeatTimeoutTimer) {
          clearTimeout(this.heartbeatTimeoutTimer);
          this.heartbeatTimeoutTimer = undefined;
        }
      });

      ws.on('close', () => {
        this.connectionListeners.forEach((listener) => listener(false));
        this.stopHeartbeat();
        if (!this.intentionalClose) {
          void this.scheduleReconnect();
        }
      });

      ws.on('error', (err: Error) => {
        const error = new CTraderConnectionError('WebSocket error', err);
        this.errorListeners.forEach((listener) => listener(error));
        reject(error);
      });
    });
  }

  private async scheduleReconnect(): Promise<void> {
    if (this.reconnectAttempts >= this.options.reconnect.maxAttempts) {
      const exhaustedError = new CTraderConnectionError(
        `Reconnect attempts exhausted (${this.options.reconnect.maxAttempts})`,
      );
      this.errorListeners.forEach((listener) => listener(exhaustedError));
      return;
    }

    this.reconnectAttempts += 1;
    const exponentialDelay = this.options.reconnect.baseDelayMs * 2 ** (this.reconnectAttempts - 1);
    const delayMs = Math.min(exponentialDelay, this.options.reconnect.maxDelayMs);

    await new Promise((resolve) => setTimeout(resolve, delayMs));

    try {
      await this.openSocket();
      this.startHeartbeat();
      this.flushQueue();
    } catch (error) {
      this.errorListeners.forEach((listener) => {
        listener(error instanceof Error ? error : new CTraderConnectionError('Reconnect attempt failed', error));
      });
      await this.scheduleReconnect();
    }
  }

  private startTokenRefill(): void {
    this.stopTokenRefill();
    this.tokenRefillTimer = setInterval(() => {
      this.tokenBucket = this.options.rateLimit.maxRequestsPerSecond;
      this.flushQueue();
    }, 1000);
  }

  private stopTokenRefill(): void {
    if (this.tokenRefillTimer) {
      clearInterval(this.tokenRefillTimer);
      this.tokenRefillTimer = undefined;
    }
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();

    this.heartbeatTimer = setInterval(() => {
      if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
        return;
      }

      this.ws.ping();
      this.heartbeatTimeoutTimer = setTimeout(() => {
        this.ws?.terminate();
      }, this.options.heartbeat.timeoutMs);
    }, this.options.heartbeat.intervalMs);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = undefined;
    }

    if (this.heartbeatTimeoutTimer) {
      clearTimeout(this.heartbeatTimeoutTimer);
      this.heartbeatTimeoutTimer = undefined;
    }
  }

  private flushQueue(): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return;
    }

    while (this.queue.length > 0 && this.tokenBucket > 0) {
      const item = this.queue.shift();
      if (!item) {
        return;
      }

      if (Date.now() - item.enqueuedAt > 60000) {
        item.reject(new CTraderConnectionError('Queued request expired after waiting 60s'));
        continue;
      }

      this.tokenBucket -= 1;
      this.ws.send(item.payload, (error?: Error) => {
        if (error) {
          item.reject(new CTraderConnectionError('Failed to send WebSocket payload', error));
          return;
        }
        item.resolve();
      });
    }
  }
}

function normalizeRawData(message: RawData): Uint8Array {
  if (typeof message === 'string') {
    return new Uint8Array(Buffer.from(message));
  }

  if (Array.isArray(message)) {
    return new Uint8Array(Buffer.concat(message));
  }

  if (message instanceof ArrayBuffer) {
    return new Uint8Array(message);
  }

  return message instanceof Uint8Array ? message : new Uint8Array(message);
}
