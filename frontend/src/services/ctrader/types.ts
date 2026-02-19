export enum CTraderPayloadType {
  ProtoOAApplicationAuthReq = 2100,
  ProtoOAAccountAuthReq = 2102,
  ProtoOAExecutionEvent = 2126,
  ProtoOAErrorRes = 2142,
  ProtoOAReconcileReq = 2178,
  ProtoOAReconcileRes = 2179,
  ProtoOANewOrderReq = 2121,
  ProtoOAAmendPositionSLTPReq = 2127,
  ProtoOAClosePositionReq = 2128,
  ProtoOACancelOrderReq = 2123,
}

export enum CTraderOrderType {
  MARKET = 'MARKET',
  LIMIT = 'LIMIT',
  STOP = 'STOP',
}

export enum CTraderOrderStatus {
  PENDING = 'PENDING',
  ACCEPTED = 'ACCEPTED',
  REJECTED = 'REJECTED',
  PARTIALLY_FILLED = 'PARTIALLY_FILLED',
  FILLED = 'FILLED',
  CANCELED = 'CANCELED',
}

export enum CTraderPositionStatus {
  OPEN = 'OPEN',
  PARTIALLY_CLOSED = 'PARTIALLY_CLOSED',
  CLOSED = 'CLOSED',
}

export enum ExecutionEventType {
  ORDER_ACCEPTED = 'ORDER_ACCEPTED',
  ORDER_REJECTED = 'ORDER_REJECTED',
  ORDER_FILLED = 'ORDER_FILLED',
  ORDER_PARTIALLY_FILLED = 'ORDER_PARTIALLY_FILLED',
  ORDER_CANCELED = 'ORDER_CANCELED',
  POSITION_MODIFIED = 'POSITION_MODIFIED',
  POSITION_CLOSED = 'POSITION_CLOSED',
}

export interface CTraderConnectionOptions {
  wsUrl: string;
  clientMsgIdPrefix?: string;
  reconnect: {
    maxAttempts: number;
    baseDelayMs: number;
    maxDelayMs: number;
  };
  rateLimit: {
    maxRequestsPerSecond: number;
    queueLimit: number;
  };
  heartbeat: {
    intervalMs: number;
    timeoutMs: number;
  };
}

export interface BaseOrderRequest {
  accountId: number;
  symbolId: number;
  volume: number;
  stopLoss?: number;
  takeProfit?: number;
  clientOrderId?: string;
  comment?: string;
}

export interface MarketOrderRequest extends BaseOrderRequest {
  type: CTraderOrderType.MARKET;
  side: 'BUY' | 'SELL';
}

export interface LimitOrderRequest extends BaseOrderRequest {
  type: CTraderOrderType.LIMIT;
  side: 'BUY' | 'SELL';
  limitPrice: number;
  expiryTsMs?: number;
}

export interface StopOrderRequest extends BaseOrderRequest {
  type: CTraderOrderType.STOP;
  side: 'BUY' | 'SELL';
  stopPrice: number;
  expiryTsMs?: number;
}

export type PlaceOrderRequest = MarketOrderRequest | LimitOrderRequest | StopOrderRequest;

export interface ModifyPositionRequest {
  accountId: number;
  positionId: string;
  stopLoss?: number;
  takeProfit?: number;
  trailingStopLoss?: boolean;
}

export interface ClosePositionRequest {
  accountId: number;
  positionId: string;
  volume?: number;
}

export interface OrderState {
  id: string;
  accountId: number;
  symbolId: number;
  status: CTraderOrderStatus;
  type: CTraderOrderType;
  side: 'BUY' | 'SELL';
  requestedVolume: number;
  filledVolume: number;
  rejectedReason?: string;
  requestedAt: string;
  updatedAt: string;
}

export interface PositionState {
  id: string;
  accountId: number;
  symbolId: number;
  side: 'BUY' | 'SELL';
  status: CTraderPositionStatus;
  volume: number;
  entryPrice?: number;
  stopLoss?: number;
  takeProfit?: number;
  openedAt: string;
  updatedAt: string;
}

export interface ExecutionEvent {
  executionType: ExecutionEventType;
  accountId: number;
  orderId?: string;
  positionId?: string;
  symbolId?: number;
  side?: 'BUY' | 'SELL';
  orderType?: CTraderOrderType;
  requestedVolume?: number;
  filledVolume?: number;
  fillPrice?: number;
  stopLoss?: number;
  takeProfit?: number;
  reason?: string;
  tsIso: string;
  raw: unknown;
}

export interface ReconcileSnapshot {
  accountId: number;
  orders: OrderState[];
  positions: PositionState[];
  sourceTsIso: string;
}

export interface LocalStateSnapshot {
  orders: Record<string, OrderState>;
  positions: Record<string, PositionState>;
  updatedAt: string;
}

export interface UiStateSink {
  onOrderUpsert(order: OrderState): void;
  onPositionUpsert(position: PositionState): void;
  onOrderRemoved(orderId: string): void;
  onPositionRemoved(positionId: string): void;
  onExecutionEvent(event: ExecutionEvent): void;
  onReconciled(snapshot: ReconcileSnapshot): void;
}

export interface DbStateSink {
  upsertOrder(order: OrderState): Promise<void>;
  upsertPosition(position: PositionState): Promise<void>;
  removeOrder(orderId: string): Promise<void>;
  removePosition(positionId: string): Promise<void>;
  appendExecutionEvent(event: ExecutionEvent): Promise<void>;
  applyReconcileSnapshot(snapshot: ReconcileSnapshot): Promise<void>;
}

export interface CTraderMessageFrame {
  payloadType: CTraderPayloadType;
  clientMsgId?: string;
  payload: Uint8Array;
}

export interface CTraderDecodedMessage<T = unknown> {
  payloadType: CTraderPayloadType;
  clientMsgId?: string;
  payload: T;
}

export interface CTraderRequestContext {
  accountId: number;
  requestName: string;
  idempotencyKey?: string;
}
