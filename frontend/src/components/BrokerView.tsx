import { useState } from 'react';
import { Account } from '../types';
import { cn } from '../utils/cn';
import BrokerConfigPanel from './BrokerConfigPanel';

interface BrokerViewProps {
  account?: Account;
}

export default function BrokerView({ account }: BrokerViewProps) {
  const [cfg, setCfg] = useState({
    broker: '',
    accountNumber: '',
    server: '',
    password: '',
    platform: 'cTrader' as const,
    lotMultiplier: 1,
    maxLotSize: 10,
    slippage: 5,
    autoTP: true,
    autoSL: true,
  });
  const [filters, setFilters] = useState({
    allowedPairs: [],
    minConfidence: 60,
    reverseCopy: false,
    skipPendingOrders: false,
    maxOpenTrades: 5,
    riskPercent: 2,
  });
  const [pairInput, setPairInput] = useState('');
  const [saved, setSaved] = useState(false);

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const addPair = () => {
    if (pairInput.trim()) {
      setFilters(f => ({ ...f, allowedPairs: [...f.allowedPairs, pairInput.trim().toUpperCase()] }));
      setPairInput('');
    }
  };

  const removePair = (p: string) => {
    setFilters(f => ({ ...f, allowedPairs: f.allowedPairs.filter(x => x !== p) }));
  };

  if (!account) {
    return (
      <div className="space-y-6">
        <h1 className="text-white text-2xl font-bold">Broker Configuration</h1>
        <div className="bg-gray-800 border border-gray-700 rounded-2xl p-12 text-center">
          <p className="text-gray-400">Please select an account to configure broker settings.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-white text-2xl font-bold">Broker Configuration</h1>
        <p className="text-gray-400 text-sm mt-0.5">
          Broker & risk settings for <span className="text-cyan-400 font-medium">{account.label}</span>
        </p>
      </div>

      {/* Auto-Configuration Panel */}
      <BrokerConfigPanel />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Broker Details */}
        <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-4">
          <h2 className="text-white font-semibold">Broker Connection</h2>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Trading Platform</label>
            <select value={cfg.platform} onChange={e => setCfg(c => ({ ...c, platform: e.target.value as typeof cfg.platform }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500">
              <option value="MT4">MetaTrader 4</option>
              <option value="MT5">MetaTrader 5</option>
              <option value="cTrader">cTrader</option>
              <option value="Binance">Binance (Crypto)</option>
              <option value="Bybit">Bybit (Crypto)</option>
            </select>
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Broker Name</label>
            <input value={cfg.broker} onChange={e => setCfg(c => ({ ...c, broker: e.target.value }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Account Number / API Key</label>
            <input value={cfg.accountNumber} onChange={e => setCfg(c => ({ ...c, accountNumber: e.target.value }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Server / Endpoint</label>
            <input value={cfg.server} onChange={e => setCfg(c => ({ ...c, server: e.target.value }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Password / API Secret</label>
            <input type="password" value={cfg.password} onChange={e => setCfg(c => ({ ...c, password: e.target.value }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-gray-300 text-xs font-medium block mb-1.5">Lot Multiplier</label>
              <input type="number" step="0.1" value={cfg.lotMultiplier} onChange={e => setCfg(c => ({ ...c, lotMultiplier: parseFloat(e.target.value) }))}
                className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
            </div>
            <div>
              <label className="text-gray-300 text-xs font-medium block mb-1.5">Max Lot Size</label>
              <input type="number" step="0.1" value={cfg.maxLotSize} onChange={e => setCfg(c => ({ ...c, maxLotSize: parseFloat(e.target.value) }))}
                className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
            </div>
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Slippage (pips)</label>
            <input type="number" value={cfg.slippage} onChange={e => setCfg(c => ({ ...c, slippage: parseInt(e.target.value) }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div className="flex gap-4">
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.autoTP} onChange={e => setCfg(c => ({ ...c, autoTP: e.target.checked }))} className="w-4 h-4 accent-cyan-500" />
              <span className="text-gray-300 text-sm">Auto Take Profit</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={cfg.autoSL} onChange={e => setCfg(c => ({ ...c, autoSL: e.target.checked }))} className="w-4 h-4 accent-cyan-500" />
              <span className="text-gray-300 text-sm">Auto Stop Loss</span>
            </label>
          </div>
        </div>

        {/* Filters */}
        <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-4">
          <h2 className="text-white font-semibold">Signal Filters & Risk</h2>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Risk per Trade (%)</label>
            <input type="number" step="0.5" value={filters.riskPercent} onChange={e => setFilters(f => ({ ...f, riskPercent: parseFloat(e.target.value) }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Max Open Trades</label>
            <input type="number" value={filters.maxOpenTrades} onChange={e => setFilters(f => ({ ...f, maxOpenTrades: parseInt(e.target.value) }))}
              className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-2">
              Min Confidence Score: <span className="text-cyan-400 font-bold">{filters.minConfidence}%</span>
            </label>
            <input type="range" min="0" max="100" value={filters.minConfidence}
              onChange={e => setFilters(f => ({ ...f, minConfidence: parseInt(e.target.value) }))}
              className="w-full accent-cyan-500" />
            <div className="flex justify-between text-gray-500 text-xs mt-1">
              <span>0%</span><span>100%</span>
            </div>
          </div>

          <div className="space-y-2">
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={filters.reverseCopy} onChange={e => setFilters(f => ({ ...f, reverseCopy: e.target.checked }))} className="w-4 h-4 accent-cyan-500" />
              <span className="text-gray-300 text-sm">Reverse Copy Mode</span>
              <span className="text-gray-500 text-xs">(flip BUY↔SELL)</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={filters.skipPendingOrders} onChange={e => setFilters(f => ({ ...f, skipPendingOrders: e.target.checked }))} className="w-4 h-4 accent-cyan-500" />
              <span className="text-gray-300 text-sm">Skip Pending Orders</span>
            </label>
          </div>

          <div>
            <label className="text-gray-300 text-xs font-medium block mb-1.5">Allowed Pairs</label>
            <div className="flex gap-2 mb-2">
              <input value={pairInput} onChange={e => setPairInput(e.target.value)} placeholder="EURUSD"
                onKeyDown={e => e.key === 'Enter' && addPair()}
                className="flex-1 bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2 text-sm focus:outline-none focus:border-cyan-500" />
              <button onClick={addPair} className="bg-cyan-600 text-white px-3 rounded-xl text-sm hover:bg-cyan-500 transition">Add</button>
            </div>
            {filters.allowedPairs.length === 0 && (
              <p className="text-gray-500 text-xs">All pairs allowed (no filter)</p>
            )}
            <div className="flex flex-wrap gap-2">
              {filters.allowedPairs.map(p => (
                <span key={p} className={cn(
                  'flex items-center gap-1 text-xs bg-gray-700 text-gray-200 px-2.5 py-1 rounded-lg'
                )}>
                  {p}
                  <button onClick={() => removePair(p)} className="text-gray-500 hover:text-red-400 ml-1">✕</button>
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="flex justify-end gap-3">
        <button onClick={handleSave}
          className={cn(
            'px-6 py-2.5 rounded-xl text-sm font-semibold transition shadow-lg',
            saved
              ? 'bg-green-500 text-white shadow-green-500/25'
              : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white shadow-blue-500/25 hover:opacity-90'
          )}>
          {saved ? '✓ Saved!' : 'Save Configuration'}
        </button>
      </div>
    </div>
  );
}
