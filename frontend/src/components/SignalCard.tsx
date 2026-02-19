/**
 * Signal Card Component
 * Displays individual signal with status, parsed data, and actions
 */

interface Signal {
  id: number;  // Backend returns number
  channel_id: number;  // Backend returns number
  channel_name?: string;
  received_at: string;
  raw_text: string;
  parsed_json?: any;
  status: 'PARSED' | 'EXECUTED' | 'FAILED' | 'SKIPPED' | 'PENDING' | 'FILTERED';
  confidence?: number;
  linked_trade_id?: number;  // Backend returns number
}

interface SignalCardProps {
  signal: Signal;
  onExecute?: (signalId: number) => void;
  onViewTrade?: (tradeId: number) => void;
}

export default function SignalCard({ signal, onExecute, onViewTrade }: SignalCardProps) {
  const parsed = signal.parsed_json || {};
  const stopLoss = parsed.sl ?? parsed.stop_loss;
  const takeProfit = parsed.tp1 ?? parsed.take_profit;

  const getStatusColor = (status: Signal['status']) => {
    switch (status) {
      case 'EXECUTED':
        return 'bg-green-500/20 text-green-400 border-green-500/30';
      case 'PARSED':
        return 'bg-blue-500/20 text-blue-400 border-blue-500/30';
      case 'FAILED':
        return 'bg-red-500/20 text-red-400 border-red-500/30';
      case 'SKIPPED':
        return 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30';
      case 'PENDING':
        return 'bg-gray-500/20 text-gray-400 border-gray-500/30';
      default:
        return 'bg-gray-500/20 text-gray-400 border-gray-500/30';
    }
  };

  const formatDate = (dateString: string) => {
    const date = new Date(dateString);
    return date.toLocaleString();
  };

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-xl p-4 hover:border-gray-600 transition">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-gray-400 text-xs">#{signal.id}</span>
            <span className="text-gray-600">•</span>
            <span className="text-gray-400 text-xs">{signal.channel_name || `Channel ${signal.channel_id}`}</span>
          </div>
          <p className="text-gray-500 text-xs">{formatDate(signal.received_at)}</p>
        </div>
        
        <div className="flex items-center gap-2">
          {signal.confidence && (
            <span className="text-xs text-gray-400 bg-gray-700 px-2 py-1 rounded">
              {Math.round(signal.confidence * 100)}% confidence
            </span>
          )}
          <span className={`px-3 py-1 rounded-full text-xs font-medium border ${getStatusColor(signal.status)}`}>
            {signal.status}
          </span>
        </div>
      </div>

      <div className="space-y-3">
        {/* Raw Text */}
        <div>
          <label className="text-gray-400 text-xs font-medium block mb-1">Raw Signal</label>
          <div className="bg-gray-900 border border-gray-700 rounded-lg p-3">
            <p className="text-gray-300 text-sm whitespace-pre-wrap font-mono">{signal.raw_text}</p>
          </div>
        </div>

        {/* Parsed Data */}
        {signal.parsed_json && (
          <div>
            <label className="text-gray-400 text-xs font-medium block mb-1">Parsed Data</label>
            <div className="bg-gray-900 border border-gray-700 rounded-lg p-3">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
                {parsed.symbol && (
                  <div>
                    <span className="text-gray-500 text-xs">Symbol</span>
                    <p className="text-white font-semibold">{parsed.symbol}</p>
                  </div>
                )}
                {parsed.direction && (
                  <div>
                    <span className="text-gray-500 text-xs">Direction</span>
                    <p className={`font-semibold ${parsed.direction === 'BUY' ? 'text-green-400' : 'text-red-400'}`}>
                      {parsed.direction}
                    </p>
                  </div>
                )}
                {parsed.entry && (
                  <div>
                    <span className="text-gray-500 text-xs">Entry</span>
                    <p className="text-white font-semibold">{parsed.entry}</p>
                  </div>
                )}
                {stopLoss && (
                  <div>
                    <span className="text-gray-500 text-xs">Stop Loss</span>
                    <p className="text-white font-semibold">{stopLoss}</p>
                  </div>
                )}
                {takeProfit && (
                  <div>
                    <span className="text-gray-500 text-xs">Take Profit</span>
                    <p className="text-white font-semibold">
                      {Array.isArray(takeProfit) ? takeProfit.join(', ') : takeProfit}
                    </p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Actions */}
        <div className="flex items-center gap-2 pt-2">
          {signal.linked_trade_id && onViewTrade && (
            <button
              onClick={() => onViewTrade(signal.linked_trade_id!)}
              className="text-xs text-cyan-400 hover:text-cyan-300 transition flex items-center gap-1"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
              </svg>
              View Trade
            </button>
          )}
          
          {(signal.status === 'PARSED' || signal.status === 'PENDING' || signal.status === 'FAILED') && onExecute && (
            <button
              onClick={() => onExecute(signal.id)}
              className="ml-auto text-xs bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded-lg transition flex items-center gap-1"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" />
              </svg>
              Execute Manually
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
