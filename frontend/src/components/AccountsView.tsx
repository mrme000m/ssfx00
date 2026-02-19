import { Account, ActiveView } from '../types';
import { cn } from '../utils/cn';
import BrokerSyncPanel from './BrokerSyncPanel';
import SymbolInfoPanel from './SymbolInfoPanel';

interface AccountsViewProps {
  accounts: Account[];
  selectedAccountId: string;
  setSelectedAccountId: (id: string) => void;
  setActiveView: (v: ActiveView) => void;
  onRemoveAccount: (id: string) => void;
}

export default function AccountsView({
  accounts,
  selectedAccountId,
  setSelectedAccountId,
  setActiveView,
  onRemoveAccount,
}: AccountsViewProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-white text-2xl font-bold">Telegram Accounts</h1>
          <p className="text-gray-400 text-sm mt-0.5">Manage all connected Telegram sessions</p>
        </div>
        <button
          onClick={() => setActiveView('add-account')}
          className="inline-flex items-center gap-2 bg-gradient-to-r from-blue-600 to-cyan-500 text-white text-sm font-semibold px-5 py-2.5 rounded-xl hover:opacity-90 transition-all shadow-lg shadow-blue-500/25"
        >
          ＋ Add New Account
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {accounts.map((acc) => (
          <div
            key={acc.id}
            className={cn(
              'bg-gray-800 border rounded-2xl p-5 transition-all cursor-pointer',
              selectedAccountId === String(acc.id)
                ? 'border-cyan-500 shadow-lg shadow-cyan-500/10'
                : 'border-gray-700 hover:border-gray-500'
            )}
            onClick={() => setSelectedAccountId(String(acc.id))}
          >
            <div className="flex items-start justify-between mb-4">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-cyan-500 flex items-center justify-center text-white font-bold text-sm">
                  {acc.label?.charAt(0) || acc.type?.charAt(0).toUpperCase() || 'A'}
                </div>
                <div>
                  <p className="text-white font-semibold">{acc.label || `${acc.type.toUpperCase()} Account`}</p>
                  <p className="text-gray-400 text-xs">{acc.type.toUpperCase()}</p>
                </div>
              </div>
              <div className="flex flex-col items-end gap-2">
                <span className={cn(
                  'text-xs font-medium px-2.5 py-1 rounded-full',
                  acc.is_active
                    ? 'bg-green-500/15 text-green-400'
                    : 'bg-red-500/15 text-red-400'
                )}>
                  ● {acc.is_active ? 'Active' : 'Inactive'}
                </span>
                {selectedAccountId === String(acc.id) && (
                  <span className="text-xs bg-cyan-500/15 text-cyan-400 px-2 py-0.5 rounded-full">Selected</span>
                )}
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3 mb-4 text-center">
              <div className="bg-gray-700/50 rounded-xl py-2">
                <p className="text-white font-bold">{acc.balance?.toFixed(0) || '—'}</p>
                <p className="text-gray-400 text-xs">Balance</p>
              </div>
              <div className="bg-gray-700/50 rounded-xl py-2">
                <p className="text-green-400 font-bold">{acc.equity?.toFixed(0) || '—'}</p>
                <p className="text-gray-400 text-xs">Equity</p>
              </div>
              <div className="bg-gray-700/50 rounded-xl py-2">
                <p className="text-violet-400 font-bold">{acc.currency || 'USD'}</p>
                <p className="text-gray-400 text-xs">Currency</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 mb-4 text-xs">
              <span className="bg-gray-700 text-gray-300 px-2 py-1 rounded-lg">
                🔗 {acc.type.toUpperCase()}
              </span>
              <span className="bg-gray-700 text-gray-300 px-2 py-1 rounded-lg">
                📅 {new Date(acc.created_at).toLocaleDateString()}
              </span>
            </div>

            <div className="flex gap-2">
              <button
                onClick={(e) => { e.stopPropagation(); setSelectedAccountId(String(acc.id)); setActiveView('channels'); }}
                className="flex-1 text-xs bg-gray-700 hover:bg-gray-600 text-gray-200 py-2 rounded-lg transition-colors"
              >
                Channels
              </button>
              <button
                onClick={(e) => { e.stopPropagation(); setSelectedAccountId(String(acc.id)); setActiveView('broker'); }}
                className="flex-1 text-xs bg-gray-700 hover:bg-gray-600 text-gray-200 py-2 rounded-lg transition-colors"
              >
                Settings
              </button>
              <button
                onClick={(e) => { e.stopPropagation(); onRemoveAccount(String(acc.id)); }}
                className="text-xs bg-red-500/10 hover:bg-red-500/20 text-red-400 px-3 py-2 rounded-lg transition-colors"
              >
                ✕
              </button>
            </div>

            {/* Broker Sync Panel - Expandable */}
            {selectedAccountId === String(acc.id) && acc.type === 'ctrader' && (
              <div className="mt-4 pt-4 border-t border-gray-700">
                <BrokerSyncPanel accountId={acc.id} />
              </div>
            )}
          </div>
        ))}

        {/* Symbol Info Panel for Selected Account */}
        {selectedAccountId && accounts.find(a => String(a.id) === selectedAccountId) && (
          <div className="lg:col-span-2">
            <SymbolInfoPanel accountId={parseInt(selectedAccountId)} />
          </div>
        )}

        {/* Add Account Card */}
        <button
          onClick={() => setActiveView('add-account')}
          className="border-2 border-dashed border-gray-600 rounded-2xl p-8 flex flex-col items-center justify-center gap-3 hover:border-cyan-500 hover:bg-cyan-500/5 transition-all group"
        >
          <div className="w-12 h-12 rounded-full bg-gray-700 group-hover:bg-cyan-500/20 flex items-center justify-center text-2xl transition-colors">
            ＋
          </div>
          <div className="text-center">
            <p className="text-gray-300 font-semibold group-hover:text-cyan-400 transition-colors">Add Telegram Account</p>
            <p className="text-gray-500 text-xs mt-1">Connect a new Telegram session</p>
          </div>
        </button>
      </div>
    </div>
  );
}
