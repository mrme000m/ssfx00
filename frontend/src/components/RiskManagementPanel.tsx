/**
 * Risk Management Panel Component
 * 
 * Displays and manages risk configuration for trading accounts:
 * - Account risk status (balance, equity, margin)
 * - Position size calculator
 * - Risk limits configuration
 * - Daily drawdown monitoring
 */

import React, { useState, useEffect } from 'react';
import { useApi } from '../hooks/useApi';

interface AccountRiskStatus {
  account_id: number;
  account_label: string;
  balance: number;
  equity: number;
  margin_used: number;
  free_margin: number;
  margin_level: number;
  max_risk_per_trade_usd: number;
  max_daily_loss_usd: number;
  open_trades_count: number;
  daily_pnl: number;
  daily_drawdown_percent: number;
  can_trade: boolean;
  reason_if_blocked?: string;
}

interface PositionSizeRequest {
  account_id: number;
  symbol: string;
  direction: 'BUY' | 'SELL';
  entry_price: number;
  stop_loss: number;
  take_profit?: number;
  risk_percent_override?: number;
}

interface PositionSizeResult {
  recommended_lot_size: number;
  risk_amount_usd: number;
  risk_percent: number;
  margin_required: number;
  stop_loss_pips: number;
  pip_value: number;
  is_valid: boolean;
  warnings: string[];
}

export const RiskManagementPanel: React.FC = () => {
  const api = useApi();
  const [accountStatuses, setAccountStatuses] = useState<AccountRiskStatus[]>([]);
  const [selectedAccount, setSelectedAccount] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Position size calculator state
  const [calculator, setCalculator] = useState<PositionSizeRequest>({
    account_id: 0,
    symbol: 'EURUSD',
    direction: 'BUY',
    entry_price: 1.1000,
    stop_loss: 1.0950,
    take_profit: 1.1100,
    risk_percent_override: 2.0,
  });
  const [calculatorResult, setCalculatorResult] = useState<PositionSizeResult | null>(null);

  // Load account risk statuses
  const loadAccountStatuses = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.get<AccountRiskStatus[]>('/risk/account-status');
      setAccountStatuses(response.data);
      if (response.data.length > 0 && !selectedAccount) {
        setSelectedAccount(response.data[0].account_id);
        setCalculator(prev => ({ ...prev, account_id: response.data[0].account_id }));
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load account statuses');
    } finally {
      setLoading(false);
    }
  };

  // Calculate position size
  const calculatePositionSize = async () => {
    if (!calculator.account_id) return;
    
    setLoading(true);
    setError(null);
    try {
      const response = await api.post<PositionSizeResult>('/risk/calculate-position-size', calculator);
      setCalculatorResult(response.data);
    } catch (err: any) {
      setError(err.message || 'Failed to calculate position size');
      setCalculatorResult(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAccountStatuses();
    const interval = setInterval(loadAccountStatuses, 30000); // Refresh every 30s
    return () => clearInterval(interval);
  }, []);

  const formatCurrency = (value: number): string => {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(value);
  };

  const formatPercent = (value: number): string => {
    return `${value.toFixed(2)}%`;
  };

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <h2 className="text-2xl font-bold">Risk Management</h2>
        <button
          onClick={loadAccountStatuses}
          className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700"
          disabled={loading}
        >
          {loading ? 'Refreshing...' : 'Refresh'}
        </button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded">
          {error}
        </div>
      )}

      {/* Account Risk Status Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {accountStatuses.map((account) => (
          <div
            key={account.account_id}
            className={`border rounded-lg p-4 ${
              !account.can_trade ? 'border-red-400 bg-red-50' : 'border-gray-200 bg-white'
            }`}
          >
            <div className="flex justify-between items-start mb-3">
              <h3 className="font-semibold text-lg">{account.account_label}</h3>
              {account.can_trade ? (
                <span className="px-2 py-1 bg-green-100 text-green-700 text-xs rounded">Active</span>
              ) : (
                <span className="px-2 py-1 bg-red-100 text-red-700 text-xs rounded">Blocked</span>
              )}
            </div>

            {!account.can_trade && account.reason_if_blocked && (
              <div className="mb-3 text-sm text-red-600 bg-red-100 p-2 rounded">
                {account.reason_if_blocked}
              </div>
            )}

            <div className="space-y-2 text-sm">
              <div className="flex justify-between">
                <span className="text-gray-600">Balance:</span>
                <span className="font-semibold">{formatCurrency(account.balance)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-600">Equity:</span>
                <span className="font-semibold">{formatCurrency(account.equity)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-600">Free Margin:</span>
                <span className="font-semibold">{formatCurrency(account.free_margin)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-600">Margin Level:</span>
                <span className={`font-semibold ${account.margin_level < 100 ? 'text-red-600' : 'text-green-600'}`}>
                  {formatPercent(account.margin_level)}
                </span>
              </div>
              <div className="border-t pt-2 mt-2">
                <div className="flex justify-between">
                  <span className="text-gray-600">Open Trades:</span>
                  <span className="font-semibold">{account.open_trades_count}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-600">Daily P&L:</span>
                  <span className={`font-semibold ${account.daily_pnl >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                    {formatCurrency(account.daily_pnl)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-600">Daily DD:</span>
                  <span className={`font-semibold ${account.daily_drawdown_percent > 3 ? 'text-red-600' : 'text-gray-900'}`}>
                    {formatPercent(account.daily_drawdown_percent)}
                  </span>
                </div>
              </div>
              <div className="border-t pt-2 mt-2 bg-blue-50 -mx-4 -mb-4 px-4 py-2 rounded-b-lg">
                <div className="flex justify-between text-xs">
                  <span className="text-gray-600">Max Risk/Trade:</span>
                  <span className="font-semibold">{formatCurrency(account.max_risk_per_trade_usd)}</span>
                </div>
                <div className="flex justify-between text-xs">
                  <span className="text-gray-600">Max Daily Loss:</span>
                  <span className="font-semibold">{formatCurrency(account.max_daily_loss_usd)}</span>
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Position Size Calculator */}
      <div className="border rounded-lg p-6 bg-white">
        <h3 className="text-xl font-semibold mb-4">Position Size Calculator</h3>
        
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Account</label>
            <select
              value={calculator.account_id}
              onChange={(e) => setCalculator({ ...calculator, account_id: parseInt(e.target.value) })}
              className="w-full border rounded px-3 py-2"
            >
              <option value={0}>Select Account</option>
              {accountStatuses.map(acc => (
                <option key={acc.account_id} value={acc.account_id}>{acc.account_label}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Symbol</label>
            <input
              type="text"
              value={calculator.symbol}
              onChange={(e) => setCalculator({ ...calculator, symbol: e.target.value.toUpperCase() })}
              className="w-full border rounded px-3 py-2"
              placeholder="EURUSD"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Direction</label>
            <select
              value={calculator.direction}
              onChange={(e) => setCalculator({ ...calculator, direction: e.target.value as 'BUY' | 'SELL' })}
              className="w-full border rounded px-3 py-2"
            >
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Risk %</label>
            <input
              type="number"
              step="0.1"
              min="0.1"
              max="10"
              value={calculator.risk_percent_override || 2.0}
              onChange={(e) => setCalculator({ ...calculator, risk_percent_override: parseFloat(e.target.value) })}
              className="w-full border rounded px-3 py-2"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Entry Price</label>
            <input
              type="number"
              step="0.00001"
              value={calculator.entry_price}
              onChange={(e) => setCalculator({ ...calculator, entry_price: parseFloat(e.target.value) })}
              className="w-full border rounded px-3 py-2"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Stop Loss</label>
            <input
              type="number"
              step="0.00001"
              value={calculator.stop_loss}
              onChange={(e) => setCalculator({ ...calculator, stop_loss: parseFloat(e.target.value) })}
              className="w-full border rounded px-3 py-2"
            />
          </div>
        </div>

        <button
          onClick={calculatePositionSize}
          className="w-full bg-blue-600 text-white py-2 px-4 rounded hover:bg-blue-700 disabled:bg-gray-400"
          disabled={loading || !calculator.account_id}
        >
          Calculate Position Size
        </button>

        {/* Calculator Result */}
        {calculatorResult && (
          <div className="mt-6 border-t pt-4">
            <h4 className="font-semibold text-lg mb-3">Calculation Result</h4>
            
            {calculatorResult.warnings.length > 0 && (
              <div className="mb-3 bg-yellow-50 border border-yellow-200 text-yellow-800 px-3 py-2 rounded text-sm">
                {calculatorResult.warnings.map((warning, idx) => (
                  <div key={idx}>⚠️ {warning}</div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <div className="bg-green-50 border border-green-200 rounded p-3">
                <div className="text-sm text-gray-600">Recommended Lot Size</div>
                <div className="text-2xl font-bold text-green-700">{calculatorResult.recommended_lot_size.toFixed(2)}</div>
              </div>

              <div className="bg-blue-50 border border-blue-200 rounded p-3">
                <div className="text-sm text-gray-600">Risk Amount</div>
                <div className="text-2xl font-bold text-blue-700">{formatCurrency(calculatorResult.risk_amount_usd)}</div>
                <div className="text-xs text-gray-600">{formatPercent(calculatorResult.risk_percent)}</div>
              </div>

              <div className="bg-purple-50 border border-purple-200 rounded p-3">
                <div className="text-sm text-gray-600">Margin Required</div>
                <div className="text-2xl font-bold text-purple-700">{formatCurrency(calculatorResult.margin_required)}</div>
              </div>

              <div className="bg-gray-50 border border-gray-200 rounded p-3">
                <div className="text-sm text-gray-600">Stop Loss</div>
                <div className="text-2xl font-bold text-gray-700">{calculatorResult.stop_loss_pips.toFixed(1)}</div>
                <div className="text-xs text-gray-600">pips</div>
              </div>
            </div>

            {!calculatorResult.is_valid && (
              <div className="mt-3 bg-red-50 border border-red-200 text-red-700 px-3 py-2 rounded text-sm">
                ❌ Position size calculation is invalid. Check warnings above.
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
