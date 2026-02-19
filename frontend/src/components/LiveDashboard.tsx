/**
 * Live Dashboard - Real-time operational view
 * 
 * Focus: Real-time position monitoring, account health, and signal activity
 * Shows: Open positions, live P&L, last signal status, account balance/equity
 */

import { Component, ReactNode, useState, useEffect } from 'react';
import { Account } from '../types';
import { cn } from '../utils/cn';
import apiClient from '../services/api';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';
import { usePriceUpdates } from '../hooks/usePriceUpdates';
import { usePositionUpdates } from '../hooks/usePositionUpdates';
import RiskControlCard from './RiskControlCard';

interface LiveDashboardProps {
  accounts: Account[];
  selectedAccountId: string;
}

interface Position {
  id: string;
  broker_position_id: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  volume: number;
  entry_price: number;
  current_price: number;
  stop_loss?: number;
  take_profit?: number;
  pnl_net: number;
  pnl_gross: number;
  swap: number;
  commission: number;
  open_timestamp?: number;
}

interface AccountInfo {
  balance: number;
  equity: number;
  margin: number;
  free_margin: number;
  margin_level: number;
  currency: string;
}

interface LastSignal {
  id: number;
  symbol?: string;
  direction?: string;
  status: string;
  received_at: string;
  channel_name?: string;
  time_ago?: string;
}

class RiskControlErrorBoundary extends Component<
  { children: ReactNode; resetToken: number; onReset: () => void },
  { hasError: boolean; error?: Error }
> {
  state: { hasError: boolean; error?: Error } = { hasError: false, error: undefined };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error };
  }

  componentDidUpdate(prevProps: Readonly<{ resetToken: number }>) {
    if (prevProps.resetToken !== this.props.resetToken && this.state.hasError) {
      this.setState({ hasError: false, error: undefined });
    }
  }

  handleRetry = () => {
    this.setState({ hasError: false, error: undefined }, () => {
      this.props.onReset();
    });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="bg-red-500/10 border border-red-500/30 rounded-2xl p-4 text-sm text-red-100">
          <p className="font-semibold mb-1">Risk Control card failed to load.</p>
          {this.state.error?.message && (
            <p className="text-xs text-red-200 mb-2">{this.state.error.message}</p>
          )}
          <button
            onClick={this.handleRetry}
            className="px-3 py-1 rounded-full bg-white/10 text-white text-xs font-bold tracking-wide"
          >
            Retry Risk Card
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}

export default function LiveDashboard({ accounts, selectedAccountId }: LiveDashboardProps) {
  const [positions, setPositions] = useState<Position[]>([]);
  const [accountInfo, setAccountInfo] = useState<AccountInfo | null>(null);
  const [lastSignal, setLastSignal] = useState<LastSignal | null>(null);
  const [loading, setLoading] = useState(true);
  const [riskCardResetToken, setRiskCardResetToken] = useState(0);
  const { subscribe, isConnected } = useWebSocket();
  
  // Use the new hooks for price and position updates
  usePriceUpdates();
  usePositionUpdates({
    accountId: selectedAccountId ? parseInt(selectedAccountId) : undefined,
    onPositionOpened: () => {
      // Refresh positions when a new position is opened
      fetchPositions();
    },
    onPositionClosed: () => {
      // Refresh positions when a position is closed
      fetchPositions();
    },
  });

  const selectedAccount = accounts.find(a => String(a.id) === selectedAccountId);

  // Fetch initial data
  useEffect(() => {
    if (selectedAccountId) {
      fetchLiveData();
    }
  }, [selectedAccountId]);

  // Subscribe to real-time updates
  useEffect(() => {
    const unsubscribers = [
      subscribe(WebSocketEventType.TRADE_OPENED, handleTradeUpdate),
      subscribe(WebSocketEventType.TRADE_CLOSED, handleTradeUpdate),
      subscribe(WebSocketEventType.TRADE_MODIFIED, handlePositionUpdate),
      subscribe(WebSocketEventType.POSITION_UPDATED, handlePositionUpdate),
      subscribe(WebSocketEventType.ACCOUNT_UPDATE, handleAccountUpdate),
      subscribe(WebSocketEventType.SIGNAL_RECEIVED, handleSignalUpdate),
      subscribe(WebSocketEventType.SIGNAL_PARSED, handleSignalUpdate),
    ];

    return () => {
      unsubscribers.forEach(unsub => unsub());
    };
  }, [subscribe, selectedAccountId]);

  // Auto-refresh positions every 5 seconds
  useEffect(() => {
    const interval = setInterval(() => {
      if (selectedAccountId && !loading) {
        fetchPositions();
      }
    }, 5000);

    return () => clearInterval(interval);
  }, [selectedAccountId, loading]);

  const fetchLiveData = async () => {
    setLoading(true);
    try {
      await Promise.all([
        fetchPositions(),
        fetchAccountInfo(),
        fetchLastSignal(),
      ]);
    } catch (error) {
      console.error('Failed to fetch live data:', error);
    } finally {
      setLoading(false);
    }
  };

  const fetchPositions = async () => {
    try {
      const response = await apiClient.getTrades({ 
        account_id: parseInt(selectedAccountId),
        status: 'open',
        limit: 50,
      });
      if (response.data) {
        // Map trades to positions format
        const mapped = response.data.map((trade: any) => ({
          id: trade.id,
          broker_position_id: trade.broker_position_id,
          symbol: trade.symbol,
          side: trade.direction,
          volume: trade.volume,
          entry_price: trade.entry_price,
          current_price: trade.current_price || trade.entry_price,
          stop_loss: trade.stop_loss,
          take_profit: trade.take_profit,
          pnl_net: trade.pnl || 0,
          pnl_gross: trade.pnl || 0,
          swap: trade.swap || 0,
          commission: trade.commission || 0,
          open_timestamp: trade.open_time ? new Date(trade.open_time).getTime() : undefined,
        }));
        setPositions(mapped);
      }
    } catch (error) {
      console.error('Failed to fetch positions:', error);
    }
  };

  const fetchAccountInfo = async () => {
    try {
      // Get from account object first
      if (selectedAccount) {
        setAccountInfo({
          balance: selectedAccount.balance || 0,
          equity: selectedAccount.equity || 0,
          margin: selectedAccount.margin || 0,
          free_margin: selectedAccount.free_margin || 0,
          margin_level: 0, // Calculate if needed
          currency: selectedAccount.currency || 'USD',
        });
      }
    } catch (error) {
      console.error('Failed to fetch account info:', error);
    }
  };

  const fetchLastSignal = async () => {
    try {
      const response = await apiClient.getSignals({ limit: 1 });
      if (response.data && response.data.length > 0) {
        const signal = response.data[0];
        const parsed = signal.parsed_json || {};
        setLastSignal({
          id: signal.id,
          symbol: parsed.symbol,
          direction: parsed.direction,
          status: signal.status,
          received_at: signal.received_at,
          channel_name: signal.channel_name,
          time_ago: formatTimeAgo(signal.received_at),
        });
      }
    } catch (error) {
      console.error('Failed to fetch last signal:', error);
    }
  };

  const handleTradeUpdate = () => {
    fetchPositions();
    fetchAccountInfo();
  };

  const handlePositionUpdate = (message: any) => {
    const { data } = message;
    if (data.account_db_id === parseInt(selectedAccountId)) {
      fetchPositions();
    }
  };

  const handleAccountUpdate = (message: any) => {
    const { data } = message;
    if (data.account_db_id === parseInt(selectedAccountId)) {
      fetchAccountInfo();
    }
  };

  const handleSignalUpdate = () => {
    fetchLastSignal();
  };

  const formatTimeAgo = (timestamp: string): string => {
    const now = new Date();
    const then = new Date(timestamp);
    const seconds = Math.floor((now.getTime() - then.getTime()) / 1000);

    if (seconds < 60) return `${seconds}s ago`;
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m ago`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.floor(hours / 24);
    return `${days}d ago`;
  };

  const totalPnL = positions.reduce((sum, p) => sum + p.pnl_net, 0);
  const floatingPnL = positions.reduce((sum, p) => sum + p.pnl_gross, 0);

  if (!selectedAccount) {
    return (
      <div className="flex items-center justify-center h-96">
        <p className="text-gray-400">Please select an account from the sidebar</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Header with account selector and live status */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Live Trading Dashboard</h1>
          <p className="text-gray-400 text-sm mt-1">{selectedAccount.label}</p>
        </div>
        <div className="flex items-center gap-2">
          <div className={cn(
            "flex items-center gap-2 px-3 py-1.5 rounded-full text-sm",
            isConnected ? "bg-green-500/20 text-green-400" : "bg-red-500/20 text-red-400"
          )}>
            <span className={cn("w-2 h-2 rounded-full", isConnected ? "bg-green-400 animate-pulse" : "bg-red-400")} />
            {isConnected ? 'Live' : 'Disconnected'}
          </div>
        </div>
      </div>

      {/* Risk Control Card - Critical Information */}
      {selectedAccount && accountInfo && (
        <RiskControlErrorBoundary
          resetToken={riskCardResetToken}
          onReset={() => setRiskCardResetToken((prev) => prev + 1)}
        >
          <RiskControlCard
            key={`risk-control-card-${riskCardResetToken}`}
            accountId={selectedAccountId}
            accountBalance={accountInfo.balance || 0}
            accountCurrency={accountInfo.currency || 'USD'}
            leverage={selectedAccount.leverage || 50}
            onRiskUpdate={(newRiskUsd) => {
              console.log('Risk per trade updated:', newRiskUsd);
              // TODO: Save to account preferences
            }}
          />
        </RiskControlErrorBoundary>
      )}

      {/* Account Health Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <AccountCard
          label="Balance"
          value={`$${accountInfo?.balance.toFixed(2) || '0.00'}`}
          sub={accountInfo?.currency || 'USD'}
          color="text-white"
          icon="💰"
        />
        <AccountCard
          label="Equity"
          value={`$${accountInfo?.equity.toFixed(2) || '0.00'}`}
          sub={`Free: $${accountInfo?.free_margin.toFixed(0) || '0'}`}
          color="text-cyan-400"
          icon="📊"
        />
        <AccountCard
          label="Floating P&L"
          value={`$${floatingPnL.toFixed(2)}`}
          sub={`${positions.length} positions`}
          color={floatingPnL >= 0 ? "text-green-400" : "text-red-400"}
          icon={floatingPnL >= 0 ? "📈" : "📉"}
        />
        <AccountCard
          label="Margin Used"
          value={`$${accountInfo?.margin.toFixed(0) || '0'}`}
          sub={accountInfo?.margin_level ? `${accountInfo.margin_level.toFixed(1)}%` : 'N/A'}
          color="text-violet-400"
          icon="⚖️"
        />
      </div>

      {/* Last Signal Widget */}
      {lastSignal && (
        <div className="bg-gradient-to-r from-blue-900/30 to-cyan-900/30 border border-blue-700/50 rounded-2xl p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-blue-500/20 flex items-center justify-center text-xl">
                ⚡
              </div>
              <div>
                <p className="text-white font-semibold">
                  Last Signal {lastSignal.time_ago && <span className="text-gray-400 text-sm font-normal">· {lastSignal.time_ago}</span>}
                </p>
                <div className="flex items-center gap-2 mt-1">
                  {lastSignal.symbol && (
                    <>
                      <span className="text-cyan-400 font-mono text-sm">{lastSignal.symbol}</span>
                      {lastSignal.direction && (
                        <span className={cn(
                          "text-xs font-medium px-2 py-0.5 rounded",
                          lastSignal.direction === 'BUY' 
                            ? 'bg-green-500/20 text-green-400' 
                            : 'bg-red-500/20 text-red-400'
                        )}>
                          {lastSignal.direction}
                        </span>
                      )}
                    </>
                  )}
                  <span className="text-gray-500 text-xs">·</span>
                  <span className="text-gray-400 text-xs">{lastSignal.channel_name || 'Unknown channel'}</span>
                </div>
              </div>
            </div>
            <div>
              <span className={cn(
                'text-xs font-medium px-3 py-1.5 rounded-full',
                lastSignal.status === 'EXECUTED' ? 'bg-green-500/20 text-green-400' :
                lastSignal.status === 'PENDING' ? 'bg-yellow-500/20 text-yellow-400' :
                lastSignal.status === 'FAILED' ? 'bg-red-500/20 text-red-400' :
                'bg-blue-500/20 text-blue-400'
              )}>
                {lastSignal.status}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Open Positions Table */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-gray-700 flex items-center justify-between">
          <h2 className="text-white font-semibold">Open Positions</h2>
          <span className="text-gray-400 text-sm">{positions.length} active</span>
        </div>

        {loading ? (
          <div className="p-12 flex items-center justify-center">
            <div className="text-gray-400">Loading positions...</div>
          </div>
        ) : positions.length === 0 ? (
          <div className="p-12 flex flex-col items-center justify-center text-center">
            <div className="text-5xl mb-3">📊</div>
            <p className="text-gray-400">No open positions</p>
            <p className="text-gray-500 text-sm mt-1">Positions will appear here when trades are executed</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-750 text-gray-400 text-xs uppercase tracking-wider">
                <tr>
                  <th className="px-5 py-3 text-left font-semibold">Symbol</th>
                  <th className="px-5 py-3 text-left font-semibold">Side</th>
                  <th className="px-5 py-3 text-right font-semibold">Volume</th>
                  <th className="px-5 py-3 text-right font-semibold">Entry</th>
                  <th className="px-5 py-3 text-right font-semibold">Current</th>
                  <th className="px-5 py-3 text-right font-semibold">SL</th>
                  <th className="px-5 py-3 text-right font-semibold">TP</th>
                  <th className="px-5 py-3 text-right font-semibold">P&L</th>
                  <th className="px-5 py-3 text-right font-semibold">Duration</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-700">
                {positions.map((position) => (
                  <PositionRow key={position.id} position={position} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Summary Footer */}
      {positions.length > 0 && (
        <div className="bg-gray-800 border border-gray-700 rounded-2xl p-4">
          <div className="grid grid-cols-3 gap-4 text-center">
            <div>
              <p className="text-gray-400 text-xs uppercase mb-1">Total Positions</p>
              <p className="text-white text-xl font-bold">{positions.length}</p>
            </div>
            <div>
              <p className="text-gray-400 text-xs uppercase mb-1">Gross P&L</p>
              <p className={cn("text-xl font-bold", floatingPnL >= 0 ? "text-green-400" : "text-red-400")}>
                ${floatingPnL.toFixed(2)}
              </p>
            </div>
            <div>
              <p className="text-gray-400 text-xs uppercase mb-1">Net P&L</p>
              <p className={cn("text-xl font-bold", totalPnL >= 0 ? "text-green-400" : "text-red-400")}>
                ${totalPnL.toFixed(2)}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function AccountCard({ label, value, sub, color, icon }: { 
  label: string; 
  value: string; 
  sub: string; 
  color: string;
  icon: string;
}) {
  return (
    <div className="bg-gray-800 rounded-xl p-4 border border-gray-700 hover:border-gray-600 transition-colors">
      <div className="flex items-start justify-between mb-2">
        <p className="text-gray-400 text-xs font-medium uppercase tracking-wider">{label}</p>
        <span className="text-lg">{icon}</span>
      </div>
      <p className={cn('text-xl font-bold', color)}>{value}</p>
      <p className="text-gray-500 text-xs mt-1">{sub}</p>
    </div>
  );
}

function PositionRow({ position }: { position: Position }) {
  const pnlColor = position.pnl_net >= 0 ? 'text-green-400' : 'text-red-400';
  const duration = position.open_timestamp 
    ? formatDuration(Date.now() - position.open_timestamp)
    : 'N/A';

  return (
    <tr className="hover:bg-gray-750 transition">
      <td className="px-5 py-3">
        <span className="text-white font-mono font-medium">{position.symbol}</span>
      </td>
      <td className="px-5 py-3">
        <span className={cn(
          "text-xs font-medium px-2 py-1 rounded",
          position.side === 'BUY' 
            ? 'bg-green-500/20 text-green-400' 
            : 'bg-red-500/20 text-red-400'
        )}>
          {position.side}
        </span>
      </td>
      <td className="px-5 py-3 text-right text-white font-mono text-sm">
        {position.volume.toFixed(2)}
      </td>
      <td className="px-5 py-3 text-right text-gray-300 font-mono text-sm">
        {position.entry_price.toFixed(5)}
      </td>
      <td className="px-5 py-3 text-right text-white font-mono text-sm">
        {position.current_price.toFixed(5)}
      </td>
      <td className="px-5 py-3 text-right text-orange-400 font-mono text-sm">
        {position.stop_loss?.toFixed(5) || '—'}
      </td>
      <td className="px-5 py-3 text-right text-cyan-400 font-mono text-sm">
        {position.take_profit?.toFixed(5) || '—'}
      </td>
      <td className={cn("px-5 py-3 text-right font-mono text-sm font-semibold", pnlColor)}>
        ${position.pnl_net.toFixed(2)}
      </td>
      <td className="px-5 py-3 text-right text-gray-400 text-xs">
        {duration}
      </td>
    </tr>
  );
}

function formatDuration(ms: number): string {
  const seconds = Math.floor(ms / 1000);
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  return `${days}d`;
}
