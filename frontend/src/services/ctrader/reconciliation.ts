import { CTraderMessageDispatcher, DispatchTransport } from './protocol';
import {
  CTraderOrderStatus,
  CTraderOrderType,
  CTraderPayloadType,
  CTraderPositionStatus,
  OrderState,
  PositionState,
  ReconcileSnapshot,
} from './types';
import { CTraderLocalStateManager } from './stateManager';
import { CTraderProtocolError } from './errors';

interface ReconciliationDeps {
  dispatcher: CTraderMessageDispatcher;
  transport: DispatchTransport;
  stateManager: CTraderLocalStateManager;
  logger?: Pick<Console, 'error' | 'warn' | 'info'>;
}

export class CTraderReconciliationService {
  private readonly logger: Pick<Console, 'error' | 'warn' | 'info'>;

  constructor(private readonly deps: ReconciliationDeps) {
    this.logger = deps.logger ?? console;
  }

  async reconcileAccount(accountId: number, reason: 'startup' | 'reconnect' | 'manual'): Promise<ReconcileSnapshot> {
    const response = await this.deps.dispatcher.sendAndWait(
      this.deps.transport,
      CTraderPayloadType.ProtoOAReconcileReq,
      {
        ctidTraderAccountId: accountId,
        reconcileMode: 'FULL',
        reason,
      },
      [CTraderPayloadType.ProtoOAReconcileRes, CTraderPayloadType.ProtoOAErrorRes],
      {
        accountId,
        requestName: `reconcile:${reason}`,
      },
      20000,
    );

    if (response.payloadType === CTraderPayloadType.ProtoOAErrorRes) {
      const errorPayload = response.payload as Record<string, unknown>;
      throw new CTraderProtocolError(
        `Reconcile failed: ${String(errorPayload.description ?? errorPayload.errorCode ?? 'unknown error')}`,
      );
    }

    const snapshot = this.toSnapshot(accountId, response.payload as Record<string, unknown>);
    await this.deps.stateManager.applyReconcileSnapshot(snapshot);

    this.logger.info(`Reconciled account ${accountId} (${reason}) with ${snapshot.orders.length} orders and ${snapshot.positions.length} positions`);
    return snapshot;
  }

  private toSnapshot(accountId: number, payload: Record<string, unknown>): ReconcileSnapshot {
    const ordersRaw = Array.isArray(payload.orders) ? payload.orders : [];
    const positionsRaw = Array.isArray(payload.positions) ? payload.positions : [];

    const nowIso = new Date().toISOString();
    const orders: OrderState[] = ordersRaw
      .map((order) => normalizeOrder(order, accountId, nowIso))
      .filter((item): item is OrderState => item !== null);

    const positions: PositionState[] = positionsRaw
      .map((position) => normalizePosition(position, accountId, nowIso))
      .filter((item): item is PositionState => item !== null);

    return {
      accountId,
      orders,
      positions,
      sourceTsIso: nowIso,
    };
  }
}

function normalizeOrder(
  value: unknown,
  accountId: number,
  nowIso: string,
): OrderState | null {
  if (typeof value !== 'object' || value === null) {
    return null;
  }

  const order = value as Record<string, unknown>;
  const idRaw = order.orderId ?? order.id;
  if (idRaw === null || idRaw === undefined) {
    return null;
  }

  const side = String(order.tradeSide ?? order.side ?? '').toUpperCase();
  const type = String(order.orderType ?? order.type ?? '').toUpperCase();
  const status = String(order.orderStatus ?? order.status ?? '').toUpperCase();

  return {
    id: String(idRaw),
    accountId,
    symbolId: Number(order.symbolId ?? 0),
    status: status.includes('REJECT')
      ? CTraderOrderStatus.REJECTED
      : status.includes('FILL')
        ? CTraderOrderStatus.FILLED
        : status.includes('PARTIAL')
          ? CTraderOrderStatus.PARTIALLY_FILLED
          : status.includes('CANCEL')
            ? CTraderOrderStatus.CANCELED
            : status.includes('ACCEPT')
              ? CTraderOrderStatus.ACCEPTED
              : CTraderOrderStatus.PENDING,
    type: type.includes('LIMIT')
      ? CTraderOrderType.LIMIT
      : type.includes('STOP')
        ? CTraderOrderType.STOP
        : CTraderOrderType.MARKET,
    side: side.includes('SELL') ? 'SELL' : 'BUY',
    requestedVolume: Number(order.volume ?? order.requestedVolume ?? 0),
    filledVolume: Number(order.executedVolume ?? order.filledVolume ?? 0),
    rejectedReason: order.description ? String(order.description) : undefined,
    requestedAt: nowIso,
    updatedAt: nowIso,
  };
}

function normalizePosition(
  value: unknown,
  accountId: number,
  nowIso: string,
): PositionState | null {
  if (typeof value !== 'object' || value === null) {
    return null;
  }

  const position = value as Record<string, unknown>;
  const idRaw = position.positionId ?? position.id;
  if (idRaw === null || idRaw === undefined) {
    return null;
  }

  const side = String(position.tradeSide ?? position.side ?? '').toUpperCase();
  const status = String(position.positionStatus ?? position.status ?? '').toUpperCase();

  return {
    id: String(idRaw),
    accountId,
    symbolId: Number(position.symbolId ?? 0),
    side: side.includes('SELL') ? 'SELL' : 'BUY',
    status: status.includes('CLOSE')
      ? CTraderPositionStatus.CLOSED
      : status.includes('PARTIAL')
        ? CTraderPositionStatus.PARTIALLY_CLOSED
        : CTraderPositionStatus.OPEN,
    volume: Number(position.volume ?? 0),
    entryPrice: toOptionalNumber(position.entryPrice),
    stopLoss: toOptionalNumber(position.stopLoss),
    takeProfit: toOptionalNumber(position.takeProfit),
    openedAt: nowIso,
    updatedAt: nowIso,
  };
}

function toOptionalNumber(value: unknown): number | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}
