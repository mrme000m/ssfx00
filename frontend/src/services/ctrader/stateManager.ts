import {
  CTraderOrderStatus,
  CTraderOrderType,
  CTraderPositionStatus,
  ExecutionEvent,
  ExecutionEventType,
  LocalStateSnapshot,
  OrderState,
  PositionState,
  ReconcileSnapshot,
  UiStateSink,
  DbStateSink,
} from './types';

interface StateManagerDeps {
  uiSink: UiStateSink;
  dbSink: DbStateSink;
  logger?: Pick<Console, 'error' | 'warn' | 'info'>;
}

export class CTraderLocalStateManager {
  private readonly orders = new Map<string, OrderState>();
  private readonly positions = new Map<string, PositionState>();
  private updatedAtIso = new Date().toISOString();
  private readonly logger: Pick<Console, 'error' | 'warn' | 'info'>;

  constructor(private readonly deps: StateManagerDeps) {
    this.logger = deps.logger ?? console;
  }

  snapshot(): LocalStateSnapshot {
    return {
      orders: Object.fromEntries(this.orders.entries()),
      positions: Object.fromEntries(this.positions.entries()),
      updatedAt: this.updatedAtIso,
    };
  }

  async applyExecutionEvent(event: ExecutionEvent): Promise<void> {
    this.deps.uiSink.onExecutionEvent(event);
    await this.safeDbOp(() => this.deps.dbSink.appendExecutionEvent(event), 'appendExecutionEvent');

    switch (event.executionType) {
      case ExecutionEventType.ORDER_ACCEPTED:
        await this.upsertOrderFromExecution(event, CTraderOrderStatus.ACCEPTED);
        return;
      case ExecutionEventType.ORDER_REJECTED:
        await this.upsertOrderFromExecution(event, CTraderOrderStatus.REJECTED);
        return;
      case ExecutionEventType.ORDER_PARTIALLY_FILLED:
        await this.upsertOrderFromExecution(event, CTraderOrderStatus.PARTIALLY_FILLED);
        await this.upsertPositionFromExecution(event, CTraderPositionStatus.OPEN);
        return;
      case ExecutionEventType.ORDER_FILLED:
        await this.upsertOrderFromExecution(event, CTraderOrderStatus.FILLED);
        await this.upsertPositionFromExecution(event, CTraderPositionStatus.OPEN);
        return;
      case ExecutionEventType.ORDER_CANCELED:
        if (event.orderId) {
          this.orders.delete(event.orderId);
          this.deps.uiSink.onOrderRemoved(event.orderId);
          await this.safeDbOp(() => this.deps.dbSink.removeOrder(event.orderId!), 'removeOrder');
          this.touch();
        }
        return;
      case ExecutionEventType.POSITION_MODIFIED:
        await this.upsertPositionFromExecution(event, CTraderPositionStatus.OPEN);
        return;
      case ExecutionEventType.POSITION_CLOSED:
        if (event.positionId) {
          this.positions.delete(event.positionId);
          this.deps.uiSink.onPositionRemoved(event.positionId);
          await this.safeDbOp(() => this.deps.dbSink.removePosition(event.positionId!), 'removePosition');
          this.touch();
        }
        return;
      default:
        this.logger.warn('Unhandled execution event type', event.executionType);
    }
  }

  async applyReconcileSnapshot(snapshot: ReconcileSnapshot): Promise<void> {
    this.orders.clear();
    this.positions.clear();

    snapshot.orders.forEach((order) => {
      this.orders.set(order.id, order);
      this.deps.uiSink.onOrderUpsert(order);
    });

    snapshot.positions.forEach((position) => {
      this.positions.set(position.id, position);
      this.deps.uiSink.onPositionUpsert(position);
    });

    this.touch();
    this.deps.uiSink.onReconciled(snapshot);
    await this.safeDbOp(() => this.deps.dbSink.applyReconcileSnapshot(snapshot), 'applyReconcileSnapshot');
  }

  private async upsertOrderFromExecution(event: ExecutionEvent, status: CTraderOrderStatus): Promise<void> {
    if (!event.orderId || !event.accountId || !event.symbolId || !event.side || !event.orderType || !event.requestedVolume) {
      this.logger.warn('Skipping incomplete order execution event', event);
      return;
    }

    const existing = this.orders.get(event.orderId);
    const now = event.tsIso;

    const nextOrder: OrderState = {
      id: event.orderId,
      accountId: event.accountId,
      symbolId: event.symbolId,
      status,
      type: event.orderType,
      side: event.side,
      requestedVolume: event.requestedVolume,
      filledVolume: event.filledVolume ?? existing?.filledVolume ?? 0,
      rejectedReason: event.reason,
      requestedAt: existing?.requestedAt ?? now,
      updatedAt: now,
    };

    this.orders.set(nextOrder.id, nextOrder);
    this.touch();
    this.deps.uiSink.onOrderUpsert(nextOrder);
    await this.safeDbOp(() => this.deps.dbSink.upsertOrder(nextOrder), 'upsertOrder');
  }

  private async upsertPositionFromExecution(
    event: ExecutionEvent,
    status: CTraderPositionStatus,
  ): Promise<void> {
    if (!event.positionId || !event.accountId || !event.symbolId || !event.side) {
      return;
    }

    const existing = this.positions.get(event.positionId);
    const nextPosition: PositionState = {
      id: event.positionId,
      accountId: event.accountId,
      symbolId: event.symbolId,
      side: event.side,
      status,
      volume: event.filledVolume ?? existing?.volume ?? 0,
      entryPrice: event.fillPrice ?? existing?.entryPrice,
      stopLoss: event.stopLoss ?? existing?.stopLoss,
      takeProfit: event.takeProfit ?? existing?.takeProfit,
      openedAt: existing?.openedAt ?? event.tsIso,
      updatedAt: event.tsIso,
    };

    this.positions.set(nextPosition.id, nextPosition);
    this.touch();
    this.deps.uiSink.onPositionUpsert(nextPosition);
    await this.safeDbOp(() => this.deps.dbSink.upsertPosition(nextPosition), 'upsertPosition');
  }

  private touch(): void {
    this.updatedAtIso = new Date().toISOString();
  }

  private async safeDbOp(op: () => Promise<void>, name: string): Promise<void> {
    try {
      await op();
    } catch (error) {
      this.logger.error(`DB sink failed at ${name}`, error);
    }
  }
}

export function buildRejectedOrderEvent(input: {
  accountId: number;
  orderId: string;
  symbolId: number;
  side: 'BUY' | 'SELL';
  orderType: CTraderOrderType;
  requestedVolume: number;
  reason: string;
  raw: unknown;
}): ExecutionEvent {
  const tsIso = new Date().toISOString();
  return {
    executionType: ExecutionEventType.ORDER_REJECTED,
    accountId: input.accountId,
    orderId: input.orderId,
    symbolId: input.symbolId,
    side: input.side,
    orderType: input.orderType,
    requestedVolume: input.requestedVolume,
    reason: input.reason,
    tsIso,
    raw: input.raw,
  };
}
