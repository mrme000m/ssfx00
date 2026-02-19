// Backend Account schema
export interface Account {
  id: number;
  type: string; // 'ctrader' | 'mt4' | 'mt5'
  label: string;
  is_active: boolean;
  balance?: number | null;
  equity?: number | null;
  margin?: number | null;
  free_margin?: number | null;
  leverage?: number | null;
  currency?: string | null;
  created_at: string;
}

// Broker Sync Types
export interface BrokerAccountInfo {
  id: number;
  account_id: number;
  balance: number;
  equity: number;
  margin: number;
  free_margin: number;
  margin_level: number;
  leverage: number;
  currency: string;
  last_synced_at: string;
}

export interface SymbolInfo {
  id: number;
  account_id: number;
  symbol: string;
  description: string | null;
  digits: number;
  pip_size: number;
  pip_position: number;
  contract_size: number;
  min_volume: number;
  max_volume: number;
  volume_step: number;
  base_currency: string | null;
  quote_currency: string | null;
  leverage: number | null;
  swap_long: number | null;
  swap_short: number | null;
  commission_per_lot: number | null;
  last_synced_at: string;
}

export interface BrokerSyncResult {
  symbols_synced: number;
  account_info_updated: boolean;
  timestamp: string;
}

export type ActiveView =
  | 'dashboard'
  | 'accounts'
  | 'add-account'
  | 'channels'
  | 'broker'
  | 'signals'
  | 'trades'
  | 'logs'
  | 'settings';

// ────────────────────────────────────────────────────────────────────
// WebSocket Event Types
// ────────────────────────────────────────────────────────────────────

export enum WebSocketEventType {
  SIGNAL_RECEIVED = 'signal_received',
  SIGNAL_PARSED = 'signal_parsed',
  SIGNAL_UPDATED = 'signal_updated',
  TRADE_OPENED = 'trade_opened',
  TRADE_CLOSED = 'trade_closed',
  TRADE_MODIFIED = 'trade_modified',
  ACCOUNT_UPDATE = 'account_update',
  ERROR = 'error',
  POSITIONS_RECONCILED = 'positions_reconciled',
  PRICE_UPDATE = 'price_update',
  RISK_UPDATE = 'risk_update',
  CONNECTION_STATUS = 'connection_status',
  POSITION_UPDATED = 'position_updated',
}

// ────────────────────────────────────────────────────────────────────
// Execution API Types (Phase 5+ - Direct Broker Execution)
// ────────────────────────────────────────────────────────────────────

export interface ExecutionOrderRequest {
  symbol: string;
  direction: 'BUY' | 'SELL';
  volume: number;
  order_type?: 'MARKET' | 'LIMIT' | 'STOP' | 'STOP_LIMIT';
  entry_price?: number;
  stop_loss?: number;
  take_profit?: number;
  comment?: string;
  time_in_force?: string;
  expiration?: string; // ISO datetime
  advanced_options?: Record<string, any>;
}

export interface ExecutionOrderModifyRequest {
  limit_price?: number;
  stop_price?: number;
  stop_loss?: number;
  take_profit?: number;
  time_in_force?: string;
  expiration?: string; // ISO datetime
  advanced_options?: Record<string, any>;
}

export interface ExecutionPositionCloseRequest {
  volume?: number; // undefined = full close
}

// ────────────────────────────────────────────────────────────────────
// Positions API Types (Phase 5+ - Position Management)
// ────────────────────────────────────────────────────────────────────

export interface Position {
  id: number | string;
  symbol: string;
  side: 'BUY' | 'SELL';
  volume: number;
  entry_price: number;
  current_price: number;
  swap: number;
  commission: number;
  net_profit: number;
  stop_loss?: number;
  take_profit?: number;
  comment?: string;
  label?: string;
  open_timestamp?: number;
  open_datetime?: string;
}

export interface PositionsResponse {
  account_id: number;
  account_label: string;
  broker_type: string;
  positions: Position[];
  count: number;
}

export interface AccountInfo {
  balance: number;
  equity: number;
  margin: number;
  free_margin: number;
  margin_level: number;
  leverage: number;
  currency: string;
  timestamp?: string;
}

export interface ReconciliationResponse {
  account_id: number;
  positions: Position[];
  account_info: AccountInfo;
}

// ────────────────────────────────────────────────────────────────────
// Prices API Types (Phase 5+ - Price Data for Charts)
// ────────────────────────────────────────────────────────────────────

export interface PriceQuote {
  symbol: string;
  bid?: number;
  ask?: number;
  last?: number;
  spread?: number;
  account_id: number;
  account_db_id: number;
  timestamp: string;
  error?: string;
}

export interface Candle {
  time: string; // ISO datetime
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface HistoricalPriceResponse {
  symbol: string;
  timeframe: string;
  count: number;
  data: Candle[];
  synthetic: boolean;
}

export interface CurrentPriceResponse {
  symbol: string;
  bid: number;
  ask: number;
  timestamp: string;
  synthetic: boolean;
}

// ────────────────────────────────────────────────────────────────────
// Brokers API Types (Phase 5+ - Broker Configuration)
// ────────────────────────────────────────────────────────────────────

export interface BrokerConfigValidation {
  configured: boolean;
  valid: boolean;
  error?: string;
  details?: Record<string, any>;
}

export interface BrokerConfigStatus {
  ctrader?: BrokerConfigValidation;
  metaapi?: BrokerConfigValidation;
}

export interface AutoConfigureResponse {
  success: boolean;
  results: Record<string, { configured: boolean; error?: string }>;
}

// ────────────────────────────────────────────────────────────────────
// Settings API Types (Phase 6+ - System Settings & Notifications)
// ────────────────────────────────────────────────────────────────────

export interface GeneralSettings {
  auto_parse_signals: boolean;
  auto_execute_signals: boolean;
  enable_sound_notifications: boolean;
  dashboard_refresh_rate: number;
  timezone: string;
}

export interface RiskSettings {
  max_risk_percent: number;
  max_daily_drawdown_percent: number;
  max_concurrent_trades: number;
  default_lot_multiplier: number;
}

export interface NotificationPreferences {
  notify_signal_received: boolean;
  notify_signal_parsed: boolean;
  notify_trade_opened: boolean;
  notify_trade_closed: boolean;
  notify_trade_modified: boolean;
  notify_execution_error: boolean;
  notify_system_alert: boolean;
  notify_daily_summary: boolean;
}

export interface NotificationConfig {
  telegram_bot_enabled: boolean;
  telegram_bot_token_set: boolean;
  telegram_user_id_set: boolean;
  discord_enabled: boolean;
  discord_webhook_set: boolean;
}

export interface SettingsResponse {
  general: GeneralSettings;
  risk: RiskSettings;
  notifications: NotificationPreferences;
  notification_config: NotificationConfig;
}

export interface SystemStatusResponse {
  status: 'ok' | 'degraded' | 'error';
  version: string;
  uptime_seconds?: number;
  database: {
    type: string;
    status: string;
    info?: Record<string, any>;
  };
  telegram: {
    connected: boolean;
    status: string;
    api_configured: boolean;
    session_available: boolean;
  };
  ctrader: {
    connected: boolean;
    status: string;
    accounts: number;
  };
  metaapi: {
    connected: boolean;
    status: string;
    accounts: number;
  };
  gemini: {
    configured: boolean;
    status: string;
  };
  notifications: {
    enabled: boolean;
    telegram: {
      configured: boolean;
      bot_token_set: boolean;
      user_id_set: boolean;
    };
    discord: {
      configured: boolean;
      webhook_set: boolean;
    };
    preferences: Record<string, boolean>;
  };
  ws_clients: number;
}
