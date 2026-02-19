import { useState, useEffect } from 'react';
import { Account } from '../types';
import { cn } from '../utils/cn';
import apiClient from '../services/api';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';
import SystemStatusPanel from './SystemStatusPanel';

interface DashboardProps {
  accounts: Account[];
}

interface DashboardStats {
  total_trades?: number;
  win_rate?: number;
  total_pnl?: number;
  net_pnl?: number;
  active_trades?: number;
  total_signals?: number;
  executed_signals?: number;
  failed_signals?: number;
}

function StatCard({ label, value, sub, color }: { label: string; value: string | number; sub?: string; color: string }) {
  return (
    <div className="bg-gray-800 rounded-2xl p-5 border border-gray-700 hover:border-gray-600 transition-colors">
      <p className="text-gray-400 text-xs font-medium uppercase tracking-wider mb-1">{label}</p>
      <p className={cn('text-2xl font-bold', color)}>{value}</p>
      {sub && <p className="text-gray-500 text-xs mt-1">{sub}</p>}
    </div>
  );
}

export default function Dashboard({ accounts }: DashboardProps) {
  const [stats, setStats] = useState<DashboardStats>({});
  const [recentSignals, setRecentSignals] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const { subscribe, isConnected } = useWebSocket();

  // Fetch dashboard data on mount
  useEffect(() => {
    fetchDashboardData();
  }, []);

  // Subscribe to real-time updates
  useEffect(() => {
    const unsubscribeSignal = subscribe(WebSocketEventType.SIGNAL_RECEIVED, () => {
      fetchDashboardData();
    });

    const unsubscribeTrade = subscribe(WebSocketEventType.TRADE_OPENED, () => {
      fetchDashboardData();
    });

    const unsubscribeClose = subscribe(WebSocketEventType.TRADE_CLOSED, () => {
      fetchDashboardData();
    });

    return () => {
      unsubscribeSignal();
      unsubscribeTrade();
      unsubscribeClose();
    };
  }, [subscribe]);

  const fetchDashboardData = async () => {
    try {
      const [statsResponse, signalsResponse] = await Promise.all([
        apiClient.getDashboardStats(),
        apiClient.getSignals({ limit: 10 }),
      ]);

      if (statsResponse.data) {
        setStats(statsResponse.data);
      }

      if (signalsResponse.data) {
        setRecentSignals(signalsResponse.data);
      }
    } catch (error) {
      console.error('Failed to fetch dashboard data:', error);
    } finally {
      setLoading(false);
    }
  };

  if (accounts.length === 0 && !loading) {
    return (
      <div className="space-y-6">
        <div className="flex flex-col items-center justify-center py-12 text-center">
          <div className="text-6xl mb-4">📭</div>
          <h2 className="text-white text-2xl font-bold mb-2">No Accounts Yet</h2>
          <p className="text-gray-400 max-w-md">Connect your Telegram account in Settings to begin monitoring signal channels.</p>
        </div>
      </div>
    );
  }

  const totalSignals = stats.total_signals || 0;
  const totalProfit = stats.net_pnl || 0;
  const totalActive = stats.active_trades || 0;
  const avgWin = stats.win_rate || 0;
  const totalBalance = accounts.reduce((s, a) => s + (a.balance || 0), 0);
  const totalEquity = accounts.reduce((s, a) => s + (a.equity || 0), 0);

  return (
    <div className="space-y-6">
Tool call argument 'replace' pruned from message history.

      {/* Global Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Total Signals" value={totalSignals} sub="All accounts" color="text-white" />
        <StatCard label="Total Profit" value={`$${totalProfit.toLocaleString('en-US', { minimumFractionDigits: 2 })}`} sub="USD (net)" color="text-green-400" />
        <StatCard label="Active Trades" value={totalActive} sub="Open positions" color="text-cyan-400" />
        <StatCard label="Avg Win Rate" value={`${avgWin.toFixed(1)}%`} sub="All accounts" color="text-violet-400" />
      </div>

      {/* Accounts Overview */}
      {accounts.length > 0 && (
        <div>
          <h2 className="text-white font-semibold text-base mb-3">Trading Accounts</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {accounts.map((acc) => (
              <div key={acc.id} className="bg-gray-800 border border-gray-700 rounded-2xl p-5 hover:border-cyan-500/50 transition-colors">
                <div className="flex items-start justify-between mb-4">
                  <div>
                    <p className="text-white font-semibold text-sm">{acc.label || `${acc.type.toUpperCase()} Account`}</p>
                    <p className="text-gray-400 text-xs mt-0.5">{acc.type.toUpperCase()}</p>
                  </div>
                  <span className={cn(
                    'text-xs font-medium px-2.5 py-1 rounded-full',
                    acc.is_active
                      ? 'bg-green-500/15 text-green-400'
                      : 'bg-red-500/15 text-red-400'
                  )}>
                    {acc.is_active ? 'Active' : 'Inactive'}
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <p className="text-gray-500 text-xs">Balance</p>
                    <p className="text-white font-semibold">${acc.balance?.toFixed(0) || '0'}</p>
                  </div>
                  <div>
                    <p className="text-gray-500 text-xs">Equity</p>
                    <p className="text-white font-semibold">${acc.equity?.toFixed(0) || '0'}</p>
                  </div>
                  <div>
                    <p className="text-gray-500 text-xs">Margin</p>
                    <p className="text-violet-400 font-semibold">${acc.margin?.toFixed(0) || '0'}</p>
                  </div>
                  <div>
                    <p className="text-gray-500 text-xs">Free</p>
                    <p className="text-green-400 font-semibold">${acc.free_margin?.toFixed(0) || '0'}</p>
                  </div>
                </div>
                <div className="mt-3 flex items-center gap-2 text-xs text-gray-400">
                  <span>💱 {acc.currency || 'USD'}</span>
                  <span>·</span>
                  <span>📅 {new Date(acc.created_at).toLocaleDateString()}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Recent Signals */}
      <div>
        <h2 className="text-white font-semibold text-base mb-3">Recent Signals</h2>
        <div className="bg-gray-800 border border-gray-700 rounded-2xl overflow-hidden">
          {recentSignals.length === 0 ? (
            <div className="min-h-[200px] flex items-center justify-center">
              <p className="text-gray-400 text-sm">No signals yet. Signals will appear here as they are received from Telegram channels.</p>
            </div>
          ) : (
            <div className="divide-y divide-gray-700">
              {recentSignals.map((signal) => (
                <div key={signal.id} className="p-4 hover:bg-gray-750 transition">
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex-1">
                      <div className="flex items-center gap-2 mb-1">
                        <span className="text-white font-semibold text-sm">
                          {signal.parsed_json?.symbol || 'Unknown'}
                        </span>
                        {signal.parsed_json?.direction && (
                          <span className={cn(
                            'text-xs font-medium px-2 py-0.5 rounded',
                            signal.parsed_json.direction === 'BUY' 
                              ? 'bg-green-500/20 text-green-400' 
                              : 'bg-red-500/20 text-red-400'
                          )}>
                            {signal.parsed_json.direction}
                          </span>
                        )}
                      </div>
                      <p className="text-gray-400 text-xs">
                        {signal.channel_name || signal.channel_id} • {new Date(signal.received_at).toLocaleString()}
                      </p>
                    </div>
                    <span className={cn(
                      'text-xs font-medium px-2.5 py-1 rounded-full whitespace-nowrap',
                      signal.status === 'EXECUTED' ? 'bg-green-500/20 text-green-400' :
                      signal.status === 'PENDING' ? 'bg-blue-500/20 text-blue-400' :
                      signal.status === 'FAILED' ? 'bg-red-500/20 text-red-400' :
                      'bg-yellow-500/20 text-yellow-400'
                    )}>
                      {signal.status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* WebSocket Status Indicator */}
      <div className="flex items-center justify-center gap-2 text-xs text-gray-500">
        <span className={`w-2 h-2 rounded-full ${isConnected ? 'bg-green-400' : 'bg-red-400'}`} />
        <span>{isConnected ? 'Live updates connected' : 'Connecting to live updates...'}</span>
      </div>
    </div>
  );
}
