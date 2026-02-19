import {
  ClosePositionRequest,
  CTraderOrderType,
  CTraderPayloadType,
  CTraderRequestContext,
  ExecutionEvent,
  ExecutionEventType,
  LimitOrderRequest,
  MarketOrderRequest,
  ModifyPositionRequest,
  PlaceOrderRequest,
  StopOrderRequest,
} from './types';
import { CTraderMessageDispatcher, DispatchTransport } from './protocol';
import { CTraderLocalStateManager, buildRejectedOrderEvent } from './stateManager';
import { CTraderProtocolError } from './errors';

interface LifecycleDeps {
  dispatcher: CTraderMessageDispatcher;
  transport: DispatchTransport;
  stateManager: CTraderLocalStateManager;
  logger?: Pick<Console, 'error' | 'warn' | 'info'>;
}

export class CTraderLifecycleService {
  private readonly logger: Pick<Console, 'error' | 'warn' | 'info'>;
  private executionUnsub?: () => void;

  constructor(private readonly deps: LifecycleDeps) {
    this.logger = deps.logger ?? console;
  }

  startExecutionListener(): void {
    if (this.executionUnsub) {
      return;
    }

    this.executionUnsub = this.deps.dispatcher.on<Record<string, unknown>>(
      CTraderPayloadType.ProtoOAExecutionEvent,
      (msg) => {
        const event = normalizeExecutionEvent(msg.payload);
        if (!event) {
          this.logger.warn('Received non-normalizable execution event', msg.payload);
          return;
        }

        void this.deps.stateManager.applyExecutionEvent(event);
      },
    );
  }

  stopExecutionListener(): void {
    this.executionUnsub?.();
    this.executionUnsub = undefined;
  }

  async placeMarketOrder(req: MarketOrderRequest): Promise<void> {
    const payload = {
      ctidTraderAccountId: req.accountId,
      symbolId: req.symbolId,
      orderType: 'MARKET',
      tradeSide: req.side,
      volume: req.volume,
      stopLoss: req.stopLoss,
      takeProfit: req.takeProfit,
      comment: req.comment,
      clientOrderId: req.clientOrderId,
    };

    await this.sendOrderPayload(req.accountId, 'placeMarketOrder', payload, req);
  }

  async placeLimitOrder(req: LimitOrderRequest): Promise<void> {
    const payload = {
      ctidTraderAccountId: req.accountId,
      symbolId: req.symbolId,
      orderType: 'LIMIT',
      tradeSide: req.side,
      volume: req.volume,
      limitPrice: req.limitPrice,
      expirationTimestamp: req.expiryTsMs,
      stopLoss: req.stopLoss,
      takeProfit: req.takeProfit,
      comment: req.comment,
      clientOrderId: req.clientOrderId,
    };

    await this.sendOrderPayload(req.accountId, 'placeLimitOrder', payload, req);
  }

  async placeStopOrder(req: StopOrderRequest): Promise<void> {
    const payload = {
      ctidTraderAccountId: req.accountId,
      symbolId: req.symbolId,
      orderType: 'STOP',
      tradeSide: req.side,
      volume: req.volume,
      stopPrice: req.stopPrice,
      expirationTimestamp: req.expiryTsMs,
      stopLoss: req.stopLoss,
      takeProfit: req.takeProfit,
      comment: req.comment,
      clientOrderId: req.clientOrderId,
    };

    await this.sendOrderPayload(req.accountId, 'placeStopOrder', payload, req);
  }

  async modifyPosition(req: ModifyPositionRequest): Promise<void> {
    const context: CTraderRequestContext = {
      accountId: req.accountId,
      requestName: 'modifyPosition',
      idempotencyKey: req.positionId,
    };

    await this.deps.dispatcher.sendAndWait(
      this.deps.transport,
      CTraderPayloadType.ProtoOAAmendPositionSLTPReq,
      {
        ctidTraderAccountId: req.accountId,
        positionId: req.positionId,
        stopLoss: req.stopLoss,
        takeProfit: req.takeProfit,
        trailingStopLoss: req.trailingStopLoss,
      },
      [CTraderPayloadType.ProtoOAExecutionEvent, CTraderPayloadType.ProtoOAErrorRes],
      context,
    );
  }

  async closePosition(req: ClosePositionRequest): Promise<void> {
    const context: CTraderRequestContext = {
      accountId: req.accountId,
      requestName: 'closePosition',
      idempotencyKey: req.positionId,
    };

    await this.deps.dispatcher.sendAndWait(
      this.deps.transport,
      CTraderPayloadType.ProtoOAClosePositionReq,
      {
        ctidTraderAccountId: req.accountId,
        positionId: req.positionId,
        volume: req.volume,
      },
      [CTraderPayloadType.ProtoOAExecutionEvent, CTraderPayloadType.ProtoOAErrorRes],
      context,
    );
  }

  private async sendOrderPayload(
    accountId: number,
    requestName: string,
    payload: Record<string, unknown>,
    orderReq: PlaceOrderRequest,
  ): Promise<void> {
    const context: CTraderRequestContext = {
      accountId,
      requestName,
      idempotencyKey: orderReq.clientOrderId,
    };

    const response = await this.deps.dispatcher.sendAndWait(
      this.deps.transport,
      CTraderPayloadType.ProtoOANewOrderReq,
      payload,
      [CTraderPayloadType.ProtoOAExecutionEvent, CTraderPayloadType.ProtoOAErrorRes],
      context,
    );

    if (response.payloadType === CTraderPayloadType.ProtoOAErrorRes) {
      const errPayload = response.payload as Record<string, unknown>;
      const event = buildRejectedOrderEvent({
        accountId: orderReq.accountId,
        orderId: String(orderReq.clientOrderId ?? response.clientMsgId ?? `${Date.now()}`),
        symbolId: orderReq.symbolId,
        side: orderReq.side,
        orderType: orderReq.type,
        requestedVolume: orderReq.volume,
        reason: String(errPayload.description ?? errPayload.errorCode ?? 'Order rejected by broker'),
        raw: errPayload,
      });

      await this.deps.stateManager.applyExecutionEvent(event);
      throw new CTraderProtocolError(`Order rejected: ${event.reason ?? 'unknown reason'}`);
    }
  }
}

function normalizeExecutionEvent(rawPayload: Record<string, unknown>): ExecutionEvent | null {
  const executionTypeRaw = String(rawPayload.executionType ?? rawPayload.eventType ?? '').toUpperCase();
  const eventType = mapExecutionType(executionTypeRaw);
  if (!eventType) {
    return null;
  }

  const orderRaw = asObject(rawPayload.order);
  const positionRaw = asObject(rawPayload.position);
  const dealRaw = asObject(rawPayload.deal);

  const accountId = toNumber(
    rawPayload.ctidTraderAccountId ?? orderRaw?.ctidTraderAccountId ?? positionRaw?.ctidTraderAccountId,
  );
  if (!accountId) {
    return null;
  }

  const orderType = mapOrderType(String(orderRaw?.orderType ?? rawPayload.orderType ?? ''));

  const event: ExecutionEvent = {
    executionType: eventType,
    accountId,
    orderId: toId(orderRaw?.orderId ?? rawPayload.orderId),
    positionId: toId(positionRaw?.positionId ?? rawPayload.positionId),
    symbolId: toNumber(orderRaw?.symbolId ?? positionRaw?.symbolId ?? rawPayload.symbolId),
    side: mapTradeSide(String(orderRaw?.tradeSide ?? positionRaw?.tradeSide ?? rawPayload.tradeSide ?? '')),
    orderType: orderType ?? undefined,
    requestedVolume: toNumber(orderRaw?.volume ?? rawPayload.volume),
    filledVolume: toNumber(dealRaw?.filledVolume ?? dealRaw?.volume ?? rawPayload.filledVolume),
    fillPrice: toNumber(dealRaw?.executionPrice ?? dealRaw?.price ?? rawPayload.executionPrice),
    stopLoss: toNumber(positionRaw?.stopLoss ?? orderRaw?.stopLoss ?? rawPayload.stopLoss),
    takeProfit: toNumber(positionRaw?.takeProfit ?? orderRaw?.takeProfit ?? rawPayload.takeProfit),
    reason: toOptionalString(rawPayload.reasonCode ?? rawPayload.description),
    tsIso: new Date(toNumber(rawPayload.timestamp) ?? Date.now()).toISOString(),
    raw: rawPayload,
  };

  return event;
}

function mapExecutionType(raw: string): ExecutionEventType | null {
  const value = raw.replace(/\s+/g, '_');
  if (value.includes('ACCEPT')) return ExecutionEventType.ORDER_ACCEPTED;
  if (value.includes('REJECT')) return ExecutionEventType.ORDER_REJECTED;
  if (value.includes('PARTIAL')) return ExecutionEventType.ORDER_PARTIALLY_FILLED;
  if (value.includes('FILL')) return ExecutionEventType.ORDER_FILLED;
  if (value.includes('CANCEL')) return ExecutionEventType.ORDER_CANCELED;
  if (value.includes('POSITION_MOD')) return ExecutionEventType.POSITION_MODIFIED;
  if (value.includes('POSITION_CLOSE') || value.includes('CLOSE')) return ExecutionEventType.POSITION_CLOSED;
  return null;
}

function mapOrderType(raw: string): CTraderOrderType | null {
  const value = raw.toUpperCase();
  if (value.includes('MARKET')) return CTraderOrderType.MARKET;
  if (value.includes('LIMIT')) return CTraderOrderType.LIMIT;
  if (value.includes('STOP')) return CTraderOrderType.STOP;
  return null;
}

function mapTradeSide(raw: string): 'BUY' | 'SELL' | undefined {
  const value = raw.toUpperCase();
  if (value.includes('BUY')) return 'BUY';
  if (value.includes('SELL')) return 'SELL';
  return undefined;
}

function toId(value: unknown): string | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }
  return String(value);
}

function toNumber(value: unknown): number | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }

  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function toOptionalString(value: unknown): string | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }
  return String(value);
}

function asObject(value: unknown): Record<string, unknown> | undefined {
  if (typeof value === 'object' && value !== null) {
    return value as Record<string, unknown>;
  }
  return undefined;
}
