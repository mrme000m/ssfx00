import { useState, useEffect } from 'react';
import apiClient from '../services/api';

interface ReplayStats {
  total_signals: number;
  verified_count: number;
  win_count: number;
  loss_count: number;
  win_rate: number;
  avg_pips_per_trade: number;
  total_pips: number;
  period_days: number;
}

interface SignalReplayPanelProps {
  onRefresh?: () => void;
}

export default function SignalReplayPanel({ onRefresh }: SignalReplayPanelProps) {
  const [stats, setStats] = useState<ReplayStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [replaying, setReplaying] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const fetchStats = async () => {
    setLoading(true);
    try {
      const response = await apiClient.getReplayStats(30);
      if (response.error) {
        throw new Error(response.error);
      }
      setStats(response.data ?? null);
    } catch (error) {
      console.error('Failed to fetch replay stats:', error);
    } finally {
      setLoading(false);
    }
  };

  const replayBatch = async (limit: number) => {
    setReplaying(true);
    try {
      const response = await apiClient.replaySignalsBatch(limit);
      if (response.error) {
        throw new Error(response.error);
      }
      
      // Wait a bit then refresh stats
      setTimeout(() => {
        void fetchStats();
        onRefresh?.();
      }, 2000);
    } catch (error) {
      console.error('Failed to replay signals:', error);
    } finally {
      setReplaying(false);
    }
  };

  useEffect(() => {
    fetchStats();
  }, []);

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-purple-500/10 flex items-center justify-center">
            <span className="text-2xl">🔄</span>
          </div>
          <div>
            <h3 className="text-white font-semibold">Signal Replay & Verification</h3>
            <p className="text-gray-400 text-xs">Validate historical signal accuracy</p>
          </div>
        </div>
        
        <button
          onClick={() => setExpanded(!expanded)}
          className="text-gray-400 hover:text-white transition"
        >
          {expanded ? '▼' : '▶'}
        </button>
      </div>

      {/* Quick Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
        <div className="bg-gray-800/50 rounded-lg p-3">
          <div className="text-gray-400 text-xs mb-1">Total Signals</div>
          <div className="text-white text-xl font-bold">
            {loading ? '...' : stats?.total_signals || 0}
          </div>
        </div>

        <div className="bg-gray-800/50 rounded-lg p-3">
          <div className="text-gray-400 text-xs mb-1">Verified</div>
          <div className="text-white text-xl font-bold">
            {loading ? '...' : stats?.verified_count || 0}
          </div>
        </div>

        <div className="bg-gray-800/50 rounded-lg p-3">
          <div className="text-gray-400 text-xs mb-1">Win Rate</div>
          <div className={`text-xl font-bold ${
            (stats?.win_rate || 0) >= 60 ? 'text-green-400' : 
            (stats?.win_rate || 0) >= 40 ? 'text-yellow-400' : 'text-red-400'
          }`}>
            {loading ? '...' : `${stats?.win_rate || 0}%`}
          </div>
        </div>

        <div className="bg-gray-800/50 rounded-lg p-3">
          <div className="text-gray-400 text-xs mb-1">Avg Pips</div>
          <div className={`text-xl font-bold ${
            (stats?.avg_pips_per_trade || 0) > 0 ? 'text-green-400' : 'text-red-400'
          }`}>
            {loading ? '...' : (stats?.avg_pips_per_trade || 0).toFixed(1)}
          </div>
        </div>
      </div>

      {/* Actions */}
      <div className="flex gap-2 flex-wrap">
        <button
          onClick={() => fetchStats()}
          disabled={loading}
          className="px-4 py-2 bg-gray-800 hover:bg-gray-700 text-white rounded-lg text-sm font-medium transition disabled:opacity-50"
        >
          {loading ? 'Loading...' : 'Refresh Stats'}
        </button>

        <button
          onClick={() => replayBatch(50)}
          disabled={replaying}
          className="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-lg text-sm font-medium transition disabled:opacity-50"
        >
          {replaying ? 'Replaying...' : 'Replay 50'}
        </button>

        <button
          onClick={() => replayBatch(100)}
          disabled={replaying}
          className="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-lg text-sm font-medium transition disabled:opacity-50"
        >
          {replaying ? 'Replaying...' : 'Replay 100'}
        </button>

        <button
          onClick={() => replayBatch(500)}
          disabled={replaying}
          className="px-4 py-2 bg-purple-600 hover:bg-purple-700 text-white rounded-lg text-sm font-medium transition disabled:opacity-50"
        >
          {replaying ? 'Replaying...' : 'Replay All (500)'}
        </button>
      </div>

      {/* Expanded Details */}
      {expanded && stats && (
        <div className="mt-4 pt-4 border-t border-gray-800 space-y-3">
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <span className="text-gray-400">Win Count:</span>
              <span className="text-green-400 ml-2 font-semibold">{stats.win_count}</span>
            </div>
            <div>
              <span className="text-gray-400">Loss Count:</span>
              <span className="text-red-400 ml-2 font-semibold">{stats.loss_count}</span>
            </div>
            <div>
              <span className="text-gray-400">Total Pips:</span>
              <span className={`ml-2 font-semibold ${stats.total_pips > 0 ? 'text-green-400' : 'text-red-400'}`}>
                {stats.total_pips > 0 ? '+' : ''}{stats.total_pips.toFixed(1)}
              </span>
            </div>
            <div>
              <span className="text-gray-400">Period:</span>
              <span className="text-white ml-2 font-semibold">{stats.period_days} days</span>
            </div>
          </div>

          <div className="bg-gray-800/30 rounded p-3 text-xs text-gray-400">
            💡 <span className="font-medium">Tip:</span> Replay validates signals against historical price data
            to measure accuracy. Use this to identify high-quality signal sources before live trading.
          </div>
        </div>
      )}
    </div>
  );
}
