import { useState } from 'react';
import { useApi } from '../hooks/useApi';

interface BrokerSyncPanelProps {
  accountId: number;
}

export default function BrokerSyncPanel({ accountId }: BrokerSyncPanelProps) {
  const api = useApi();
  const [syncing, setSyncing] = useState(false);
  const [lastSync, setLastSync] = useState<string | null>(null);
  const [syncResult, setSyncResult] = useState<{ symbols_synced: number; account_info_updated: boolean } | null>(null);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const result = await api.syncBrokerAccount(accountId);
      setSyncResult(result);
      setLastSync(new Date().toLocaleString());
    } catch (error) {
      console.error('Sync failed:', error);
      alert('Failed to sync broker data');
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-white text-sm font-semibold">Broker Data Sync</h3>
          <p className="text-gray-400 text-xs">Sync account info & symbols from broker</p>
        </div>
        <button
          onClick={handleSync}
          disabled={syncing}
          className="text-xs bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-400 px-3 py-2 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {syncing ? '⟳ Syncing...' : '↻ Sync Now'}
        </button>
      </div>

      {syncResult && (
        <div className="bg-gray-700/50 rounded-lg p-3 text-xs space-y-1">
          <div className="flex items-center justify-between text-gray-300">
            <span>Symbols Synced:</span>
            <span className="text-cyan-400 font-semibold">{syncResult.symbols_synced}</span>
          </div>
          <div className="flex items-center justify-between text-gray-300">
            <span>Account Updated:</span>
            <span className={syncResult.account_info_updated ? 'text-green-400' : 'text-gray-400'}>
              {syncResult.account_info_updated ? '✓ Yes' : '- No'}
            </span>
          </div>
          {lastSync && (
            <div className="text-gray-400 text-[10px] pt-1 border-t border-gray-600">
              Last synced: {lastSync}
            </div>
          )}
        </div>
      )}

      <div className="text-gray-500 text-[10px]">
        ℹ️ Auto-sync runs every 6 hours in background
      </div>
    </div>
  );
}
