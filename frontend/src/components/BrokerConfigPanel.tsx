import { useState, useEffect } from 'react';
import { cn } from '../utils/cn';

interface BrokerConfig {
  ctrader: {
    env_configured: boolean;
    credentials: {
      client_id: boolean;
      client_secret: boolean;
      access_token: boolean;
      account_id: boolean;
    };
    host_type: string;
    db_accounts: number;
    accounts: Array<{ id: number; label: string; active: boolean }>;
  };
  metaapi: {
    env_configured: boolean;
    credentials: Record<string, any>;
    db_accounts: number;
    accounts: Array<{ id: number; label: string; type: string; active: boolean }>;
  };
}

export default function BrokerConfigPanel() {
  const [config, setConfig] = useState<BrokerConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [configuring, setConfiguring] = useState(false);
  const [message, setMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const fetchConfig = async () => {
    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');
      const response = await fetch('http://localhost:8000/brokers/config-status', {
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) throw new Error('Failed to fetch config');

      const data = await response.json();
      setConfig(data);
    } catch (error) {
      console.error('Error fetching broker config:', error);
    } finally {
      setLoading(false);
    }
  };

  const triggerAutoConfigure = async () => {
    setConfiguring(true);
    setMessage(null);

    try {
      const token = localStorage.getItem('auth_token');
      const response = await fetch('http://localhost:8000/brokers/auto-configure', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) throw new Error('Auto-configure failed');

      const data = await response.json();
      
      if (data.success) {
        setMessage({
          type: 'success',
          text: 'Brokers configured successfully! Restart backend to connect.',
        });
      } else {
        setMessage({
          type: 'error',
          text: 'No valid broker credentials found in .env',
        });
      }

      // Refresh config
      await fetchConfig();
    } catch (error) {
      setMessage({
        type: 'error',
        text: error instanceof Error ? error.message : 'Auto-configure failed',
      });
    } finally {
      setConfiguring(false);
    }
  };

  useEffect(() => {
    fetchConfig();
  }, []);

  if (loading || !config) {
    return (
      <div className="bg-gray-800 border border-gray-700 rounded-lg p-6">
        <div className="text-gray-400">Loading broker configuration...</div>
      </div>
    );
  }

  const ctraderConfigured = config.ctrader.env_configured;
  const ctraderAccounts = config.ctrader.db_accounts;
  
  const allCredsValid = Object.values(config.ctrader.credentials).every(v => v);

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-lg p-6">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-white text-lg font-semibold">🔌 Broker Configuration</h3>
          <p className="text-gray-400 text-sm mt-1">Auto-configure from .env variables</p>
        </div>
        <button
          onClick={fetchConfig}
          disabled={loading}
          className="text-gray-400 hover:text-white transition-colors"
        >
          <svg className={cn("w-5 h-5", loading && "animate-spin")} fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
        </button>
      </div>

      {/* Message */}
      {message && (
        <div className={cn(
          "mb-4 p-3 rounded-lg text-sm",
          message.type === 'success' ? "bg-green-900/30 text-green-400 border border-green-700" : "bg-red-900/30 text-red-400 border border-red-700"
        )}>
          {message.text}
        </div>
      )}

      {/* cTrader Status */}
      <div className="space-y-4">
        <div className="border border-gray-700 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-white font-medium">cTrader</h4>
            <div className={cn(
              "px-2 py-1 rounded text-xs font-medium",
              ctraderConfigured ? "bg-green-900/30 text-green-400" : "bg-gray-700 text-gray-400"
            )}>
              {ctraderConfigured ? '✅ Configured' : '⚠️ Not Configured'}
            </div>
          </div>

          {/* Credentials Check */}
          <div className="grid grid-cols-2 gap-2 mb-3">
            {Object.entries(config.ctrader.credentials).map(([key, valid]) => (
              <div key={key} className="flex items-center gap-2 text-sm">
                <span className={valid ? 'text-green-400' : 'text-gray-500'}>
                  {valid ? '✓' : '✗'}
                </span>
                <span className="text-gray-400 capitalize">{key.replace('_', ' ')}</span>
              </div>
            ))}
          </div>

          {/* Host Type */}
          <div className="text-sm text-gray-400 mb-3">
            Host: <span className="text-white">{config.ctrader.host_type || 'demo'}</span>
          </div>

          {/* Accounts */}
          <div className="text-sm">
            <div className="text-gray-400 mb-2">
              Accounts in Database: <span className="text-white">{ctraderAccounts}</span>
            </div>
            {config.ctrader.accounts.length > 0 && (
              <div className="space-y-1">
                {config.ctrader.accounts.map(acc => (
                  <div key={acc.id} className="flex items-center justify-between bg-gray-700/50 px-3 py-2 rounded">
                    <span className="text-white text-sm">{acc.label}</span>
                    <span className={cn(
                      "text-xs px-2 py-0.5 rounded",
                      acc.active ? "bg-green-900/30 text-green-400" : "bg-gray-600 text-gray-400"
                    )}>
                      {acc.active ? 'Active' : 'Inactive'}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* MetaAPI Status */}
        <div className="border border-gray-700 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-white font-medium">MetaAPI (MT4/MT5)</h4>
            <div className="px-2 py-1 rounded text-xs font-medium bg-gray-700 text-gray-400">
              ⚠️ Not Configured
            </div>
          </div>
          <div className="text-sm text-gray-400">
            Accounts in Database: <span className="text-white">{config.metaapi.db_accounts}</span>
          </div>
        </div>

        {/* Auto-Configure Button */}
        <button
          onClick={triggerAutoConfigure}
          disabled={configuring || !allCredsValid}
          className={cn(
            "w-full px-4 py-3 rounded-lg font-medium transition-colors",
            configuring || !allCredsValid
              ? "bg-gray-700 text-gray-500 cursor-not-allowed"
              : "bg-blue-600 text-white hover:bg-blue-700"
          )}
        >
          {configuring ? 'Configuring...' : allCredsValid ? '🔄 Auto-Configure from .env' : '⚠️ Invalid .env Credentials'}
        </button>

        {!allCredsValid && (
          <div className="text-sm text-gray-400 text-center">
            Add valid cTrader credentials to .env file first
          </div>
        )}
      </div>
    </div>
  );
}
