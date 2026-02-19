import protobuf from 'protobufjs/minimal';
import { CTraderSocketClient, CTraderSocketClientOptions } from './connection';
import { CTraderMessageDispatcher, CTraderProtobufCodec } from './protocol';
import { CTraderLifecycleService } from './lifecycle';
import { CTraderReconciliationService } from './reconciliation';
import { CTraderLocalStateManager } from './stateManager';
import {
  ClosePositionRequest,
  CTraderOrderType,
  CTraderPayloadType,
  LimitOrderRequest,
  MarketOrderRequest,
  ModifyPositionRequest,
  ReconcileSnapshot,
  StopOrderRequest,
  UiStateSink,
  DbStateSink,
} from './types';
import { CTraderConnectionError, CTraderRateLimitError } from './errors';

interface IntegrationDeps {
  socketOptions: CTraderSocketClientOptions;
  uiSink: UiStateSink;
  dbSink: DbStateSink;
  logger?: Pick<Console, 'error' | 'warn' | 'info'>;
}

export class CTraderIntegrationModule {
  private readonly codec = new CTraderProtobufCodec();
  private readonly dispatcher = new CTraderMessageDispatcher(this.codec);
  private readonly socket: CTraderSocketClient;
  private readonly stateManager: CTraderLocalStateManager;
  private readonly lifecycle: CTraderLifecycleService;
  private readonly reconciliation: CTraderReconciliationService;
  private readonly logger: Pick<Console, 'error' | 'warn' | 'info'>;

  constructor(deps: IntegrationDeps) {
    this.logger = deps.logger ?? console;
    this.socket = new CTraderSocketClient(deps.socketOptions);
    this.stateManager = new CTraderLocalStateManager({
      uiSink: deps.uiSink,
      dbSink: deps.dbSink,
      logger: this.logger,
    });

    this.lifecycle = new CTraderLifecycleService({
      dispatcher: this.dispatcher,
      transport: this.socket,
      stateManager: this.stateManager,
      logger: this.logger,
    });

    this.reconciliation = new CTraderReconciliationService({
      dispatcher: this.dispatcher,
      transport: this.socket,
      stateManager: this.stateManager,
      logger: this.logger,
    });

    this.dispatcher.attachTransport(this.socket);
    this.socket.onConnection((connected) => {
      if (connected) {
        this.logger.info('cTrader socket connected');
      } else {
        this.logger.warn('cTrader socket disconnected');
      }
    });

    this.socket.onError((error) => {
      this.logger.error('cTrader socket error', error);
      if (error instanceof CTraderRateLimitError) {
        this.logger.warn(`Rate limited, retryAfterMs=${error.retryAfterMs}`);
      }
    });
  }

  registerSchema(payloadType: CTraderPayloadType, schema: protobuf.Type): void {
    this.codec.registerSchema(payloadType, schema);
  }

  async start(accountId: number): Promise<ReconcileSnapshot> {
    await this.socket.connect();
    this.lifecycle.startExecutionListener();

    const snapshot = await this.reconciliation.reconcileAccount(accountId, 'startup');

    this.socket.onConnection((connected) => {
      if (connected) {
        void this.reconciliation.reconcileAccount(accountId, 'reconnect').catch((error) => {
          this.logger.error('Reconcile on reconnect failed', error);
        });
      }
    });

    return snapshot;
  }

  async stop(): Promise<void> {
    this.lifecycle.stopExecutionListener();
    this.dispatcher.detachTransport();
    await this.socket.disconnect();
  }

  async placeMarketOrder(req: Omit<MarketOrderRequest, 'type'>): Promise<void> {
    await this.lifecycle.placeMarketOrder({ ...req, type: CTraderOrderType.MARKET });
  }

  async placeLimitOrder(req: Omit<LimitOrderRequest, 'type'>): Promise<void> {
    await this.lifecycle.placeLimitOrder({ ...req, type: CTraderOrderType.LIMIT });
  }

  async placeStopOrder(req: Omit<StopOrderRequest, 'type'>): Promise<void> {
    await this.lifecycle.placeStopOrder({ ...req, type: CTraderOrderType.STOP });
  }

  async modifyPosition(req: ModifyPositionRequest): Promise<void> {
    await this.lifecycle.modifyPosition(req);
  }

  async closePosition(req: ClosePositionRequest): Promise<void> {
    await this.lifecycle.closePosition(req);
  }

  async forceReconcile(accountId: number): Promise<ReconcileSnapshot> {
    if (!this.socket.isConnected()) {
      throw new CTraderConnectionError('Cannot reconcile while socket is disconnected');
    }

    return this.reconciliation.reconcileAccount(accountId, 'manual');
  }

  getStateSnapshot() {
    return this.stateManager.snapshot();
  }
}
