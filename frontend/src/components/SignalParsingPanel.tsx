import { useState } from 'react';
import { cn } from '../utils/cn';

interface SignalStats {
  days: number;
  total_signals: number;
  by_status: Record<string, number>;
  average_confidence: number;
}

interface SignalParsingPanelProps {
  onRefresh?: () => void;
}

export default function SignalParsingPanel({ onRefresh }: SignalParsingPanelProps) {
  const [stats, setStats] = useState<SignalStats | null>(null);
  const [parsing, setParsing] = useState(false);
  const [loadingStats, setLoadingStats] = useState(false);
  const [message, setMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [parseErrors, setParseErrors] = useState<Array<{
    signal_id: number;
    error: string;
    gemini_response?: string;
    raw_text?: string;
  }> | null>(null);
  const [showErrors, setShowErrors] = useState(false);

  const fetchStats = async (days: number = 30) => {
    setLoadingStats(true);
    try {
      const token = localStorage.getItem('auth_token');
      const response = await fetch(`http://localhost:8000/signals/stats?days=${days}`, {
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) throw new Error('Failed to fetch stats');

      const data = await response.json();
      setStats(data);
    } catch (error) {
      console.error('Error fetching stats:', error);
    } finally {
      setLoadingStats(false);
    }
  };

  const startParsing = async (batchSize: number) => {
    setParsing(true);
    setMessage(null);

    try {
      const token = localStorage.getItem('auth_token');
      const response = await fetch(`http://localhost:8000/signals/parse-batch?batch_size=${batchSize}`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) throw new Error('Failed to start parsing');

      const data = await response.json();
      
      // Store any parse errors for display
      if (data.errors && data.errors.length > 0) {
        setParseErrors(data.errors);
        setMessage({
          type: 'error',
          text: `Parsed ${data.success || 0} signals, ${data.errors.length} failed - Click to view details`,
        });
      } else {
        setParseErrors(null);
        setMessage({
          type: 'success',
          text: data.message || `Parsing ${data.batch_size} signals...`,
        });
      }

      // Refresh stats after a delay
      setTimeout(() => {
        fetchStats();
        onRefresh?.();
      }, 3000);

    } catch (error) {
      setMessage({
        type: 'error',
        text: error instanceof Error ? error.message : 'Failed to start parsing',
      });
    } finally {
      setParsing(false);
    }
  };

  // Auto-load stats on mount
  useState(() => {
    fetchStats();
  });

  const pendingCount = stats?.by_status['PENDING'] || 0;
  const parsedCount = stats?.by_status['PARSED'] || 0;
  const filteredCount = stats?.by_status['FILTERED'] || 0;
  const errorCount = stats?.by_status['ERROR'] || 0;

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-lg p-6">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-white text-lg font-semibold">🤖 AI Signal Parser</h3>
          <p className="text-gray-400 text-sm mt-1">Parse signals with Gemini AI</p>
        </div>
        <button
          onClick={() => fetchStats()}
          disabled={loadingStats}
          className="text-gray-400 hover:text-white transition-colors"
        >
          <svg className={cn("w-5 h-5", loadingStats && "animate-spin")} fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
        </button>
      </div>

      {/* Statistics */}
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
          <div className="bg-gray-700 rounded-lg p-3">
            <div className="text-gray-400 text-xs">Pending</div>
            <div className="text-yellow-400 text-2xl font-bold">{pendingCount}</div>
          </div>
          <div className="bg-gray-700 rounded-lg p-3">
            <div className="text-gray-400 text-xs">Parsed</div>
            <div className="text-green-400 text-2xl font-bold">{parsedCount}</div>
          </div>
          <div className="bg-gray-700 rounded-lg p-3">
            <div className="text-gray-400 text-xs">Filtered</div>
            <div className="text-gray-400 text-2xl font-bold">{filteredCount}</div>
          </div>
          <div className="bg-gray-700 rounded-lg p-3">
            <div className="text-gray-400 text-xs">Avg Confidence</div>
            <div className="text-blue-400 text-2xl font-bold">
              {stats.average_confidence > 0 ? `${(stats.average_confidence * 100).toFixed(0)}%` : '-'}
            </div>
          </div>
        </div>
      )}

      {/* Message */}
      {message && (
        <div className={cn(
          "mb-4 p-3 rounded-lg text-sm",
          message.type === 'success' ? "bg-green-900/30 text-green-400 border border-green-700" : "bg-red-900/30 text-red-400 border border-red-700"
        )}>
          {message.text}
        </div>
      )}

      {/* Action Buttons */}
      <div className="space-y-2">
        <div className="text-gray-400 text-sm mb-2">
          {pendingCount > 0 ? `${pendingCount} signals ready to parse` : 'No pending signals'}
        </div>
        
        <div className="flex gap-2 flex-wrap">
          <button
            onClick={() => startParsing(10)}
            disabled={parsing || pendingCount === 0}
            className={cn(
              "px-4 py-2 rounded-lg font-medium transition-colors",
              parsing || pendingCount === 0
                ? "bg-gray-700 text-gray-500 cursor-not-allowed"
                : "bg-blue-600 text-white hover:bg-blue-700"
            )}
          >
            Parse 10
          </button>
          
          <button
            onClick={() => startParsing(50)}
            disabled={parsing || pendingCount === 0}
            className={cn(
              "px-4 py-2 rounded-lg font-medium transition-colors",
              parsing || pendingCount === 0
                ? "bg-gray-700 text-gray-500 cursor-not-allowed"
                : "bg-blue-600 text-white hover:bg-blue-700"
            )}
          >
            Parse 50
          </button>
          
          <button
            onClick={() => startParsing(100)}
            disabled={parsing || pendingCount === 0}
            className={cn(
              "px-4 py-2 rounded-lg font-medium transition-colors",
              parsing || pendingCount === 0
                ? "bg-gray-700 text-gray-500 cursor-not-allowed"
                : "bg-blue-600 text-white hover:bg-blue-700"
            )}
          >
            Parse 100
          </button>

          <button
            onClick={() => startParsing(Math.min(pendingCount, 500))}
            disabled={parsing || pendingCount === 0}
            className={cn(
              "px-4 py-2 rounded-lg font-medium transition-colors",
              parsing || pendingCount === 0
                ? "bg-gray-700 text-gray-500 cursor-not-allowed"
                : "bg-green-600 text-white hover:bg-green-700"
            )}
          >
            Parse All ({Math.min(pendingCount, 500)})
          </button>
        </div>
      </div>

      {/* Parse Errors Details */}
      {parseErrors && parseErrors.length > 0 && (
        <div className="mt-4">
          <button
            onClick={() => setShowErrors(!showErrors)}
            className="flex items-center gap-2 text-red-400 hover:text-red-300 font-medium mb-2"
          >
            <span>⚠️ {parseErrors.length} Parse Error{parseErrors.length > 1 ? 's' : ''}</span>
            <svg
              className={cn("w-4 h-4 transition-transform", showErrors && "rotate-180")}
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
            </svg>
          </button>

          {showErrors && (
            <div className="space-y-3 max-h-96 overflow-y-auto">
              {parseErrors.map((err, idx) => (
                <div key={idx} className="bg-gray-900 border border-red-900/50 rounded-lg p-4">
                  <div className="flex items-start justify-between mb-2">
                    <span className="text-red-400 font-medium">Signal #{err.signal_id}</span>
                    <span className="text-xs text-gray-500">Error {idx + 1} of {parseErrors.length}</span>
                  </div>

                  {/* Error Message */}
                  <div className="mb-3">
                    <div className="text-xs text-gray-500 mb-1">Error:</div>
                    <div className="text-red-300 text-sm bg-red-950/30 rounded p-2">
                      {err.error}
                    </div>
                  </div>

                  {/* Raw Text */}
                  {err.raw_text && (
                    <div className="mb-3">
                      <div className="text-xs text-gray-500 mb-1">Original Message:</div>
                      <div className="text-gray-300 text-sm bg-gray-800 rounded p-2 font-mono max-h-32 overflow-y-auto whitespace-pre-wrap">
                        {err.raw_text}
                      </div>
                    </div>
                  )}

                  {/* Gemini Response */}
                  {err.gemini_response && (
                    <div>
                      <div className="text-xs text-gray-500 mb-1">Gemini AI Response:</div>
                      <div className="text-blue-300 text-sm bg-blue-950/30 rounded p-2 max-h-32 overflow-y-auto">
                        {err.gemini_response}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Info */}
      <div className="mt-4 text-xs text-gray-500">
        <p>💡 Tip: Gemini AI will filter out non-trading messages (ads, announcements) automatically.</p>
      </div>
    </div>
  );
}
