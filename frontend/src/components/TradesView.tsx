import { useState, useEffect } from 'react';
import { Account } from '../types';
import apiClient from '../services/api';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';
import { cn } from '../utils/cn';

interface TradesViewProps {
  accounts: Account[];
}

interface Trade {
  id: number;
  symbol: string;
  direction: string;
  volume: number;
  entry_price: number;
  stop_loss?: number;
  take_profit?: number;
  current_price?: number;
  pnl?: number;
  status: string;
  account_id: number;
  open_time: string;
}

export default function TradesView({ accounts }: TradesViewProps) {
  const [trades, setTrades] = useState<Trade[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<'all' | 'open' | 'closed' | 'error'>('all');
  const { subscribe } = useWebSocket();

  useEffect(() => {
    fetchTrades();
  }, [statusFilter]);

  // Listen for real-time trade updates
  useEffect(() => {
    const handleTradeUpdate = () => fetchTrades();
    
    // Subscribe to all trade-related events
    const subs = [
      subscribe(WebSocketEventType.TRADE_OPENED, handleTradeUpdate),
      subscribe(WebSocketEventType.TRADE_CLOSED, handleTradeUpdate),
      subscribe(WebSocketEventType.TRADE_MODIFIED, handleTradeUpdate),
      subscribe(WebSocketEventType.SIGNAL_UPDATED, handleTradeUpdate),
      subscribe(WebSocketEventType.CONNECTION_STATUS, handleTradeUpdate),
    ];

    return () => subs.forEach(unsub => unsub());
  }, [subscribe]);

  const fetchTrades = async () => {
    try {
      const response = await apiClient.getTrades({
        status: statusFilter === 'all' ? undefined : statusFilter,
        limit: 100,
      });
      if (response.data) {
        setTrades(response.data);
      }
    } catch (error) {
      console.error('Failed to fetch trades:', error);
    } finally {
      setLoading(false);
    }
  };

  const closeTrade = async (tradeId: number) => {
    if (!confirm('Are you sure you want to close this trade?')) return;
    try {
      await apiClient.closeTrade(String(tradeId));
      // Optimistic update or wait for WS
    } catch (error) {
      console.error('Failed to close trade:', error);
      alert('Failed to close trade');
    }
  };

  const getAccountLabel = (id: number) => {
    return accounts.find(a => a.id === id)?.label || `Account #${id}`;
  };

  if (loading) {
    return <div className="text-gray-400 p-8 text-center">Loading trades...</div>;
  }

  if (trades.length === 0) {
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h2 className="text-xl font-bold text-white">Trades</h2>
          <div className="flex gap-1.5 flex-wrap">
            {(['all', 'open', 'closed', 'error'] as const).map((status) => (
              <button
                key={status}
                onClick={() => setStatusFilter(status)}
                className={cn(
                  'px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition',
                  statusFilter === status
                    ? 'bg-cyan-600 text-white'
                    : 'bg-gray-800 border border-gray-700 text-gray-400 hover:text-white'
                )}
              >
                {status}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-col items-center justify-center py-12 text-center bg-gray-800 rounded-2xl border border-gray-700">
          <div className="text-4xl mb-3">🧘</div>
          <h3 className="text-white text-lg font-medium">No {statusFilter === 'all' ? '' : statusFilter + ' '}Trades</h3>
          <p className="text-gray-400 text-sm mt-1">No trades found for the selected filter.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-bold text-white">Trades</h2>
        <div className="flex gap-1.5 flex-wrap">
          {(['all', 'open', 'closed', 'error'] as const).map((status) => (
            <button
              key={status}
              onClick={() => setStatusFilter(status)}
              className={cn(
                'px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition',
                statusFilter === status
                  ? 'bg-cyan-600 text-white'
                  : 'bg-gray-800 border border-gray-700 text-gray-400 hover:text-white'
              )}
            >
              {status}
            </button>
          ))}
        </div>
        <span className="bg-gray-700 text-gray-300 text-xs px-2 py-1 rounded-full">
          {trades.length} shown
        </span>
      </div>

      <div className="bg-gray-800 rounded-2xl border border-gray-700 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="bg-gray-750 border-b border-gray-700 text-gray-400 text-xs uppercase">
                <th className="px-5 py-3 font-medium">Symbol</th>
                <th className="px-5 py-3 font-medium">Side</th>
                <th className="px-5 py-3 font-medium">Size</th>
                <th className="px-5 py-3 font-medium">Entry</th>
                <th className="px-5 py-3 font-medium">SL / TP</th>
                <th className="px-5 py-3 font-medium">Account</th>
                <th className="px-5 py-3 font-medium">Status</th>
                <th className="px-5 py-3 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-700">
              {trades.map((trade) => (
                <tr key={trade.id} className="hover:bg-gray-750 transition-colors">
                  <td className="px-5 py-4">
                    <span className="text-white font-medium">{trade.symbol}</span>
                    <div className="text-gray-500 text-xs mt-0.5">
                      {new Date(trade.open_time).toLocaleTimeString()}
                    </div>
                  </td>
                  <td className="px-5 py-4">
                    <span className={cn(
                      "font-semibold px-2 py-0.5 rounded text-xs",
                      trade.direction === 'BUY' 
                        ? "bg-green-500/15 text-green-400" 
                        : "bg-red-500/15 text-red-400"
                    )}>
                      {trade.direction}
                    </span>
                  </td>
                  <td className="px-5 py-4 text-gray-300">
                    {trade.volume}
                  </td>
                  <td className="px-5 py-4 text-gray-300">
                    {trade.entry_price}
                  </td>
                  <td className="px-5 py-4">
                    <div className="flex flex-col gap-0.5 text-xs">
                      {trade.stop_loss ? (
                        <span className="text-red-400">SL: {trade.stop_loss}</span>
                      ) : <span className="text-gray-600">-</span>}
                      {trade.take_profit ? (
                        <span className="text-green-400">TP: {trade.take_profit}</span>
                      ) : <span className="text-gray-600">-</span>}
                    </div>
                  </td>
                  <td className="px-5 py-4 text-gray-400">
                    {getAccountLabel(trade.account_id)}
                  </td>
                  <td className="px-5 py-4">
                    <span className={cn(
                      'inline-block text-xs font-medium px-2 py-0.5 rounded-full capitalize',
                      trade.status === 'open'
                        ? 'bg-green-500/15 text-green-400'
                        : trade.status === 'closed'
                          ? 'bg-gray-600 text-gray-300'
                          : 'bg-red-500/15 text-red-400'
                    )}>
                      {trade.status}
                    </span>
                  </td>
                  <td className="px-5 py-4 text-right">
                    {trade.status === 'open' ? (
                      <button
                        onClick={() => closeTrade(trade.id)}
                        className="text-gray-400 hover:text-red-400 transition-colors text-sm font-medium"
                      >
                        Close
                      </button>
                    ) : (
                      <span className="text-gray-500 text-sm">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
