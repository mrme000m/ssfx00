import { useEffect, useMemo, useState } from 'react';
import { cn } from '../utils/cn';
import apiClient from '../services/api';

interface ChannelSearchResult {
  id: number;
  title: string;
  username?: string | null;
  source?: 'subscribed' | 'dialogs' | 'global';
  is_subscribed?: boolean;
  is_enabled?: boolean | null;
}

interface ChannelSearchBoxProps {
  onChannelSelected: (channel: ChannelSearchResult) => void;
}

export default function ChannelSearchBox({ onChannelSelected }: ChannelSearchBoxProps) {
  const [input, setInput] = useState('');
  const [includeGlobal, setIncludeGlobal] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [results, setResults] = useState<ChannelSearchResult[]>([]);
  const [telegramConnected, setTelegramConnected] = useState(true);
  const [error, setError] = useState('');

  const handleSearch = async (query: string = input) => {
    setIsSearching(true);
    setError('');

    try {
      const response = await apiClient.searchTelegramChannels(query.trim(), includeGlobal, 50);
      if (response.error) {
        setError(response.error);
        setResults([]);
      } else {
        setTelegramConnected(Boolean(response.data?.telegram_connected));
        setResults(response.data?.results ?? []);
      }
    } catch {
      setError('Failed to search channels. Make sure Telegram is connected.');
      setResults([]);
    } finally {
      setIsSearching(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => {
      void handleSearch(input);
    }, 250);
    return () => clearTimeout(timer);
  }, [input, includeGlobal]);

  const handleAdd = (channel: ChannelSearchResult) => {
    if (channel.is_subscribed) return;
    onChannelSelected(channel);
    setError('');
  };

  const sourceLabel = (source?: ChannelSearchResult['source']) => {
    if (source === 'subscribed') return 'Subscribed';
    if (source === 'global') return 'Global';
    return 'Dialogs';
  };

  const subtitle = useMemo(() => {
    if (isSearching) return 'Searching channels...';
    if (results.length === 0) return 'No channels found';
    return `${results.length} channel${results.length === 1 ? '' : 's'} found`;
  }, [isSearching, results.length]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') {
      void handleSearch();
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <label className="text-gray-300 text-sm font-medium block mb-2">
          Search for Telegram Channel
        </label>
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Search by name, @username, or numeric channel ID"
            className="flex-1 bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500 transition"
            disabled={isSearching}
          />
          <button
            onClick={() => void handleSearch()}
            disabled={isSearching}
            className={cn(
              'px-6 py-3 rounded-xl font-semibold transition-all',
              isSearching
                ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                : 'bg-blue-600 hover:bg-blue-500 text-white'
            )}
          >
            {isSearching ? (
              <div className="flex items-center gap-2">
                <svg className="animate-spin h-4 w-4" fill="none" viewBox="0 0 24 24">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                </svg>
                <span>Searching...</span>
              </div>
            ) : (
              '🔍 Search'
            )}
          </button>
        </div>

        <div className="mt-3 flex items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm text-gray-300">
            <input
              type="checkbox"
              checked={includeGlobal}
              onChange={(e) => setIncludeGlobal(e.target.checked)}
              className="rounded border-gray-500 bg-gray-700 text-cyan-500 focus:ring-cyan-500"
            />
            Search all Telegram channels
          </label>
          <span className="text-xs text-gray-400">{subtitle}</span>
        </div>

        {!telegramConnected && (
          <div className="mt-3 bg-yellow-500/10 border border-yellow-500/30 rounded-xl p-3">
            <p className="text-yellow-300 text-sm">
              Telegram is not connected. Showing channels already subscribed in this app.
            </p>
          </div>
        )}
        
        {error && (
          <div className="mt-3 bg-red-500/10 border border-red-500/30 rounded-xl p-3 flex items-start gap-2">
            <svg className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <p className="text-red-400 text-sm">{error}</p>
          </div>
        )}
      </div>

      <div className="space-y-3">
        {results.map((result) => (
          <div
            key={`${result.id}-${result.source ?? 'dialogs'}`}
            className={cn(
              'rounded-xl p-4 border',
              result.is_subscribed
                ? 'bg-green-500/10 border-green-500/30'
                : 'bg-gray-800 border-gray-700'
            )}
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <p className="text-white font-semibold text-lg mb-1 truncate">{result.title}</p>
                <div className="flex flex-wrap gap-2 text-sm">
                  {result.username && (
                    <span className="bg-gray-700 text-cyan-400 px-2 py-1 rounded-lg font-mono">
                      @{result.username}
                    </span>
                  )}
                  <span className="bg-gray-700 text-gray-300 px-2 py-1 rounded-lg font-mono">ID: {result.id}</span>
                  <span className="bg-gray-700 text-gray-300 px-2 py-1 rounded-lg">{sourceLabel(result.source)}</span>
                  {result.is_subscribed && (
                    <span className={cn(
                      'px-2 py-1 rounded-lg',
                      result.is_enabled === false ? 'bg-gray-700 text-gray-300' : 'bg-green-500/20 text-green-300'
                    )}>
                      {result.is_enabled === false ? 'Subscribed (Disabled)' : 'Subscribed'}
                    </span>
                  )}
                </div>
              </div>
              <button
                onClick={() => handleAdd(result)}
                disabled={Boolean(result.is_subscribed)}
                className={cn(
                  'font-semibold px-4 py-2 rounded-xl transition flex-shrink-0',
                  result.is_subscribed
                    ? 'bg-gray-700 text-gray-400 cursor-not-allowed'
                    : 'bg-green-600 hover:bg-green-500 text-white'
                )}
              >
                {result.is_subscribed ? 'Added' : '＋ Add Channel'}
              </button>
            </div>
          </div>
        ))}

        {!isSearching && results.length === 0 && (
          <div className="text-gray-400 text-sm bg-gray-800 border border-gray-700 rounded-xl p-4">
            No channels match your search.
          </div>
        )}
      </div>

      <div className="bg-blue-500/10 border border-blue-500/20 rounded-xl p-4">
        <div className="flex items-start gap-2">
          <svg className="w-5 h-5 text-blue-400 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          <div className="text-sm text-blue-300">
            <p className="font-medium mb-1">How to search:</p>
            <ul className="list-disc list-inside space-y-1 text-blue-200">
              <li><span className="font-mono">gold scalping</span> - Matches all words</li>
              <li><span className="font-mono">gold*us30</span> - Wildcard-style term search</li>
              <li><span className="font-mono">@username</span> or <span className="font-mono">-1001234567890</span> supported</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
