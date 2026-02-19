import { useState, useEffect } from 'react';
import { Account } from '../types';
import apiClient from '../services/api';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';
import SignalCard from './SignalCard';
import LiveSignalChart from './LiveSignalChart';
import SignalParsingPanel from './SignalParsingPanel';
import SignalReplayPanel from './SignalReplayPanel';
import TradeConfirmationModal, { TradeExecutionDraft } from './TradeConfirmationModal';

interface SignalsViewProps {
  accounts: Account[];
}

export default function SignalsView({ accounts }: SignalsViewProps) {
  const [signals, setSignals] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<'all' | 'executed' | 'pending' | 'failed' | 'skipped'>('all');
  const [confirmationModal, setConfirmationModal] = useState<{
    isOpen: boolean;
    signalId: number | null;
  }>({ isOpen: false, signalId: null });
  const [executing, setExecuting] = useState(false);
  const [executionError, setExecutionError] = useState<string | null>(null);
  const [executionAdjustments, setExecutionAdjustments] = useState<any | null>(null);
  const { subscribe } = useWebSocket();

  // Fetch signals on mount
  useEffect(() => {
    fetchSignals();
  }, [filter]);

  // Subscribe to real-time signal updates
  useEffect(() => {
    const unsubscribe = subscribe(WebSocketEventType.SIGNAL_RECEIVED, (message) => {
      // Add new signal to the top of the list, avoiding duplicates
      setSignals((prev) => {
        const exists = prev.some(s => s.id === message.data.id);
        if (exists) {
          // Update existing signal instead of adding duplicate
          return prev.map(s => s.id === message.data.id ? message.data : s);
        }
        return [message.data, ...prev];
      });
    });

    const unsubscribeParsed = subscribe(WebSocketEventType.SIGNAL_PARSED, (message) => {
      // Update signal with parsed data
      setSignals((prev) =>
        prev.map((sig) =>
          sig.id === message.data.id ? { ...sig, ...message.data } : sig
        )
      );
    });

    const unsubscribeUpdated = subscribe(WebSocketEventType.SIGNAL_UPDATED, (message) => {
      setSignals((prev) => {
        const idx = prev.findIndex((sig) => sig.id === message.data.id);
        if (idx === -1) {
          return [message.data, ...prev];
        }
        const next = [...prev];
        next[idx] = { ...next[idx], ...message.data };
        return next;
      });
    });

    return () => {
      unsubscribe();
      unsubscribeParsed();
      unsubscribeUpdated();
    };
  }, [subscribe]);

  const fetchSignals = async () => {
    setLoading(true);
    try {
      const filters: any = {};
      if (filter !== 'all') {
        filters.status = filter.toUpperCase();
      }
      
      const response = await apiClient.getSignals(filters);
      if (response.data) {
        // Deduplicate signals by ID to prevent React key warnings
        const uniqueSignals = Array.from(
          new Map(response.data.map((s: any) => [s.id, s])).values()
        );
        setSignals(uniqueSignals);
      }
    } catch (error) {
      console.error('Failed to fetch signals:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleExecuteSignal = async (signalId: number) => {
    console.info('[TRADE_EXEC_UI] open confirmation', { signalId });
    // Open confirmation modal instead of executing directly
    setExecutionError(null);
    setConfirmationModal({ isOpen: true, signalId });
  };

  const handleConfirmExecution = async (draft: TradeExecutionDraft) => {
    if (!confirmationModal.signalId) return;
    const execTraceId = `ui-exec-${confirmationModal.signalId}-${Date.now()}`;
    
    try {
      setExecuting(true);
      setExecutionError(null);
      console.info('[TRADE_EXEC_UI] confirm execution:start', {
        execTraceId,
        signalId: confirmationModal.signalId,
        accountId: draft.accountId,
        overrides: draft.overrides,
      });
      const response = await apiClient.executeSignal(String(confirmationModal.signalId), {
        accountId: draft.accountId,
        overrides: draft.overrides,
      });
      console.info('[TRADE_EXEC_UI] confirm execution:response', {
        execTraceId,
        signalId: confirmationModal.signalId,
        hasData: Boolean(response.data),
        error: response.error,
        response,
      });
      if (response.data) {
        setConfirmationModal({ isOpen: false, signalId: null });
        fetchSignals();
      } else if (response.error) {
        setExecutionError(response.error);
      }
    } catch (error) {
      console.error('Failed to execute signal:', error);
      console.error('[TRADE_EXEC_UI] confirm execution:exception', {
        execTraceId,
        signalId: confirmationModal.signalId,
        error: error instanceof Error ? error.message : String(error),
      });
      setExecutionError(error instanceof Error ? error.message : 'Failed to execute signal');
    } finally {
      setExecuting(false);
    }
  };

  const handleCancelExecution = () => {
    if (executing) return;
    console.info('[TRADE_EXEC_UI] cancel confirmation', {
      signalId: confirmationModal.signalId,
    });
    setExecutionError(null);
    setConfirmationModal({ isOpen: false, signalId: null });
  };

  const handleExecuteLatest = () => {
    const latestExecutable = signals.find((s) => s.status === 'PARSED' || s.status === 'PENDING' || s.status === 'FAILED');
    if (!latestExecutable) {
      alert('No executable signal found');
      return;
    }
    setExecutionError(null);
    setConfirmationModal({ isOpen: true, signalId: latestExecutable.id });
  };

  const stats = {
    executed: signals.filter((s) => s.status === 'EXECUTED').length,
    pending: signals.filter((s) => s.status === 'PENDING').length,
    failed: signals.filter((s) => s.status === 'FAILED').length,
    skipped: signals.filter((s) => s.status === 'SKIPPED').length,
  };
  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-white text-2xl font-bold">Signals</h1>
          <p className="text-gray-400 text-sm mt-0.5">All received and executed trading signals</p>
        </div>
        <div className="flex gap-2 text-sm text-center flex-wrap">
          <div className="bg-green-500/10 border border-green-500/20 px-4 py-2 rounded-xl">
            <p className="text-green-400 font-bold">{stats.executed}</p>
            <p className="text-gray-400 text-xs">Executed</p>
          </div>
          <div className="bg-blue-500/10 border border-blue-500/20 px-4 py-2 rounded-xl">
            <p className="text-blue-400 font-bold">{stats.pending}</p>
            <p className="text-gray-400 text-xs">Pending</p>
          </div>
          <div className="bg-red-500/10 border border-red-500/20 px-4 py-2 rounded-xl">
            <p className="text-red-400 font-bold">{stats.failed}</p>
            <p className="text-gray-400 text-xs">Failed</p>
          </div>
          <div className="bg-yellow-500/10 border border-yellow-500/20 px-4 py-2 rounded-xl">
            <p className="text-yellow-400 font-bold">{stats.skipped}</p>
            <p className="text-gray-400 text-xs">Skipped</p>
          </div>
        </div>
      </div>

      {/* AI Parser Panel */}
      <SignalParsingPanel onRefresh={fetchSignals} />

      {/* Signal Replay & Verification Panel */}
      <SignalReplayPanel onRefresh={fetchSignals} />

      {/* Filter Tabs */}
      <div className="flex items-center justify-between gap-2 overflow-x-auto pb-2">
        <div className="flex gap-2">
          {['all', 'executed', 'pending', 'failed', 'skipped'].map((tab) => (
            <button
              key={tab}
              onClick={() => setFilter(tab as any)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition whitespace-nowrap ${
                filter === tab
                  ? 'bg-blue-600 text-white'
                  : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
              }`}
            >
              {tab.charAt(0).toUpperCase() + tab.slice(1)}
            </button>
          ))}
        </div>
        <button
          onClick={handleExecuteLatest}
          className="px-3 py-2 rounded-lg text-sm font-medium bg-blue-600 text-white hover:bg-blue-700 whitespace-nowrap"
        >
          Execute Latest
        </button>
      </div>

      {/* Signals List */}
      <div className="space-y-3">
        {loading ? (
          <div className="flex items-center justify-center py-12">
            <div className="text-gray-400">Loading signals...</div>
          </div>
        ) : signals.length === 0 ? (
          <div className="bg-gray-800 border border-gray-700 rounded-2xl p-12 text-center">
            <p className="text-gray-400 mb-2">No signals found</p>
            <p className="text-gray-500 text-sm">
              Signals will appear here as they are received from Telegram channels
            </p>
          </div>
        ) : (
          signals.map((signal) => {
            const parsedData = signal.parsed_json ? (typeof signal.parsed_json === 'string' ? JSON.parse(signal.parsed_json) : signal.parsed_json) : null;
            const hasChartData = parsedData && parsedData.symbol && parsedData.entry_price;
            
            return (
              <div key={signal.id} className="space-y-3">
                <SignalCard
                  signal={signal}
                  onExecute={handleExecuteSignal}
                />
                {hasChartData && (
                  <LiveSignalChart 
                    signal={{
                      ...signal,
                      symbol: parsedData.symbol,
                      direction: parsedData.direction,
                      entry_price: parsedData.entry_price,
                      stop_loss: parsedData.stop_loss,
                      take_profits: parsedData.take_profits,
                    }}
                  />
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Trade Confirmation Modal */}
      <TradeConfirmationModal
        isOpen={confirmationModal.isOpen}
        signal={signals.find((s) => s.id === confirmationModal.signalId) ?? null}
        accounts={accounts}
        isSubmitting={executing}
        error={executionError}
        onConfirm={handleConfirmExecution}
        onCancel={handleCancelExecution}
      />
    </div>
  );
}
