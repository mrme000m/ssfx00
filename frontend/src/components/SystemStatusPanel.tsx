import { useEffect, useState } from 'react';
import { cn } from '../utils/cn';

interface DatabaseInfo {
  type: string;
  status: string;
  info?: {
    version: string;
    database: string;
  };
}

interface ExternalAPI {
  connected?: boolean;
  configured?: boolean;
  status: string;
  required: boolean;
  accounts?: number;
}

interface HealthData {
  status: string;
  version: string;
  database: DatabaseInfo;
  external_apis: {
    telegram: ExternalAPI;
    ctrader: ExternalAPI;
    metaapi: ExternalAPI;
    gemini: ExternalAPI;
  };
  ws_clients: number;
}

export default function SystemStatusPanel() {
  const [healthData, setHealthData] = useState<HealthData | null>(null);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    fetchHealth();
    const interval = setInterval(fetchHealth, 10000); // Refresh every 10s
    return () => clearInterval(interval);
  }, []);

  const fetchHealth = async () => {
    try {
      const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
      const response = await fetch(`${baseUrl}/health`);
      if (response.ok) {
        const data = await response.json();
        setHealthData(data);
      }
    } catch (error) {
      console.error('Health check failed:', error);
    } finally {
      setLoading(false);
    }
  };

  if (loading || !healthData) {
    return (
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-4">
        <div className="flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-yellow-400 animate-pulse" />
          <span className="text-gray-400 text-sm">Checking backend status...</span>
        </div>
      </div>
    );
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'online':
      case 'connected':
      case 'configured':
        return 'text-green-400';
      case 'disconnected':
      case 'not_configured':
        return 'text-yellow-400';
      case 'offline':
      case 'error':
        return 'text-red-400';
      default:
        return 'text-gray-400';
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'online':
      case 'connected':
      case 'configured':
        return '✅';
      case 'disconnected':
      case 'not_configured':
        return '⚠️';
      case 'offline':
      case 'error':
        return '❌';
      default:
        return '❓';
    }
  };

  const dbIcon = healthData.database.type === 'postgresql' ? '🐘' : '📦';
  const dbColor = healthData.database.status === 'online' ? 'text-green-400' : 'text-red-400';

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-2xl overflow-hidden">
      {/* Compact Header */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full p-4 flex items-center justify-between hover:bg-gray-750 transition-colors"
      >
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <span className="text-xl">{dbIcon}</span>
            <div className="text-left">
              <div className="flex items-center gap-2">
                <span className="text-white font-semibold text-sm">
                  {healthData.database.type === 'postgresql' ? 'PostgreSQL' : 'SQLite'} Database
                </span>
                <span className={cn('text-xs font-medium', dbColor)}>
                  {healthData.database.status}
                </span>
              </div>
              <p className="text-gray-400 text-xs">
                {healthData.database.info?.database || 'Unknown'}
              </p>
            </div>
          </div>
          
          <div className="hidden sm:flex items-center gap-2 ml-4">
            {Object.entries(healthData.external_apis).map(([key, api]) => (
              <div
                key={key}
                className="flex items-center gap-1 px-2 py-1 rounded-lg bg-gray-900/50"
                title={`${key}: ${api.status}`}
              >
                <span className="text-xs">{getStatusIcon(api.status)}</span>
                <span className="text-xs text-gray-400 capitalize">{key}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-gray-500 text-xs">v{healthData.version}</span>
          <svg
            className={cn('w-5 h-5 text-gray-400 transition-transform', expanded && 'rotate-180')}
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
          </svg>
        </div>
      </button>

      {/* Expanded Details */}
      {expanded && (
        <div className="border-t border-gray-700 p-4 space-y-4">
          {/* Database Details */}
          <div>
            <h3 className="text-white font-semibold text-sm mb-2">Database</h3>
            <div className="bg-gray-900/50 rounded-lg p-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-gray-400 text-xs">Type</span>
                <span className="text-white text-xs font-medium">
                  {healthData.database.type === 'postgresql' ? 'PostgreSQL' : 'SQLite'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-gray-400 text-xs">Status</span>
                <span className={cn('text-xs font-medium', dbColor)}>
                  {healthData.database.status}
                </span>
              </div>
              {healthData.database.info && (
                <>
                  <div className="flex items-center justify-between">
                    <span className="text-gray-400 text-xs">Version</span>
                    <span className="text-white text-xs font-mono">
                      {healthData.database.info.version.substring(0, 50)}...
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-gray-400 text-xs">Database</span>
                    <span className="text-white text-xs font-mono">
                      {healthData.database.info.database}
                    </span>
                  </div>
                </>
              )}
            </div>
          </div>

          {/* External APIs */}
          <div>
            <h3 className="text-white font-semibold text-sm mb-2">External Services</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {Object.entries(healthData.external_apis).map(([key, api]) => (
                <div
                  key={key}
                  className={cn(
                    'bg-gray-900/50 rounded-lg p-3 border',
                    api.required && (api.status === 'disconnected' || api.status === 'not_configured')
                      ? 'border-yellow-500/30'
                      : 'border-transparent'
                  )}
                >
                  <div className="flex items-center justify-between mb-2">
                    <div className="flex items-center gap-2">
                      <span className="text-sm">{getStatusIcon(api.status)}</span>
                      <span className="text-white text-sm font-medium capitalize">{key}</span>
                    </div>
                    {api.required && (
                      <span className="text-xs px-1.5 py-0.5 rounded bg-orange-500/20 text-orange-400">
                        Required
                      </span>
                    )}
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-gray-400 text-xs">Status</span>
                      <span className={cn('text-xs font-medium', getStatusColor(api.status))}>
                        {api.status.replace('_', ' ')}
                      </span>
                    </div>
                    {api.accounts !== undefined && (
                      <div className="flex items-center justify-between">
                        <span className="text-gray-400 text-xs">Accounts</span>
                        <span className="text-white text-xs">{api.accounts}</span>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Additional Info */}
          <div className="flex items-center justify-between pt-2 border-t border-gray-700">
            <span className="text-gray-400 text-xs">WebSocket Clients</span>
            <span className="text-white text-xs font-medium">{healthData.ws_clients}</span>
          </div>
        </div>
      )}
    </div>
  );
}
