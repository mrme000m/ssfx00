import React, { useState, useEffect, useCallback } from 'react';
import { useApi } from '../hooks/useApi';

interface CalculationResult {
  symbol: string;
  account_currency: string;
  entry_price: number;
  stop_loss_price: number;
  stop_loss_pips: number;
  pip_value_per_lot: number;
  pip_size: number;
  lot_size: number;
  risk_usd: number;
  risk_percent?: number;
  account_equity?: number;
  calculation_steps: string;
}

interface PositionSizeCalculatorProps {
  accountId?: number;
  initialSymbol?: string;
  onCalculated?: (result: CalculationResult) => void;
}

type CalculationMode = 'risk_usd' | 'lot_size' | 'risk_percent';

export const PositionSizeCalculator: React.FC<PositionSizeCalculatorProps> = ({
  accountId,
  initialSymbol = 'EURUSD',
  onCalculated,
}) => {
  const api = useApi();

  // Input mode
  const [mode, setMode] = useState<CalculationMode>('risk_usd');

  // Core inputs (always needed)
  const [symbol, setSymbol] = useState(initialSymbol);
  const [entryPrice, setEntryPrice] = useState<string>('');
  const [stopLossPrice, setStopLossPrice] = useState<string>('');
  const [accountCurrency, setAccountCurrency] = useState('USD');

  // Variable inputs (depends on mode)
  const [riskUsd, setRiskUsd] = useState<string>('100');
  const [lotSize, setLotSize] = useState<string>('0.01');
  const [riskPercent, setRiskPercent] = useState<string>('2');
  const [accountEquity, setAccountEquity] = useState<string>('10000');

  // Calculation result
  const [result, setResult] = useState<CalculationResult | null>(null);
  const [isCalculating, setIsCalculating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showBreakdown, setShowBreakdown] = useState(false);

  // Load account defaults
  useEffect(() => {
    if (accountId) {
      api
        .get(`/calculator/account/${accountId}/defaults`)
        .then((data) => {
          setAccountCurrency(data.account_currency || 'USD');
          setAccountEquity(String(data.account_equity || 10000));
          setRiskPercent(String(data.risk_percent || 2));
        })
        .catch((err) => {
          console.error('Failed to load account defaults:', err);
        });
    }
  }, [accountId, api]);

  // Auto-calculate on input change (debounced)
  useEffect(() => {
    const timer = setTimeout(() => {
      if (canCalculate()) {
        performCalculation();
      }
    }, 500); // 500ms debounce

    return () => clearTimeout(timer);
  }, [symbol, entryPrice, stopLossPrice, riskUsd, lotSize, riskPercent, accountEquity, mode, accountCurrency]);

  const canCalculate = (): boolean => {
    const hasBasicInputs = symbol && entryPrice && stopLossPrice;
    if (!hasBasicInputs) return false;

    const entry = parseFloat(entryPrice);
    const sl = parseFloat(stopLossPrice);
    if (isNaN(entry) || isNaN(sl) || entry === sl) return false;

    if (mode === 'risk_usd') {
      const risk = parseFloat(riskUsd);
      return !isNaN(risk) && risk > 0;
    } else if (mode === 'lot_size') {
      const lots = parseFloat(lotSize);
      return !isNaN(lots) && lots > 0;
    } else if (mode === 'risk_percent') {
      const percent = parseFloat(riskPercent);
      const equity = parseFloat(accountEquity);
      return !isNaN(percent) && percent > 0 && !isNaN(equity) && equity > 0;
    }

    return false;
  };

  const performCalculation = useCallback(async () => {
    if (!canCalculate()) return;

    setIsCalculating(true);
    setError(null);

    try {
      let endpoint = '';
      let payload: any = {
        symbol: symbol.toUpperCase(),
        entry_price: parseFloat(entryPrice),
        stop_loss_price: parseFloat(stopLossPrice),
        account_currency: accountCurrency,
      };

      if (mode === 'risk_usd') {
        endpoint = '/calculator/from-risk-usd';
        payload.risk_usd = parseFloat(riskUsd);
      } else if (mode === 'lot_size') {
        endpoint = '/calculator/from-lot-size';
        payload.lot_size = parseFloat(lotSize);
        payload.account_equity = parseFloat(accountEquity) || null;
      } else if (mode === 'risk_percent') {
        endpoint = '/calculator/from-risk-percent';
        payload.risk_percent = parseFloat(riskPercent);
        payload.account_equity = parseFloat(accountEquity);
      }

      const data = await api.post<CalculationResult>(endpoint, payload);
      setResult(data);

      // Update other fields based on result
      if (mode === 'risk_usd') {
        setLotSize(data.lot_size.toFixed(2));
        if (data.risk_percent) {
          setRiskPercent(data.risk_percent.toFixed(2));
        }
      } else if (mode === 'lot_size') {
        setRiskUsd(data.risk_usd.toFixed(2));
        if (data.risk_percent) {
          setRiskPercent(data.risk_percent.toFixed(2));
        }
      } else if (mode === 'risk_percent') {
        setRiskUsd(data.risk_usd.toFixed(2));
        setLotSize(data.lot_size.toFixed(2));
      }

      if (onCalculated) {
        onCalculated(data);
      }
    } catch (err: any) {
      setError(err.message || 'Calculation failed');
      setResult(null);
    } finally {
      setIsCalculating(false);
    }
  }, [symbol, entryPrice, stopLossPrice, riskUsd, lotSize, riskPercent, accountEquity, mode, accountCurrency, api, onCalculated]);

  const handleModeChange = (newMode: CalculationMode) => {
    setMode(newMode);
    setError(null);
  };

  const getDirectionColor = () => {
    if (!entryPrice || !stopLossPrice) return 'text-gray-400';
    const entry = parseFloat(entryPrice);
    const sl = parseFloat(stopLossPrice);
    return entry > sl ? 'text-green-500' : 'text-red-500';
  };

  const getDirection = () => {
    if (!entryPrice || !stopLossPrice) return '—';
    const entry = parseFloat(entryPrice);
    const sl = parseFloat(stopLossPrice);
    return entry > sl ? 'BUY' : 'SELL';
  };

  return (
    <div className="bg-white dark:bg-gray-800 rounded-lg shadow-lg p-6 max-w-4xl mx-auto">
      <h2 className="text-2xl font-bold mb-6 text-gray-900 dark:text-white">
        Position Size Calculator
      </h2>

      {/* Mode Selector */}
      <div className="mb-6">
        <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
          Calculate From:
        </label>
        <div className="flex gap-2">
          <button
            onClick={() => handleModeChange('risk_usd')}
            className={`flex-1 px-4 py-2 rounded-lg font-medium transition-colors ${
              mode === 'risk_usd'
                ? 'bg-blue-500 text-white'
                : 'bg-gray-200 dark:bg-gray-700 text-gray-700 dark:text-gray-300 hover:bg-gray-300 dark:hover:bg-gray-600'
            }`}
          >
            💵 Risk USD
          </button>
          <button
            onClick={() => handleModeChange('lot_size')}
            className={`flex-1 px-4 py-2 rounded-lg font-medium transition-colors ${
              mode === 'lot_size'
                ? 'bg-blue-500 text-white'
                : 'bg-gray-200 dark:bg-gray-700 text-gray-700 dark:text-gray-300 hover:bg-gray-300 dark:hover:bg-gray-600'
            }`}
          >
            📊 Lot Size
          </button>
          <button
            onClick={() => handleModeChange('risk_percent')}
            className={`flex-1 px-4 py-2 rounded-lg font-medium transition-colors ${
              mode === 'risk_percent'
                ? 'bg-blue-500 text-white'
                : 'bg-gray-200 dark:bg-gray-700 text-gray-700 dark:text-gray-300 hover:bg-gray-300 dark:hover:bg-gray-600'
            }`}
          >
            📈 Risk %
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Left Column: Inputs */}
        <div className="space-y-4">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-white border-b pb-2">
            Trade Details
          </h3>

          {/* Symbol */}
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Symbol
            </label>
            <input
              type="text"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500 uppercase"
              placeholder="EURUSD"
            />
          </div>

          {/* Entry Price */}
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Entry Price
            </label>
            <input
              type="number"
              step="any"
              value={entryPrice}
              onChange={(e) => setEntryPrice(e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500"
              placeholder="1.10000"
            />
          </div>

          {/* Stop Loss Price */}
          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
              Stop Loss Price
            </label>
            <input
              type="number"
              step="any"
              value={stopLossPrice}
              onChange={(e) => setStopLossPrice(e.target.value)}
              className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500"
              placeholder="1.09500"
            />
          </div>

          {/* Direction Indicator */}
          <div className="flex items-center gap-2 p-3 bg-gray-50 dark:bg-gray-900 rounded-lg">
            <span className="text-sm text-gray-600 dark:text-gray-400">Direction:</span>
            <span className={`text-lg font-bold ${getDirectionColor()}`}>
              {getDirection()}
            </span>
          </div>

          <h3 className="text-lg font-semibold text-gray-900 dark:text-white border-b pb-2 mt-6">
            Position Sizing
          </h3>

          {/* Mode-specific inputs */}
          {mode === 'risk_usd' && (
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                <span className="text-blue-500">⭐</span> Risk Amount ({accountCurrency})
              </label>
              <input
                type="number"
                step="0.01"
                value={riskUsd}
                onChange={(e) => setRiskUsd(e.target.value)}
                className="w-full px-3 py-2 border-2 border-blue-500 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-semibold"
                placeholder="100.00"
              />
              <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                How much you want to risk on this trade
              </p>
            </div>
          )}

          {mode === 'lot_size' && (
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                <span className="text-blue-500">⭐</span> Lot Size
              </label>
              <input
                type="number"
                step="0.01"
                value={lotSize}
                onChange={(e) => setLotSize(e.target.value)}
                className="w-full px-3 py-2 border-2 border-blue-500 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-semibold"
                placeholder="0.01"
              />
              <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                Position size in lots
              </p>
            </div>
          )}

          {mode === 'risk_percent' && (
            <>
              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                  Account Equity ({accountCurrency})
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={accountEquity}
                  onChange={(e) => setAccountEquity(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500"
                  placeholder="10000.00"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                  <span className="text-blue-500">⭐</span> Risk Percentage (%)
                </label>
                <input
                  type="number"
                  step="0.1"
                  value={riskPercent}
                  onChange={(e) => setRiskPercent(e.target.value)}
                  className="w-full px-3 py-2 border-2 border-blue-500 rounded-lg bg-white dark:bg-gray-700 text-gray-900 dark:text-white focus:ring-2 focus:ring-blue-500 font-semibold"
                  placeholder="2.0"
                />
                <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                  Percentage of equity to risk
                </p>
              </div>
            </>
          )}
        </div>

        {/* Right Column: Results */}
        <div className="space-y-4">
          <h3 className="text-lg font-semibold text-gray-900 dark:text-white border-b pb-2">
            Calculated Results
          </h3>

          {isCalculating && (
            <div className="flex items-center justify-center py-8">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-500"></div>
            </div>
          )}

          {error && (
            <div className="p-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
              <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
            </div>
          )}

          {result && !isCalculating && (
            <div className="space-y-3">
              {/* Lot Size */}
              <div className="p-4 bg-blue-50 dark:bg-blue-900/20 rounded-lg border border-blue-200 dark:border-blue-800">
                <div className="text-sm text-gray-600 dark:text-gray-400">Lot Size</div>
                <div className="text-2xl font-bold text-blue-600 dark:text-blue-400">
                  {result.lot_size.toFixed(2)} lots
                </div>
              </div>

              {/* Risk USD */}
              <div className="p-4 bg-green-50 dark:bg-green-900/20 rounded-lg border border-green-200 dark:border-green-800">
                <div className="text-sm text-gray-600 dark:text-gray-400">Risk Amount</div>
                <div className="text-2xl font-bold text-green-600 dark:text-green-400">
                  {result.risk_usd.toFixed(2)} {result.account_currency}
                </div>
              </div>

              {/* Risk Percent (if available) */}
              {result.risk_percent && (
                <div className="p-4 bg-yellow-50 dark:bg-yellow-900/20 rounded-lg border border-yellow-200 dark:border-yellow-800">
                  <div className="text-sm text-gray-600 dark:text-gray-400">Risk Percentage</div>
                  <div className="text-2xl font-bold text-yellow-600 dark:text-yellow-400">
                    {result.risk_percent.toFixed(2)}%
                  </div>
                  {result.account_equity && (
                    <div className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                      of {result.account_equity.toFixed(2)} {result.account_currency}
                    </div>
                  )}
                </div>
              )}

              {/* Stop Loss Details */}
              <div className="p-3 bg-gray-50 dark:bg-gray-900 rounded-lg space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-gray-600 dark:text-gray-400">Stop Loss Distance:</span>
                  <span className="font-medium text-gray-900 dark:text-white">
                    {result.stop_loss_pips.toFixed(1)} pips
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-600 dark:text-gray-400">Pip Value (per lot):</span>
                  <span className="font-medium text-gray-900 dark:text-white">
                    {result.pip_value_per_lot.toFixed(2)} {result.account_currency}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-600 dark:text-gray-400">Pip Size:</span>
                  <span className="font-medium text-gray-900 dark:text-white">
                    {result.pip_size}
                  </span>
                </div>
              </div>

              {/* Calculation Breakdown */}
              <div>
                <button
                  onClick={() => setShowBreakdown(!showBreakdown)}
                  className="w-full px-4 py-2 text-sm font-medium text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 rounded-lg transition-colors flex items-center justify-between"
                >
                  <span>📋 View Calculation Breakdown</span>
                  <span>{showBreakdown ? '▲' : '▼'}</span>
                </button>
                {showBreakdown && (
                  <div className="mt-2 p-3 bg-gray-50 dark:bg-gray-900 rounded-lg">
                    <pre className="text-xs text-gray-700 dark:text-gray-300 whitespace-pre-wrap font-mono">
                      {result.calculation_steps}
                    </pre>
                  </div>
                )}
              </div>
            </div>
          )}

          {!result && !isCalculating && !error && (
            <div className="flex items-center justify-center py-8 text-gray-400 dark:text-gray-600">
              <p className="text-sm">Enter trade details to calculate position size</p>
            </div>
          )}
        </div>
      </div>

      {/* Info Box */}
      <div className="mt-6 p-4 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg">
        <h4 className="font-semibold text-blue-900 dark:text-blue-300 mb-2">💡 How to use:</h4>
        <ul className="text-sm text-blue-800 dark:text-blue-400 space-y-1">
          <li>• <strong>Risk USD:</strong> Enter how much money you want to risk → calculates lot size</li>
          <li>• <strong>Lot Size:</strong> Enter desired lot size → calculates risk amount</li>
          <li>• <strong>Risk %:</strong> Enter risk percentage → calculates lot size and risk amount</li>
          <li>• All fields auto-update when you change any input</li>
          <li>• Values are debounced (500ms) to avoid excessive calculations</li>
        </ul>
      </div>
    </div>
  );
};

export default PositionSizeCalculator;
