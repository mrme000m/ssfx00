import { useEffect, useMemo, useState } from 'react';
import apiClient from '../services/api';
import { Account } from '../types';
import { useWebSocket } from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';

interface SignalLike {
  id: number;
  parsed_json?: any;
  channel_name?: string;
}

interface RoutedTradePreview {
  account_id: number;
  account_label: string;
  broker_type: string;
  symbol: string;
  direction: string;
  order_type: string;
  volume: number;
  entry_price: number | null;
  sl: number | null;
  tp1: number | null;
  tp2: number | null;
  tp3: number | null;
  executor_connected: boolean;
  can_execute: boolean;
  reason?: string | null;
}

interface ExecutionPreviewResponse {
  signal_id: number;
  channel_name?: string;
  trades: RoutedTradePreview[];
  total_trades: number;
  warning?: string;
  risk_checks?: {
    duplicate_window?: { blocked: boolean; window_min: number; message: string };
    max_concurrent?: { blocked: boolean; open_count: number; limit: number; symbol: string; message: string };
    drawdown_gate?: { blocked: boolean; limit_percent: number; message: string };
    would_block?: boolean;
  };
}

export interface TradeExecutionDraft {
  accountId?: number;
  overrides: {
    symbol: string;
    direction: 'BUY' | 'SELL';
    order_type: 'MARKET' | 'LIMIT' | 'STOP';
    entry: number | null;
    sl: number | null;
    tp1: number | null;
    tp2: number | null;
    tp3: number | null;
    volume: number | null;
  };
}

interface TradeConfirmationModalProps {
  isOpen: boolean;
  signal: SignalLike | null;
  accounts: Account[];
  isSubmitting?: boolean;
  error?: string | null;
  onConfirm: (draft: TradeExecutionDraft) => void;
  onCancel: () => void;
}

function toNumberOrNull(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export default function TradeConfirmationModal({
  isOpen,
  signal,
  accounts,
  isSubmitting = false,
  error = null,
  onConfirm,
  onCancel,
}: TradeConfirmationModalProps) {
  const initial = useMemo(() => {
    const parsed = signal?.parsed_json ?? {};
    const directionRaw = String(parsed.direction ?? 'BUY').toUpperCase();
    const orderTypeRaw = String(parsed.order_type ?? (parsed.entry ? 'LIMIT' : 'MARKET')).toUpperCase();

    return {
      accountId: undefined as number | undefined,
      symbol: String(parsed.symbol ?? '').toUpperCase(),
      direction: (directionRaw === 'SELL' ? 'SELL' : 'BUY') as 'BUY' | 'SELL',
      order_type: (orderTypeRaw === 'STOP' ? 'STOP' : orderTypeRaw === 'LIMIT' ? 'LIMIT' : 'MARKET') as
        | 'MARKET'
        | 'LIMIT'
        | 'STOP',
      entry: parsed.entry ?? null,
      sl: parsed.sl ?? parsed.stop_loss ?? null,
      tp1: parsed.tp1 ?? parsed.take_profit ?? null,
      tp2: parsed.tp2 ?? null,
      tp3: parsed.tp3 ?? null,
      volume: null,
    };
  }, [signal]);

  const [accountId, setAccountId] = useState<number | undefined>(undefined);
  const [symbol, setSymbol] = useState('');
  const [direction, setDirection] = useState<'BUY' | 'SELL'>('BUY');
  const [orderType, setOrderType] = useState<'MARKET' | 'LIMIT' | 'STOP'>('MARKET');
  const [entry, setEntry] = useState('');
  const [sl, setSl] = useState('');
  const [tp1, setTp1] = useState('');
  const [tp2, setTp2] = useState('');
  const [tp3, setTp3] = useState('');
  const [volume, setVolume] = useState('');
  const [preview, setPreview] = useState<ExecutionPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [symbolDiagnostics, setSymbolDiagnostics] = useState<any | null>(null);
  const [symbolDiagnosticsLoading, setSymbolDiagnosticsLoading] = useState(false);
  const [symbolDiagnosticsError, setSymbolDiagnosticsError] = useState<string | null>(null);
  const [livePrice, setLivePrice] = useState<number | null>(null);
  const [livePriceSource, setLivePriceSource] = useState<string | null>(null);
  const [liveBid, setLiveBid] = useState<number | null>(null);
  const [liveAsk, setLiveAsk] = useState<number | null>(null);
  const [showJson, setShowJson] = useState(false);
  const [allowInvalidStops, setAllowInvalidStops] = useState(false);
  const { lastMessage } = useWebSocket();

  useEffect(() => {
    if (!isOpen) return;
    setAccountId(initial.accountId);
    setSymbol(initial.symbol);
    setDirection(initial.direction);
    setOrderType(initial.order_type);
    setEntry(initial.entry == null ? '' : String(initial.entry));
    setSl(initial.sl == null ? '' : String(initial.sl));
    setTp1(initial.tp1 == null ? '' : String(initial.tp1));
    setTp2(initial.tp2 == null ? '' : String(initial.tp2));
    setTp3(initial.tp3 == null ? '' : String(initial.tp3));
    setVolume(initial.volume == null ? '' : String(initial.volume));
  }, [initial, isOpen]);

  useEffect(() => {
    if (!isOpen || !signal) {
      setPreview(null);
      setPreviewError(null);
      setPreviewLoading(false);
      return;
    }

    const loadPreview = async () => {
      setPreviewLoading(true);
      setPreviewError(null);
      try {
        const previewTraceId = `ui-preview-${signal.id}-${Date.now()}`;
        const token = localStorage.getItem('auth_token');
        const viteEnv = (import.meta as ImportMeta & { env?: Record<string, string> }).env;
        const baseUrl = viteEnv?.VITE_API_BASE_URL || 'http://localhost:8000';
        
        const payload = {
          account_id: accountId,
          overrides: {
            symbol: symbol.trim().toUpperCase(),
            direction,
            order_type: orderType,
            entry: toNumberOrNull(entry),
            sl: toNumberOrNull(sl),
            tp1: toNumberOrNull(tp1),
            tp2: toNumberOrNull(tp2),
            tp3: toNumberOrNull(tp3),
            volume: toNumberOrNull(volume),
          },
        };

        console.info('[TRADE_EXEC_UI] preview:start', {
          previewTraceId,
          signalId: signal.id,
          payload,
        });

        const response = await apiClient.post<ExecutionPreviewResponse>(
          `/signals/${signal.id}/preview`,
          payload,
        );

        if (!response.success) {
          console.error('[TRADE_EXEC_UI] preview:error-response', {
            previewTraceId,
            signalId: signal.id,
            status: response.status,
            data: response,
          });
          setPreviewError(response.error || 'Failed to load execution preview');
          setPreview(null);
          return;
        }

        const data = response.data;
        console.info('[TRADE_EXEC_UI] preview:success', {
          previewTraceId,
          signalId: signal.id,
          totalTrades: data?.total_trades,
          warning: data?.warning,
          riskChecks: data?.risk_checks,
        });
        setPreview(data);
      } catch (error) {
        console.error('[TRADE_EXEC_UI] preview:exception', {
          signalId: signal.id,
          error: error instanceof Error ? error.message : String(error),
        });
        setPreview(null);
        setPreviewError(error instanceof Error ? error.message : 'Failed to load execution preview');
      } finally {
        setPreviewLoading(false);
      }
    };

    // Debounce preview updates to avoid spamming the backend
    const timeout = setTimeout(() => {
      void loadPreview();
    }, 400);

    return () => clearTimeout(timeout);
  }, [isOpen, signal, accountId, symbol, direction, orderType, entry, sl, tp1, tp2, tp3, volume]);

  useEffect(() => {
    if (!isOpen || !symbol.trim()) {
      setSymbolDiagnostics(null);
      setSymbolDiagnosticsError(null);
      setSymbolDiagnosticsLoading(false);
      setLivePrice(null);
      setLivePriceSource(null);
      return;
    }

    const targetAccountId = accountId ?? preview?.trades?.[0]?.account_id;
    if (!targetAccountId) {
      setSymbolDiagnostics(null);
      setSymbolDiagnosticsError(null);
      setSymbolDiagnosticsLoading(false);
      return;
    }

    const loadDiagnostics = async () => {
      setSymbolDiagnosticsLoading(true);
      setSymbolDiagnosticsError(null);
      try {
        const response = await apiClient.get<any>(
          `/execution/${targetAccountId}/symbols/${symbol.trim().toUpperCase()}/diagnostics`
        );
        if (!response.success) {
          setSymbolDiagnosticsError(response.error || 'Failed to load symbol constraints');
          setSymbolDiagnostics(null);
          return;
        }
        setSymbolDiagnostics(response.data || null);
      } catch (error) {
        setSymbolDiagnostics(null);
        setSymbolDiagnosticsError(error instanceof Error ? error.message : 'Failed to load symbol constraints');
      } finally {
        setSymbolDiagnosticsLoading(false);
      }
    };

    void loadDiagnostics();
  }, [isOpen, symbol, accountId, preview?.trades]);

  useEffect(() => {
    if (!isOpen || !symbol.trim()) return;
    if (!lastMessage || lastMessage.type !== WebSocketEventType.PRICE_UPDATE) return;

    const data = lastMessage.data || {};
    const msgSymbol = String(data.symbol || '').toUpperCase();
    if (msgSymbol !== symbol.trim().toUpperCase()) return;

    const bid = typeof data.bid === 'number' ? data.bid : null;
    const ask = typeof data.ask === 'number' ? data.ask : null;
    const mid = typeof data.mid === 'number' ? data.mid : null;
    const price = mid ?? (bid != null && ask != null ? (bid + ask) / 2 : bid ?? ask);

    if (bid != null) setLiveBid(bid);
    if (ask != null) setLiveAsk(ask);
    if (price != null) {
      setLivePrice(price);
      setLivePriceSource('ws');
    }
  }, [lastMessage, isOpen, symbol]);

  if (!isOpen) {
    return null;
  }

  if (!signal) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
        <div className="w-full max-w-xl bg-gray-900 border border-gray-700 rounded-2xl p-5 space-y-4">
          <div>
            <h3 className="text-lg font-semibold text-white">Confirm Trade Execution</h3>
            <p className="text-sm text-gray-400 mt-1">Selected signal is no longer available in the current list.</p>
          </div>
          <div className="flex items-center justify-end gap-2">
            <button
              onClick={onCancel}
              className="px-4 py-2 rounded-lg text-sm bg-gray-800 text-gray-300 hover:bg-gray-700"
            >
              Close
            </button>
          </div>
        </div>
      </div>
    );
  }

  const submit = () => {
    const noRoutedTradesWithoutTarget = !accountId && !!preview && preview.total_trades === 0;
    const selectedAccountBlocked =
      !!accountId &&
      !!preview &&
      !preview.trades.some((trade) => trade.account_id === accountId && trade.can_execute);

    if (noRoutedTradesWithoutTarget || selectedAccountBlocked) {
      return;
    }

    onConfirm({
      accountId,
      overrides: {
        symbol: symbol.trim().toUpperCase(),
        direction,
        order_type: orderType,
        entry: toNumberOrNull(entry),
        sl: toNumberOrNull(sl),
        tp1: toNumberOrNull(tp1),
        tp2: toNumberOrNull(tp2),
        tp3: toNumberOrNull(tp3),
        volume: toNumberOrNull(volume),
      },
    });
  };

  const noRoutedTradesWithoutTarget = !accountId && !!preview && preview.total_trades === 0;
  const selectedAccountBlocked =
    !!accountId &&
    !!preview &&
    !preview.trades.some((trade) => trade.account_id === accountId && trade.can_execute);
  const blockedByRoutingOrExecutor = noRoutedTradesWithoutTarget || selectedAccountBlocked;
  const blockedByRiskWithoutTarget = Boolean(preview?.risk_checks?.would_block && !accountId);

  const rawConstraints = symbolDiagnostics?.raw_symbol_constraints ?? {};
  const symbolInfo = symbolDiagnostics?.symbol_info ?? {};
  const lotSize = rawConstraints.lotSize ?? symbolInfo.lot_size ?? null;
  const minVolume = rawConstraints.minVolume ?? null;
  const stepVolume = rawConstraints.stepVolume ?? null;
  const derivedMinLots =
    lotSize && minVolume != null ? Number(minVolume) / Number(lotSize) : symbolInfo.min_lots ?? null;
  const derivedStepLots =
    lotSize && stepVolume != null ? Number(stepVolume) / Number(lotSize) : symbolInfo.step_lots ?? null;

  const volumeValue = toNumberOrNull(volume);
  const volumeTooSmall =
    volumeValue != null && derivedMinLots != null && volumeValue < Number(derivedMinLots);

  const applyAutoFix = () => {
    if (!priceReference || orderType !== 'MARKET') return;
    if (direction === 'BUY') {
      if (tpInvalid) setTp1(String(priceReference));
      if (slInvalid) setSl(String(priceReference));
    } else {
      if (tpInvalid) setTp1(String(priceReference));
      if (slInvalid) setSl(String(priceReference));
    }
  };

  const priceReference = livePrice ?? preview?.trades?.[0]?.entry_price ?? null;
  const slValue = toNumberOrNull(sl);
  const tpValue = toNumberOrNull(tp1);
  const tpTooLow =
    orderType === 'MARKET' && priceReference != null && direction === 'BUY' && tpValue != null && tpValue < priceReference;
  const tpTooHigh =
    orderType === 'MARKET' && priceReference != null && direction === 'SELL' && tpValue != null && tpValue > priceReference;
  const slTooHigh =
    orderType === 'MARKET' && priceReference != null && direction === 'BUY' && slValue != null && slValue > priceReference;
  const slTooLow =
    orderType === 'MARKET' && priceReference != null && direction === 'SELL' && slValue != null && slValue < priceReference;
  const tpInvalid = tpTooLow || tpTooHigh;
  const slInvalid = slTooHigh || slTooLow;
  const invalidStops = tpInvalid || slInvalid;

  const submitDisabled =
    isSubmitting ||
    !symbol.trim() ||
    blockedByRiskWithoutTarget ||
    blockedByRoutingOrExecutor ||
    volumeTooSmall ||
    (invalidStops && !allowInvalidStops);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-200">
      <div className="w-full max-w-2xl bg-gray-900 border border-gray-700 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="bg-gray-800/50 px-6 py-4 border-b border-gray-700 flex items-center justify-between">
          <div>
            <h3 className="text-lg font-bold text-white flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-blue-500 animate-pulse"></span>
              Confirm Trade Execution
            </h3>
            <p className="text-xs text-gray-400 mt-0.5">
              Signal #{signal.id} • {signal.channel_name || 'Manual Source'}
            </p>
          </div>
          <button 
            onClick={onCancel}
            className="text-gray-400 hover:text-white transition"
          >
            <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-6">
          {/* Execution Error (if any) */}
          {error && (
            <div className="bg-red-500/10 border border-red-500/20 rounded-xl p-4 animate-in slide-in-from-top-2 duration-300">
              <div className="flex items-start gap-3">
                <div className="bg-red-500/20 p-2 rounded-lg">
                  <svg className="w-5 h-5 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                  </svg>
                </div>
                <div>
                  <p className="text-sm font-bold text-red-400 uppercase tracking-wide">Execution Failed</p>
                  <p className="text-sm text-red-300 mt-1">{error}</p>
                </div>
              </div>
            </div>
          )}

          {/* Risk & Routing Preview */}
          <div className="bg-blue-500/5 border border-blue-500/10 rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-xs font-bold text-blue-400 uppercase tracking-widest">Execution Plan</p>
              {previewLoading && (
                <div className="flex items-center gap-2 text-xs text-blue-400">
                  <div className="w-3 h-3 border-2 border-blue-400 border-t-transparent rounded-full animate-spin"></div>
                  Updating...
                </div>
              )}
            </div>

            {previewError ? (
              <div className="bg-red-500/10 border border-red-500/20 rounded-lg p-3">
                <p className="text-sm text-red-400 flex items-center gap-2">
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  {previewError}
                </p>
              </div>
            ) : preview ? (
              <div className="space-y-3">
                {preview.warning && (
                  <div className="bg-yellow-500/10 border border-yellow-500/20 rounded-lg p-3">
                    <p className="text-xs text-yellow-300 flex items-start gap-2">
                      <svg className="w-4 h-4 mt-0.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                      </svg>
                      {preview.warning}
                    </p>
                  </div>
                )}

                <div className="grid grid-cols-1 gap-2">
                  {preview.trades.length === 0 ? (
                    <p className="text-sm text-gray-500 italic">No routed accounts available.</p>
                  ) : (
                    preview.trades.map((trade: RoutedTradePreview) => (
                      <div key={`${trade.account_id}-${trade.symbol}-${trade.direction}`} className="bg-gray-800/50 border border-gray-700 rounded-lg p-3 flex items-center justify-between">
                        <div className="flex items-center gap-3">
                          <div className={`w-1 h-8 rounded-full ${trade.direction === 'BUY' ? 'bg-green-500' : 'bg-red-500'}`}></div>
                          <div>
                            <p className="text-sm font-bold text-white">{trade.account_label}</p>
                            <p className="text-xs text-gray-400 uppercase">{trade.broker_type}</p>
                          </div>
                        </div>
                        <div className="text-right">
                          <p className={`text-sm font-mono font-bold ${trade.direction === 'BUY' ? 'text-green-400' : 'text-red-400'}`}>
                            {trade.direction} {trade.symbol}
                          </p>
                          <p className="text-xs text-gray-400">{trade.volume} Lots • {trade.order_type}</p>
                        </div>
                        <div className="ml-4">
                           {trade.can_execute ? (
                             <span className="flex items-center gap-1 text-green-400 text-xs font-bold bg-green-400/10 px-2 py-1 rounded-full">
                               <span className="w-1.5 h-1.5 rounded-full bg-green-400"></span>
                               Ready
                             </span>
                           ) : (
                             <span className="flex items-center gap-1 text-red-400 text-xs font-bold bg-red-400/10 px-2 py-1 rounded-full">
                               <span className="w-1.5 h-1.5 rounded-full bg-red-400"></span>
                               Blocked
                             </span>
                           )}
                        </div>
                      </div>
                    ))
                  )}
                </div>

                {preview.risk_checks && (
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mt-2">
                    <div className={`p-2 rounded-lg border text-center ${preview.risk_checks.duplicate_window?.blocked ? 'bg-red-500/5 border-red-500/20' : 'bg-green-500/5 border-green-500/20'}`}>
                      <p className="text-[10px] text-gray-500 uppercase font-bold">Deduplication</p>
                      <p className={`text-xs font-medium mt-1 ${preview.risk_checks.duplicate_window?.blocked ? 'text-red-400' : 'text-green-400'}`}>
                        {preview.risk_checks.duplicate_window?.blocked ? 'Duplicate' : 'Clear'}
                      </p>
                    </div>
                    <div className={`p-2 rounded-lg border text-center ${preview.risk_checks.max_concurrent?.blocked ? 'bg-red-500/5 border-red-500/20' : 'bg-green-500/5 border-green-500/20'}`}>
                      <p className="text-[10px] text-gray-500 uppercase font-bold">Concurrency</p>
                      <p className={`text-xs font-medium mt-1 ${preview.risk_checks.max_concurrent?.blocked ? 'text-red-400' : 'text-green-400'}`}>
                        {preview.risk_checks.max_concurrent?.blocked ? 'Limit Reached' : 'Within Limit'}
                      </p>
                    </div>
                    <div className={`p-2 rounded-lg border text-center ${preview.risk_checks.drawdown_gate?.blocked ? 'bg-red-500/5 border-red-500/20' : 'bg-green-500/5 border-green-500/20'}`}>
                      <p className="text-[10px] text-gray-500 uppercase font-bold">Drawdown</p>
                      <p className={`text-xs font-medium mt-1 ${preview.risk_checks.drawdown_gate?.blocked ? 'text-red-400' : 'text-green-400'}`}>
                        {preview.risk_checks.drawdown_gate?.blocked ? 'High' : 'Healthy'}
                      </p>
                    </div>
                  </div>
                )}

                {blockedByRoutingOrExecutor && (
                  <div className="bg-yellow-500/10 border border-yellow-500/20 rounded-lg p-3">
                    <p className="text-xs text-yellow-300">
                      {noRoutedTradesWithoutTarget
                        ? 'No active routed account is available. Select an account target before executing.'
                        : 'Selected account is not executable right now (executor disconnected or blocked).'}
                    </p>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-sm text-gray-500 italic">Enter parameters to see execution plan.</p>
            )}
          </div>

          {/* Configuration Form */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-4">
            <div className="space-y-1">
              <label className="text-xs font-bold text-gray-400 uppercase ml-1">Account Target</label>
              <select
                value={accountId ?? ''}
                onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : undefined)}
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 text-sm text-white focus:ring-2 focus:ring-blue-500/50 outline-none transition"
              >
                <option value="">Auto-Route (Rules)</option>
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.label || `Account #${a.id}`} ({a.type})
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-gray-400 uppercase ml-1">Asset Symbol</label>
              <input
                value={symbol}
                onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                placeholder="e.g. XAUUSD"
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 text-sm font-mono text-white focus:ring-2 focus:ring-blue-500/50 outline-none transition"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs font-bold text-gray-400 uppercase ml-1">Side</label>
                <div className="flex bg-gray-800 rounded-xl p-1 border border-gray-700">
                  <button
                    onClick={() => setDirection('BUY')}
                    className={`flex-1 py-1.5 text-xs font-bold rounded-lg transition ${direction === 'BUY' ? 'bg-green-600 text-white shadow-lg shadow-green-900/20' : 'text-gray-400 hover:text-white'}`}
                  >
                    BUY
                  </button>
                  <button
                    onClick={() => setDirection('SELL')}
                    className={`flex-1 py-1.5 text-xs font-bold rounded-lg transition ${direction === 'SELL' ? 'bg-red-600 text-white shadow-lg shadow-red-900/20' : 'text-gray-400 hover:text-white'}`}
                  >
                    SELL
                  </button>
                </div>
              </div>

              <div className="space-y-1">
                <label className="text-xs font-bold text-gray-400 uppercase ml-1">Order</label>
                <select
                  value={orderType}
                  onChange={(e) => setOrderType(e.target.value as any)}
                  className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-2 text-sm text-white focus:ring-2 focus:ring-blue-500/50 outline-none"
                >
                  <option value="MARKET">MARKET</option>
                  <option value="LIMIT">LIMIT</option>
                  <option value="STOP">STOP</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs font-bold text-gray-400 uppercase ml-1">Volume</label>
                <div className="relative">
                  <input
                    value={volume}
                    onChange={(e) => setVolume(e.target.value)}
                    placeholder="Auto"
                    className={`w-full bg-gray-800 border rounded-xl pl-4 pr-10 py-2.5 text-sm text-white focus:ring-2 focus:ring-blue-500/50 outline-none transition ${volumeTooSmall ? 'border-red-500/60' : 'border-gray-700'}`}
                  />
                  <span className="absolute right-3 top-2.5 text-[10px] text-gray-500 font-bold">LOTS</span>
                </div>
                {symbolDiagnosticsLoading ? (
                  <p className="text-[10px] text-gray-500">Loading symbol constraints...</p>
                ) : symbolDiagnosticsError ? (
                  <p className="text-[10px] text-yellow-400">{symbolDiagnosticsError}</p>
                ) : derivedMinLots != null || derivedStepLots != null ? (
                  <p className="text-[10px] text-gray-400">
                    {derivedMinLots != null && `Min ${Number(derivedMinLots).toFixed(2)} lots`}
                    {derivedMinLots != null && derivedStepLots != null && ' · '}
                    {derivedStepLots != null && `Step ${Number(derivedStepLots).toFixed(2)} lots`}
                  </p>
                ) : null}
                {volumeTooSmall && derivedMinLots != null && (
                  <p className="text-[10px] text-red-400">
                    Volume must be at least {Number(derivedMinLots).toFixed(2)} lots for this symbol.
                  </p>
                )}
                {(priceReference != null || liveBid != null || liveAsk != null) && (
                  <p className="text-[10px] text-gray-500">
                    Live price: {priceReference != null ? priceReference.toFixed(2) : 'N/A'}{' '}
                    {livePriceSource === 'ws' ? '(WebSocket)' : ''}
                    {liveBid != null && liveAsk != null && (
                      <> • Bid {liveBid.toFixed(2)} / Ask {liveAsk.toFixed(2)}</>
                    )}
                  </p>
                )}
                                {invalidStops && (
                  <div className="mt-2 text-[10px] text-yellow-300 space-y-1">
                    <p>TP/SL invalid vs live price for {direction} MARKET order.</p>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={applyAutoFix}
                        className="inline-flex items-center gap-1 rounded-full border border-yellow-400/40 px-2 py-0.5 text-yellow-200 hover:bg-yellow-400/10"
                      >
                        Apply suggested TP/SL
                      </button>
                      <label className="inline-flex items-center gap-2 text-[10px] text-gray-300">
                        <input
                          type="checkbox"
                          checked={allowInvalidStops}
                          onChange={(event) => setAllowInvalidStops(event.target.checked)}
                          className="h-3 w-3 rounded border-gray-500 bg-gray-800 text-yellow-400"
                        />
                        Allow invalid stops (server will auto-adjust)
                      </label>
                    </div>
                  </div>
                )}
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-gray-400 uppercase ml-1">Entry Price</label>
                <input
                  value={entry}
                  onChange={(e) => setEntry(e.target.value)}
                  disabled={orderType === 'MARKET'}
                  placeholder={orderType === 'MARKET' ? 'Market' : 'Price'}
                  className={`w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 text-sm text-white focus:ring-2 focus:ring-blue-500/50 outline-none transition ${orderType === 'MARKET' ? 'opacity-50 cursor-not-allowed' : ''}`}
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-gray-400 uppercase ml-1">Stop Loss</label>
              <input
                value={sl}
                onChange={(e) => setSl(e.target.value)}
                placeholder="None"
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 text-sm text-red-400 focus:ring-2 focus:ring-red-500/30 outline-none transition"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-gray-400 uppercase ml-1">Take Profit 1</label>
              <input
                value={tp1}
                onChange={(e) => setTp1(e.target.value)}
                placeholder="None"
                className="w-full bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 text-sm text-green-400 focus:ring-2 focus:ring-green-500/30 outline-none transition"
              />
            </div>
          </div>

          {/* Advanced Collapsible */}
          <div className="pt-2">
            <button 
              onClick={() => setShowJson(!showJson)}
              className="flex items-center gap-2 text-[10px] font-bold text-gray-500 uppercase tracking-widest hover:text-gray-300 transition"
            >
              {showJson ? '▼ Hide' : '▶ Show'} Advanced Payload
            </button>
            {showJson && (
              <div className="mt-3 bg-black/40 border border-gray-800 rounded-xl p-4 overflow-x-auto">
                <pre className="text-[10px] font-mono text-blue-300">
                  {JSON.stringify({
                    signal_id: signal.id,
                    account_id: accountId ?? null,
                    overrides: {
                      symbol: symbol.trim().toUpperCase(),
                      direction,
                      order_type: orderType,
                      entry: toNumberOrNull(entry),
                      sl: toNumberOrNull(sl),
                      tp1: toNumberOrNull(tp1),
                      tp2: toNumberOrNull(tp2),
                      tp3: toNumberOrNull(tp3),
                      volume: toNumberOrNull(volume),
                    },
                  }, null, 2)}
                </pre>
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="bg-gray-800/50 px-6 py-5 border-t border-gray-700 flex items-center justify-between">
           <button
            onClick={onCancel}
            disabled={isSubmitting}
            className="px-6 py-2.5 rounded-xl text-sm font-bold text-gray-400 hover:text-white hover:bg-gray-700 transition disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={submitDisabled}
            className={`px-8 py-2.5 rounded-xl text-sm font-bold shadow-xl transition flex items-center gap-2
              ${isSubmitting ? 'bg-gray-700 text-gray-500 cursor-not-allowed' : 
                (blockedByRiskWithoutTarget || blockedByRoutingOrExecutor) ? 'bg-yellow-600/50 text-white cursor-not-allowed' :
                'bg-blue-600 text-white hover:bg-blue-500 active:scale-95 shadow-blue-500/20'}
            `}
          >
            {isSubmitting ? (
              <>
                <div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin"></div>
                Executing...
              </>
            ) : (
              <>
                Confirm & Execute
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                </svg>
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
