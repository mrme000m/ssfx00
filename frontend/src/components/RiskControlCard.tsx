/**
 * Risk Control Card Component
 * 
 * Interactive risk management dashboard card for live trading.
 * Features:
 * - USD-first risk input with real-time validation
 * - Minimum viable order size calculation
 * - Color-coded safe zones (1-2% green, 3-5% yellow, 6-8% orange, 9-10% red)
 * - Live margin requirement display
 * - Quick preset buttons ($1, $2, $5, $10)
 * - Expandable calculation breakdown
 * 
 * Designed for small accounts ($100-$500) with intelligent position sizing.
 */

import { useState, useEffect } from 'react';
import { cn } from '../utils/cn';
import apiClient from '../services/api';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';

interface RiskControlCardProps {
  accountId: string;
  accountBalance: number;
  accountCurrency: string;
  leverage: number;
  onRiskUpdate: (riskUsd: number) => void;
}

interface MinimumOrderData {
  symbol: string;
  min_lot_size: number;
  min_margin_required_usd: number;
  min_risk_usd: number;
  recommended_min_risk_usd: number;
  recommended_lot_size: number;
  pip_value_per_lot: number;
  typical_sl_pips: number;
  pip_size: number;
  contract_size: number;
  is_tradeable: boolean;
  warnings: string[];
}

type MinimumOrderApiPayload = Partial<MinimumOrderData> & {
  warnings?: string[];
};

interface RiskLevel {
  lot_size: number;
  risk_usd: number;
  risk_percent: number;
  margin_required_usd: number;
  margin_percent: number;
}

export default function RiskControlCard({
  accountId,
  accountBalance,
  accountCurrency,
  leverage,
  onRiskUpdate,
}: RiskControlCardProps) {
  const [selectedSymbol, setSelectedSymbol] = useState('EURUSD');
  const [currentPrice, setCurrentPrice] = useState(1.1000);
  const [riskUsd, setRiskUsd] = useState(2.0);
  const [minimumOrder, setMinimumOrder] = useState<MinimumOrderData | null>(null);
  const [riskLadder, setRiskLadder] = useState<RiskLevel[]>([]);
  const [loading, setLoading] = useState(false);
  const [showCalculation, setShowCalculation] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Common symbols for quick selection
  const symbols = [
    { value: 'EURUSD', label: 'EUR/USD', price: 1.1000 },
    { value: 'GBPUSD', label: 'GBP/USD', price: 1.2700 },
    { value: 'USDJPY', label: 'USD/JPY', price: 148.00 },
    { value: 'XAUUSD', label: 'Gold', price: 2500.00 },
  ];

  // WebSocket for real-time price updates
  const { lastMessage } = useWebSocket();

  // Preset risk amounts
  const presets = [1, 2, 5, 10];

  // Calculate risk percentage
  const riskPercent = accountBalance > 0 ? (riskUsd / accountBalance) * 100 : 0;

  // Determine risk zone
  const getRiskZone = (percent: number): { color: string; label: string; bg: string } => {
    if (percent <= 2) return { color: 'text-green-400', label: 'Safe', bg: 'bg-green-500/10 border-green-500/30' };
    if (percent <= 5) return { color: 'text-yellow-400', label: 'Moderate', bg: 'bg-yellow-500/10 border-yellow-500/30' };
    if (percent <= 8) return { color: 'text-orange-400', label: 'Caution', bg: 'bg-orange-500/10 border-orange-500/30' };
    return { color: 'text-red-400', label: 'Danger', bg: 'bg-red-500/10 border-red-500/30' };
  };

  const riskZone = getRiskZone(riskPercent);

  const normalizeMinimumOrder = (payload: MinimumOrderApiPayload): MinimumOrderData => {
    const toNumber = (value: unknown, fallback: number): number => {
      const n = typeof value === 'number' ? value : Number(value);
      return Number.isFinite(n) ? n : fallback;
    };

    return {
      symbol: typeof payload.symbol === 'string' && payload.symbol ? payload.symbol : selectedSymbol,
      min_lot_size: toNumber(payload.min_lot_size, 0.01),
      min_margin_required_usd: toNumber(payload.min_margin_required_usd, 0),
      min_risk_usd: toNumber(payload.min_risk_usd, 0),
      recommended_min_risk_usd: toNumber(payload.recommended_min_risk_usd, 1),
      recommended_lot_size: toNumber(payload.recommended_lot_size, 0.01),
      pip_value_per_lot: toNumber(payload.pip_value_per_lot, 10),
      typical_sl_pips: toNumber(payload.typical_sl_pips, 20),
      pip_size: toNumber(payload.pip_size, 0.0001),
      contract_size: toNumber(payload.contract_size, 100000),
      is_tradeable: payload.is_tradeable !== false,
      warnings: Array.isArray(payload.warnings)
        ? payload.warnings.filter((w): w is string => typeof w === 'string')
        : [],
    };
  };

  // Fetch minimum order data
  useEffect(() => {
    fetchMinimumOrder();
  }, [selectedSymbol, accountBalance, leverage]);

  // Listen for real-time price updates via WebSocket
  useEffect(() => {
    if (lastMessage && lastMessage.type === WebSocketEventType.PRICE_UPDATE) {
      const priceData = lastMessage.data;
      if (priceData.symbol === selectedSymbol) {
        // Update current price with mid price from WebSocket
        const midPrice = priceData.mid || (priceData.bid + priceData.ask) / 2;
        setCurrentPrice(midPrice);
        
        // Optionally refetch minimum order with new price
        // (debounced to avoid excessive calculations)
      }
    }
  }, [lastMessage, selectedSymbol]);

  const fetchMinimumOrder = async () => {
    if (!accountBalance || accountBalance <= 0) return;

    setLoading(true);
    setError(null);

    try {
      const symbol = symbols.find(s => s.value === selectedSymbol);
      const price = symbol?.price || currentPrice;

      const response = await apiClient.post('/risk-profile/minimum-order', {
        symbol: selectedSymbol,
        account_id: parseInt(accountId),
        account_balance_usd: accountBalance,
        leverage: leverage,
        current_price: price,
        broker_min_volume: 0.01,
        broker_volume_step: 0.01,
        account_currency: accountCurrency,
      });

      const minimumOrderPayload = (response.data as any)?.data ?? response.data;

      if (response.success && minimumOrderPayload) {
        const normalizedMinimumOrder = normalizeMinimumOrder(minimumOrderPayload);
        setMinimumOrder(normalizedMinimumOrder);
        
        // Set initial risk to recommended minimum
        if (riskUsd < normalizedMinimumOrder.recommended_min_risk_usd) {
          setRiskUsd(normalizedMinimumOrder.recommended_min_risk_usd);
        }

        // Fetch risk ladder
        await fetchRiskLadder(price);
      }
    } catch (err: any) {
      console.error('Failed to fetch minimum order:', err);
      setError(err.message || 'Failed to calculate minimum order');
    } finally {
      setLoading(false);
    }
  };

  const fetchRiskLadder = async (price: number) => {
    try {
      const response = await apiClient.post('/risk-profile/risk-ladder', {
        symbol: selectedSymbol,
        account_id: parseInt(accountId),
        account_balance_usd: accountBalance,
        leverage: leverage,
        current_price: price,
        broker_min_volume: 0.01,
        broker_volume_step: 0.01,
      });

      const riskLadderPayload = (response.data as any)?.data ?? response.data;

      if (response.success && riskLadderPayload?.risk_levels) {
        setRiskLadder(riskLadderPayload.risk_levels);
      }
    } catch (err) {
      console.error('Failed to fetch risk ladder:', err);
    }
  };

  const handleRiskChange = (newRisk: number) => {
    const clampedRisk = Math.max(
      minimumOrder?.recommended_min_risk_usd || 1,
      Math.min(newRisk, accountBalance * 0.1) // Max 10% of account
    );
    setRiskUsd(clampedRisk);
    onRiskUpdate(clampedRisk);
  };

  const handleSymbolChange = (symbol: string) => {
    setSelectedSymbol(symbol);
    const symbolData = symbols.find(s => s.value === symbol);
    if (symbolData) {
      setCurrentPrice(symbolData.price);
    }
  };

  // Calculate current lot size
  const calculateLotSize = (): number => {
    if (!minimumOrder) return 0.01;
    const lotSize = riskUsd / (minimumOrder.pip_value_per_lot * minimumOrder.typical_sl_pips);
    return Math.max(0.01, Math.round(lotSize * 100) / 100);
  };

  const lotSize = calculateLotSize();

  // Calculate margin required
  const calculateMargin = (): number => {
    if (!minimumOrder) return 0;
    // Use the contract size provided by the backend (includes broker specs)
    const positionValue = lotSize * minimumOrder.contract_size * currentPrice;
    return positionValue / leverage;
  };

  const marginRequired = calculateMargin();
  const marginPercent = accountBalance > 0 ? (marginRequired / accountBalance) * 100 : 0;

  return (
    <div className={cn("border rounded-lg p-4", riskZone.bg)}>
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-lg font-semibold text-white">Risk Control</h3>
          <p className="text-sm text-gray-400">USD-first position sizing</p>
        </div>
        <div className={cn("px-3 py-1 rounded-full text-sm font-medium", riskZone.color)}>
          {riskZone.label} Zone
        </div>
      </div>

      {error && (
        <div className="mb-4 p-3 bg-red-500/10 border border-red-500/30 rounded text-red-400 text-sm">
          {error}
        </div>
      )}

      {/* Symbol Selector */}
      <div className="mb-4">
        <label className="block text-sm text-gray-400 mb-2">Symbol</label>
        <select
          value={selectedSymbol}
          onChange={(e) => handleSymbolChange(e.target.value)}
          className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-white"
          disabled={loading}
        >
          {symbols.map(sym => (
            <option key={sym.value} value={sym.value}>{sym.label}</option>
          ))}
        </select>
      </div>

      {/* Minimum Order Info */}
      {minimumOrder && (
        <div className="mb-4 p-3 bg-gray-800/50 rounded text-sm">
          <div className="flex justify-between mb-1">
            <span className="text-gray-400">Minimum Risk:</span>
            <span className="text-white font-medium">${minimumOrder.recommended_min_risk_usd.toFixed(2)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-gray-400">Min Lot Size:</span>
            <span className="text-white font-medium">{minimumOrder.min_lot_size.toFixed(2)}</span>
          </div>
          {minimumOrder.warnings.length > 0 && (
            <div className="mt-2 text-yellow-400 text-xs">
              ⚠️ {minimumOrder.warnings[0]}
            </div>
          )}
        </div>
      )}

      {/* Risk USD Input */}
      <div className="mb-4">
        <div className="flex justify-between items-center mb-2">
          <label className="text-sm text-gray-400">Risk per Trade (USD)</label>
          <span className={cn("text-sm font-medium", riskZone.color)}>
            {riskPercent.toFixed(1)}% of account
          </span>
        </div>
        
        {/* Slider */}
        <input
          type="range"
          min={minimumOrder?.recommended_min_risk_usd || 1}
          max={accountBalance * 0.1}
          step={0.5}
          value={riskUsd}
          onChange={(e) => handleRiskChange(parseFloat(e.target.value))}
          className="w-full h-2 bg-gray-700 rounded-lg appearance-none cursor-pointer accent-blue-500"
          disabled={loading}
        />

        {/* Value Display */}
        <div className="flex justify-between items-center mt-2">
          <span className="text-2xl font-bold text-white">${riskUsd.toFixed(2)}</span>
          <div className="flex gap-2">
            {presets.map(preset => (
              <button
                key={preset}
                onClick={() => handleRiskChange(preset)}
                className={cn(
                  "px-2 py-1 rounded text-xs",
                  riskUsd === preset
                    ? "bg-blue-500 text-white"
                    : "bg-gray-700 text-gray-300 hover:bg-gray-600"
                )}
                disabled={loading || preset > accountBalance * 0.1}
              >
                ${preset}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Calculated Values */}
      <div className="grid grid-cols-2 gap-3 mb-4">
        <div className="bg-gray-800/50 rounded p-3">
          <div className="text-xs text-gray-400 mb-1">Lot Size</div>
          <div className="text-lg font-semibold text-white">{lotSize.toFixed(2)}</div>
        </div>
        <div className="bg-gray-800/50 rounded p-3">
          <div className="text-xs text-gray-400 mb-1">Stop Loss</div>
          <div className="text-lg font-semibold text-white">
            {minimumOrder?.typical_sl_pips || 20} pips
          </div>
        </div>
        <div className={cn(
          "rounded p-3",
          marginPercent > 80 ? "bg-red-500/10" : marginPercent > 50 ? "bg-yellow-500/10" : "bg-gray-800/50"
        )}>
          <div className="text-xs text-gray-400 mb-1">Margin Required</div>
          <div className="text-lg font-semibold text-white">${marginRequired.toFixed(2)}</div>
          <div className={cn(
            "text-xs",
            marginPercent > 80 ? "text-red-400" : marginPercent > 50 ? "text-yellow-400" : "text-gray-400"
          )}>
            {marginPercent.toFixed(1)}% of account
          </div>
        </div>
        <div className="bg-gray-800/50 rounded p-3">
          <div className="text-xs text-gray-400 mb-1">Pip Value</div>
          <div className="text-lg font-semibold text-white">
            ${(minimumOrder?.pip_value_per_lot || 10).toFixed(2)}/lot
          </div>
        </div>
      </div>

      {/* Calculation Breakdown */}
      <button
        onClick={() => setShowCalculation(!showCalculation)}
        className="w-full text-sm text-gray-400 hover:text-white transition-colors"
      >
        {showCalculation ? '▼' : '▶'} Show Calculation
      </button>

      {showCalculation && minimumOrder && (
        <div className="mt-3 p-3 bg-gray-800/30 rounded text-xs text-gray-300 space-y-1">
          <div><strong>Lot Size Calculation:</strong></div>
          <div>• Risk USD: ${riskUsd.toFixed(2)}</div>
          <div>• Pip Value per Lot: ${minimumOrder.pip_value_per_lot.toFixed(2)}</div>
          <div>• Stop Loss: {minimumOrder.typical_sl_pips} pips</div>
          <div>• Formula: {riskUsd.toFixed(2)} / ({minimumOrder.pip_value_per_lot.toFixed(2)} × {minimumOrder.typical_sl_pips}) = {lotSize.toFixed(2)} lots</div>
          
          <div className="mt-2"><strong>Margin Calculation:</strong></div>
          <div>• Contract Size: {selectedSymbol === 'XAUUSD' ? '100 oz' : '100,000 units'}</div>
          <div>• Current Price: ${currentPrice.toFixed(selectedSymbol === 'XAUUSD' ? 2 : 4)}</div>
          <div>• Leverage: {leverage}:1</div>
          <div>• Margin: ({lotSize.toFixed(2)} × {selectedSymbol === 'XAUUSD' ? '100' : '100,000'} × ${currentPrice.toFixed(2)}) / {leverage} = ${marginRequired.toFixed(2)}</div>
        </div>
      )}

      {loading && (
        <div className="absolute inset-0 bg-gray-900/50 flex items-center justify-center rounded-lg">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-500"></div>
        </div>
      )}
    </div>
  );
}