/**
 * Risk Settings Panel
 * 
 * Allows users to configure default risk parameters per account.
 * Integrated into SettingsView for centralized risk management.
 */

import { useState, useEffect } from 'react';
import { cn } from '../utils/cn';
import apiClient from '../services/api';

interface Account {
  id: number;
  label: string;
  type: string;
  balance: number;
  currency: string;
  leverage: number;
  risk_per_trade_usd: number;
  risk_per_trade_percent: number;
  max_daily_risk_usd?: number;
  max_concurrent_trades: number;
  use_dynamic_sizing: boolean;
}

interface RiskSettingsPanelProps {
  accounts: Account[];
  onUpdate: () => void;
}

export default function RiskSettingsPanel({ accounts, onUpdate }: RiskSettingsPanelProps) {
  const [selectedAccount, setSelectedAccount] = useState<Account | null>(null);
  const [riskUsd, setRiskUsd] = useState(2.0);
  const [riskPercent, setRiskPercent] = useState(2.0);
  const [maxDailyRisk, setMaxDailyRisk] = useState<number | undefined>();
  const [maxTrades, setMaxTrades] = useState(5);
  const [useDynamic, setUseDynamic] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (accounts.length > 0 && !selectedAccount) {
      setSelectedAccount(accounts[0]);
    }
  }, [accounts]);

  useEffect(() => {
    if (selectedAccount) {
      setRiskUsd(selectedAccount.risk_per_trade_usd || 2.0);
      setRiskPercent(selectedAccount.risk_per_trade_percent || 2.0);
      setMaxDailyRisk(selectedAccount.max_daily_risk_usd);
      setMaxTrades(selectedAccount.max_concurrent_trades || 5);
      setUseDynamic(selectedAccount.use_dynamic_sizing || false);
    }
  }, [selectedAccount]);

  const handleSave = async () => {
    if (!selectedAccount) return;

    setSaving(true);
    setSaved(false);

    try {
      await apiClient.patch(`/accounts/${selectedAccount.id}/risk-settings`, {
        risk_per_trade_usd: riskUsd,
        risk_per_trade_percent: riskPercent,
        max_daily_risk_usd: maxDailyRisk,
        max_concurrent_trades: maxTrades,
        use_dynamic_sizing: useDynamic,
      });

      setSaved(true);
      onUpdate();
      setTimeout(() => setSaved(false), 2000);
    } catch (error) {
      console.error('Failed to save risk settings:', error);
    } finally {
      setSaving(false);
    }
  };

  const getRiskZoneColor = (percent: number) => {
    if (percent <= 2) return 'text-green-400';
    if (percent <= 5) return 'text-yellow-400';
    if (percent <= 8) return 'text-orange-400';
    return 'text-red-400';
  };

  if (!selectedAccount) {
    return (
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5">
        <p className="text-gray-400">No accounts available. Please add an account first.</p>
      </div>
    );
  }

  const accountRiskPercent = selectedAccount.balance > 0 
    ? (riskUsd / selectedAccount.balance) * 100 
    : 0;

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-5">
      <div>
        <h2 className="text-white font-semibold text-lg">Risk Management Settings</h2>
        <p className="text-gray-400 text-sm mt-1">Configure default risk parameters for each account</p>
      </div>

      {/* Account Selector */}
      <div>
        <label className="text-gray-300 text-xs font-medium block mb-2">Select Account</label>
        <select
          value={selectedAccount.id}
          onChange={(e) => {
            const account = accounts.find(a => a.id === parseInt(e.target.value));
            if (account) setSelectedAccount(account);
          }}
          className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
        >
          {accounts.map(account => (
            <option key={account.id} value={account.id}>
              {account.label} - {account.type.toUpperCase()} ({account.currency} {account.balance?.toFixed(2) || '0.00'})
            </option>
          ))}
        </select>
      </div>

      {/* Account Info */}
      <div className="grid grid-cols-3 gap-3">
        <div className="bg-gray-700/50 rounded-lg p-3">
          <p className="text-xs text-gray-400">Balance</p>
          <p className="text-lg font-semibold text-white">
            {selectedAccount.currency} {selectedAccount.balance?.toFixed(2) || '0.00'}
          </p>
        </div>
        <div className="bg-gray-700/50 rounded-lg p-3">
          <p className="text-xs text-gray-400">Leverage</p>
          <p className="text-lg font-semibold text-white">{selectedAccount.leverage || 50}:1</p>
        </div>
        <div className="bg-gray-700/50 rounded-lg p-3">
          <p className="text-xs text-gray-400">Currency</p>
          <p className="text-lg font-semibold text-white">{selectedAccount.currency || 'USD'}</p>
        </div>
      </div>

      {/* Risk per Trade (USD) */}
      <div>
        <div className="flex justify-between items-center mb-2">
          <label className="text-gray-300 text-sm font-medium">Risk per Trade (USD)</label>
          <span className={cn("text-sm font-medium", getRiskZoneColor(accountRiskPercent))}>
            {accountRiskPercent.toFixed(2)}% of account
          </span>
        </div>
        <input
          type="number"
          value={riskUsd}
          onChange={(e) => setRiskUsd(parseFloat(e.target.value) || 0)}
          step={0.5}
          min={0.5}
          max={selectedAccount.balance * 0.1}
          className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
        />
        <p className="text-xs text-gray-500 mt-1">
          Recommended: {selectedAccount.currency} {(selectedAccount.balance * 0.02).toFixed(2)} (2% of balance)
        </p>
      </div>

      {/* Risk per Trade (Percent) */}
      <div>
        <label className="text-gray-300 text-sm font-medium block mb-2">Risk per Trade (%)</label>
        <input
          type="number"
          value={riskPercent}
          onChange={(e) => setRiskPercent(parseFloat(e.target.value) || 0)}
          step={0.5}
          min={0.5}
          max={10}
          className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
        />
        <p className="text-xs text-gray-500 mt-1">
          Alternative to USD risk. 2% is conservative, 5% is moderate, 10% is aggressive.
        </p>
      </div>

      {/* Max Daily Risk */}
      <div>
        <label className="text-gray-300 text-sm font-medium block mb-2">
          Max Daily Risk (USD) <span className="text-gray-500">(Optional)</span>
        </label>
        <input
          type="number"
          value={maxDailyRisk || ''}
          onChange={(e) => setMaxDailyRisk(e.target.value ? parseFloat(e.target.value) : undefined)}
          placeholder="Leave empty for no limit"
          className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
        />
        <p className="text-xs text-gray-500 mt-1">
          Stop trading after reaching this daily risk threshold. Resets at midnight UTC.
        </p>
      </div>

      {/* Max Concurrent Trades */}
      <div>
        <label className="text-gray-300 text-sm font-medium block mb-2">Max Concurrent Trades</label>
        <input
          type="number"
          value={maxTrades}
          onChange={(e) => setMaxTrades(parseInt(e.target.value) || 1)}
          min={1}
          max={20}
          className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
        />
        <p className="text-xs text-gray-500 mt-1">
          Maximum number of open positions at any time.
        </p>
      </div>

      {/* Dynamic Position Sizing */}
      <div className="flex items-center justify-between bg-gray-700/30 rounded-xl p-4">
        <div>
          <p className="text-gray-200 text-sm font-medium">Use Dynamic Position Sizing</p>
          <p className="text-gray-500 text-xs mt-1">
            Automatically calculate lot size based on USD risk and stop loss distance
          </p>
        </div>
        <label className="relative inline-flex items-center cursor-pointer">
          <input
            type="checkbox"
            checked={useDynamic}
            onChange={(e) => setUseDynamic(e.target.checked)}
            className="sr-only peer"
          />
          <div className="w-11 h-6 bg-gray-600 peer-checked:bg-cyan-500 rounded-full transition-colors after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:after:translate-x-5" />
        </label>
      </div>

      {/* Info Box */}
      <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-4">
        <p className="text-blue-300 text-sm">
          <strong>ℹ️ How it works:</strong> When dynamic sizing is enabled, the system will automatically
          calculate the optimal lot size for each signal based on your risk settings and the signal's
          stop loss distance. This ensures consistent risk per trade regardless of symbol or stop loss size.
        </p>
      </div>

      {/* Save Button */}
      <div className="flex justify-end pt-2">
        <button
          onClick={handleSave}
          disabled={saving}
          className={cn(
            'px-6 py-2.5 rounded-xl text-sm font-semibold transition shadow-lg',
            saved
              ? 'bg-green-500 text-white shadow-green-500/25'
              : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white shadow-blue-500/25 hover:opacity-90',
            saving && 'opacity-50 cursor-not-allowed'
          )}
        >
          {saving ? 'Saving...' : saved ? '✓ Saved!' : 'Save Risk Settings'}
        </button>
      </div>
    </div>
  );
}
