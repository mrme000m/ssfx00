import { useEffect, useState } from 'react';
import apiClient from '../services/api';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';
import { cn } from '../utils/cn';

type LogStatus = 'executed' | 'skipped' | 'error' | 'info';

interface ActivityLog {
  id: string;
  time: string;
  account: string;
  message: string;
  status: LogStatus;
}

export default function LogsView() {
  const [filter, setFilter] = useState<'all' | 'executed' | 'skipped' | 'error' | 'info'>('all');
  const [search, setSearch] = useState('');
  const [logs, setLogs] = useState<ActivityLog[]>([]);
  const [loading, setLoading] = useState(true);
  const { subscribe } = useWebSocket();

  useEffect(() => {
    const refresh = () => fetchLogs();
    const subs = [
      subscribe(WebSocketEventType.SIGNAL_RECEIVED, refresh),
      subscribe(WebSocketEventType.SIGNAL_PARSED, refresh),
      subscribe(WebSocketEventType.SIGNAL_UPDATED, refresh),
      subscribe(WebSocketEventType.TRADE_OPENED, refresh),
      subscribe(WebSocketEventType.TRADE_CLOSED, refresh),
      subscribe(WebSocketEventType.ERROR, refresh),
    ];

    return () => subs.forEach((unsub) => unsub());
  }, [subscribe]);

  const fetchLogs = async () => {
    try {
      const response = await apiClient.getActivityLogs({
        status: filter === 'all' ? undefined : filter,
        source: 'all',
        limit: 200,
      });
      const rows = response.data || [];
      setLogs(rows.map(mapApiLog));
    } catch (error) {
      console.error('Failed to fetch logs:', error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, [filter]);

  const filtered = logs.filter(l => {
    const matchFilter = filter === 'all' || l.status === filter;
    const matchSearch = l.message.toLowerCase().includes(search.toLowerCase()) ||
      l.account.toLowerCase().includes(search.toLowerCase());
    return matchFilter && matchSearch;
  });

  if (loading) {
    return <div className="text-gray-400 p-8 text-center">Loading activity logs...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-white text-2xl font-bold">Activity Logs</h1>
          <p className="text-gray-400 text-sm mt-0.5">Real-time signal and system activity across all accounts</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse" />
          <span className="text-green-400 text-xs">Live</span>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3">
        <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search logs..."
          className="flex-1 bg-gray-800 border border-gray-700 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
        <div className="flex gap-1.5 flex-wrap">
          {(['all', 'executed', 'skipped', 'error', 'info'] as const).map(f => (
            <button key={f} onClick={() => setFilter(f)}
              className={cn(
                'px-3 py-2 rounded-lg text-xs font-medium capitalize transition',
                filter === f
                  ? 'bg-cyan-600 text-white'
                  : 'bg-gray-800 border border-gray-700 text-gray-400 hover:text-white'
              )}>
              {f}
            </button>
          ))}
        </div>
      </div>

      {/* Logs Table */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl overflow-hidden">
        <div className="hidden sm:grid grid-cols-12 px-5 py-3 border-b border-gray-700 bg-gray-750">
          <p className="col-span-1 text-gray-400 text-xs font-semibold uppercase tracking-wider">Time</p>
          <p className="col-span-3 text-gray-400 text-xs font-semibold uppercase tracking-wider">Account</p>
          <p className="col-span-6 text-gray-400 text-xs font-semibold uppercase tracking-wider">Message</p>
          <p className="col-span-2 text-gray-400 text-xs font-semibold uppercase tracking-wider text-right">Status</p>
        </div>
        <div className="divide-y divide-gray-700">
          {filtered.length === 0 && (
            <div className="text-center py-10 text-gray-500 text-sm">No logs match your filter.</div>
          )}
          {filtered.map(log => (
            <div key={log.id} className="grid grid-cols-1 sm:grid-cols-12 px-5 py-3.5 hover:bg-gray-700/40 transition-colors gap-1 sm:gap-0">
              <div className="sm:col-span-1">
                <span className="text-gray-400 text-xs font-mono">{log.time}</span>
              </div>
              <div className="sm:col-span-3">
                <span className="text-gray-300 text-xs">{log.account}</span>
              </div>
              <div className="sm:col-span-6">
                <span className={cn(
                  'text-xs leading-relaxed',
                  log.status === 'error' ? 'text-red-300' : 'text-gray-200'
                )}>{log.message}</span>
              </div>
              <div className="sm:col-span-2 sm:text-right">
                <span className={cn(
                  'inline-block text-xs font-medium px-2 py-0.5 rounded-full',
                  log.status === 'executed' ? 'bg-green-500/15 text-green-400' :
                  log.status === 'skipped' ? 'bg-yellow-500/15 text-yellow-400' :
                  log.status === 'error' ? 'bg-red-500/15 text-red-400' : 'bg-gray-600 text-gray-300'
                )}>
                  {log.status}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function mapApiLog(log: any): ActivityLog {
  const status = mapLogStatus(String(log?.status || '').toLowerCase());
  const rawMessage = String(log?.message || '').replace(/\s+/g, ' ').trim();
  const message = rawMessage.length > 180 ? `${rawMessage.slice(0, 180)}…` : rawMessage || '(empty message)';
  const when = log?.timestamp ? new Date(log.timestamp) : new Date();
  const accountLabel = String(log?.account_label || '').trim();

  return {
    id: String(log?.id || `${when.getTime()}-${Math.random().toString(36).slice(2, 8)}`),
    time: when.toLocaleTimeString(),
    account: accountLabel || 'System',
    message,
    status,
  };
}

function mapLogStatus(status: string): LogStatus {
  switch (status) {
    case 'executed':
      return 'executed';
    case 'skipped':
      return 'skipped';
    case 'error':
      return 'error';
    default:
      return 'info';
  }
}
