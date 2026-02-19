import { useState, useEffect } from 'react';
import { useApi } from '../hooks/useApi';

interface SymbolInfo {
  symbol: string;
  description: string | null;
  pip_size: number;
  min_volume: number;
  max_volume: number;
  volume_step: number;
  contract_size: number;
  leverage: number | null;
  commission_per_lot: number | null;
}

interface SymbolInfoPanelProps {
  accountId: number;
}

export default function SymbolInfoPanel({ accountId }: SymbolInfoPanelProps) {
  const api = useApi();
  const [symbols, setSymbols] = useState<SymbolInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    loadSymbols();
  }, [accountId]);

  const loadSymbols = async () => {
    setLoading(true);
    try {
      const data = await api.getBrokerSymbols(accountId);
      setSymbols(data || []);
    } catch (error) {
      console.error('Failed to load symbols:', error);
    } finally {
      setLoading(false);
    }
  };

  const filteredSymbols = symbols.filter(s => 
    s.symbol.toLowerCase().includes(filter.toLowerCase())
  );

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h2 className="text-white text-lg font-bold">Symbol Specifications</h2>
          <p className="text-gray-400 text-xs mt-0.5">
            Cached broker data • {symbols.length} symbols available
          </p>
        </div>
        <button
          onClick={loadSymbols}
          disabled={loading}
          className="text-xs bg-gray-700 hover:bg-gray-600 text-gray-200 px-3 py-2 rounded-lg transition-colors disabled:opacity-50"
        >
          {loading ? '⟳' : '↻'} Refresh
        </button>
      </div>

      <input
        type="text"
        placeholder="Search symbols (e.g., EURUSD, GOLD)..."
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        className="w-full bg-gray-700 border border-gray-600 text-white rounded-lg px-3 py-2 text-sm mb-4 focus:outline-none focus:border-cyan-500"
      />

      {loading ? (
        <div className="text-center py-8 text-gray-400">Loading symbols...</div>
      ) : filteredSymbols.length === 0 ? (
        <div className="text-center py-8">
          <p className="text-gray-400 text-sm">
            {symbols.length === 0 ? 'No symbols synced yet. Click "Sync Now" above.' : 'No symbols match your search.'}
          </p>
        </div>
      ) : (
        <div className="space-y-2 max-h-96 overflow-y-auto">
          {filteredSymbols.map((symbol) => (
            <div
              key={symbol.symbol}
              className="bg-gray-700/50 rounded-lg p-3 hover:bg-gray-700 transition-colors"
            >
              <div className="flex items-start justify-between mb-2">
                <div>
                  <h3 className="text-white font-semibold">{symbol.symbol}</h3>
                  {symbol.description && (
                    <p className="text-gray-400 text-xs">{symbol.description}</p>
                  )}
                </div>
                {symbol.leverage && (
                  <span className="text-xs bg-violet-500/20 text-violet-400 px-2 py-1 rounded">
                    {symbol.leverage}x
                  </span>
                )}
              </div>

              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
                <div>
                  <span className="text-gray-400">Pip Size:</span>
                  <span className="text-white ml-1 font-mono">{symbol.pip_size}</span>
                </div>
                <div>
                  <span className="text-gray-400">Min Lot:</span>
                  <span className="text-cyan-400 ml-1 font-mono">{symbol.min_volume}</span>
                </div>
                <div>
                  <span className="text-gray-400">Max Lot:</span>
                  <span className="text-cyan-400 ml-1 font-mono">{symbol.max_volume}</span>
                </div>
                <div>
                  <span className="text-gray-400">Step:</span>
                  <span className="text-white ml-1 font-mono">{symbol.volume_step}</span>
                </div>
              </div>

              {symbol.commission_per_lot !== null && (
                <div className="mt-2 text-xs text-gray-400">
                  Commission: <span className="text-yellow-400">${symbol.commission_per_lot.toFixed(2)}</span> per lot
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
