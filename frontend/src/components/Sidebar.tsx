import { ActiveView, Account } from '../types';
import { cn } from '../utils/cn';

interface SidebarProps {
  activeView: ActiveView;
  setActiveView: (v: ActiveView) => void;
  accounts: Account[];
  selectedAccountId: string;
  setSelectedAccountId: (id: string) => void;
  sidebarOpen: boolean;
  setSidebarOpen: (o: boolean) => void;
}

const navItems: { id: ActiveView; label: string; icon: string }[] = [
  { id: 'dashboard', label: 'Dashboard', icon: '📊' },
  { id: 'accounts', label: 'Accounts', icon: '👤' },
  { id: 'channels', label: 'Source Channels', icon: '📡' },
  { id: 'broker', label: 'Broker Config', icon: '🔗' },
  { id: 'signals', label: 'Signals', icon: '⚡' },
  { id: 'trades', label: 'Trades', icon: '📈' },
  { id: 'logs', label: 'Activity Logs', icon: '📋' },
  { id: 'settings', label: 'Settings', icon: '⚙️' },
];

export default function Sidebar({
  activeView,
  setActiveView,
  accounts,
  selectedAccountId,
  setSelectedAccountId,
  sidebarOpen,
  setSidebarOpen,
}: SidebarProps) {
  return (
    <>
      {/* Mobile overlay */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-black/50 z-20 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={cn(
          'fixed top-0 left-0 h-full w-64 bg-gray-900 flex flex-col z-30 transition-transform duration-300',
          sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        )}
      >
        {/* Logo */}
        <div className="flex items-center gap-3 px-5 py-5 border-b border-gray-700">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-500 to-cyan-400 flex items-center justify-center text-lg shadow-lg shadow-blue-500/30">
            ⚡
          </div>
          <div>
            <p className="text-white font-bold text-sm leading-tight">cTrader Async</p>
            <p className="text-cyan-400 text-xs">Signal Copier</p>
          </div>
          <button
            className="ml-auto text-gray-400 hover:text-white lg:hidden"
            onClick={() => setSidebarOpen(false)}
          >
            ✕
          </button>
        </div>

        {/* Account Switcher */}
        <div className="px-4 py-3 border-b border-gray-700">
          <p className="text-gray-400 text-xs uppercase font-semibold mb-2 tracking-wider">Active Account</p>
          <select
            value={selectedAccountId}
            onChange={(e) => setSelectedAccountId(e.target.value)}
            className="w-full bg-gray-800 text-white text-sm rounded-lg px-3 py-2 border border-gray-600 focus:outline-none focus:border-cyan-500"
          >
            {accounts.map((acc) => (
              <option key={acc.id} value={String(acc.id)}>
                {acc.label}
              </option>
            ))}
          </select>
          <div className="flex items-center gap-1.5 mt-2">
            {accounts.find((a) => String(a.id) === selectedAccountId)?.is_active ? (
              <>
                <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse" />
                <span className="text-green-400 text-xs">Active</span>
              </>
            ) : (
              <>
                <span className="w-2 h-2 rounded-full bg-red-400" />
                <span className="text-red-400 text-xs">Inactive</span>
              </>
            )}
          </div>
        </div>

        {/* Nav */}
        <nav className="flex-1 px-3 py-4 space-y-0.5 overflow-y-auto">
          {navItems.map((item) => (
            <button
              key={item.id}
              onClick={() => { setActiveView(item.id); setSidebarOpen(false); }}
              className={cn(
                'w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-all',
                activeView === item.id
                  ? 'bg-gradient-to-r from-blue-600 to-cyan-600 text-white shadow-lg shadow-blue-500/20'
                  : 'text-gray-400 hover:text-white hover:bg-gray-800'
              )}
            >
              <span className="text-base">{item.icon}</span>
              {item.label}
              {item.id === 'accounts' && (
                <span className="ml-auto bg-gray-700 text-gray-300 text-xs rounded-full px-2 py-0.5">
                  {accounts.length}
                </span>
              )}
            </button>
          ))}
        </nav>

        {/* Add Account CTA */}
        <div className="px-4 py-4 border-t border-gray-700">
          <button
            onClick={() => { setActiveView('add-account'); setSidebarOpen(false); }}
            className={cn(
              'w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg text-sm font-semibold transition-all border-2 border-dashed',
              activeView === 'add-account'
                ? 'border-cyan-500 bg-cyan-500/10 text-cyan-400'
                : 'border-gray-600 text-gray-400 hover:border-cyan-500 hover:text-cyan-400'
            )}
          >
            <span className="text-lg">＋</span> Add Telegram Account
          </button>
        </div>

        {/* Status Footer */}
        <div className="px-4 py-3 border-t border-gray-700">
          <button
            onClick={() => {
              localStorage.removeItem('auth_token');
              window.location.reload();
            }}
            className="w-full text-gray-400 hover:text-white text-xs transition flex items-center justify-center gap-2"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
            </svg>
            Sign Out
          </button>
        </div>
      </aside>
    </>
  );
}
