import { useState, useEffect } from 'react';
import { ActiveView, Account } from './types';
import Sidebar from './components/Sidebar';
import Dashboard from './components/Dashboard';
import LiveDashboard from './components/LiveDashboard';
import SettingsPanel from './components/SettingsPanel';
import AccountsView from './components/AccountsView';
import AddAccountWizard from './components/AddAccountWizard';
import ChannelsView from './components/ChannelsView';
import BrokerView from './components/BrokerView';
import SignalsView from './components/SignalsView';
import TradesView from './components/TradesView';
import LogsView from './components/LogsView';
import SettingsView from './components/SettingsView';
import ConnectionStatus from './components/ConnectionStatus';
import LoginForm from './components/LoginForm';
import apiClient from './services/api';
import wsClient from './services/websocket';
import { useBackendStatus } from './hooks/useBackendStatus';

export function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [activeView, setActiveView] = useState<ActiveView>('dashboard');
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string>('');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { status: backendStatus} = useBackendStatus();

  // Check if user is already authenticated on mount
  useEffect(() => {
    const token = localStorage.getItem('auth_token');
    if (token) {
      setIsAuthenticated(true);
    }
  }, []);

  const selectedAccount = accounts.find((a) => String(a.id) === selectedAccountId) ?? accounts[0];

  // Initialize WebSocket and fetch data when backend is online and authenticated
  useEffect(() => {
    if (backendStatus === 'online' && isAuthenticated) {
      wsClient.connect();
      fetchAccounts();
    }

    return () => {
      if (backendStatus === 'online' && isAuthenticated) {
        wsClient.disconnect();
      }
    };
  }, [backendStatus, isAuthenticated]);

  const fetchAccounts = async () => {
    try {
      const response = await apiClient.getAccounts();
      if (response.data) {
        setAccounts(response.data);
        if (response.data.length > 0 && !selectedAccountId) {
          setSelectedAccountId(String(response.data[0].id));
        }
      }
    } catch (error) {
      console.error('Failed to fetch accounts:', error);
    }
  };

  const handleRemoveAccount = async (id: string) => {
    try {
      await apiClient.deleteAccount(id);
      await fetchAccounts();
      if (selectedAccountId === id && accounts.length > 1) {
        setSelectedAccountId(String(accounts.find((a) => String(a.id) !== id)?.id || ''));
      }
    } catch (error) {
      console.error('Failed to remove account:', error);
    }
  };

  // Show login form if not authenticated
  if (!isAuthenticated) {
    return <LoginForm onSuccess={() => setIsAuthenticated(true)} />;
  }

  const renderView = () => {
    switch (activeView) {
      case 'dashboard':
        return <LiveDashboard accounts={accounts} selectedAccountId={selectedAccountId} />;
      case 'accounts':
        return (
          <AccountsView
            accounts={accounts}
            selectedAccountId={selectedAccountId}
            setSelectedAccountId={setSelectedAccountId}
            setActiveView={setActiveView}
            onRemoveAccount={handleRemoveAccount}
          />
        );
      case 'add-account':
        return (
          <AddAccountWizard
            onSuccess={() => {
              fetchAccounts();
              setActiveView('accounts');
            }}
            onCancel={() => setActiveView('accounts')}
          />
        );
      case 'channels':
        return <ChannelsView />;
      case 'broker':
        return <BrokerView account={selectedAccount} />;
      case 'signals':
        return <SignalsView accounts={accounts} />;
      case 'trades':
        return <TradesView accounts={accounts} />;
      case 'logs':
        return <LogsView />;
      case 'settings':
        return <SettingsPanel accounts={accounts} onNavigate={(view) => setActiveView(view)} />;
      default:
        return <LiveDashboard accounts={accounts} selectedAccountId={selectedAccountId} />;
    }
  };

  return (
    <div className="flex min-h-screen bg-gray-950 font-sans">
      {/* Sidebar */}
      <Sidebar
        activeView={activeView}
        setActiveView={setActiveView}
        accounts={accounts}
        selectedAccountId={selectedAccountId}
        setSelectedAccountId={setSelectedAccountId}
        sidebarOpen={sidebarOpen}
        setSidebarOpen={setSidebarOpen}
      />

      {/* Main content */}
      <div className="flex-1 lg:ml-64 flex flex-col min-h-screen">
        {/* Top bar */}
        <header className="sticky top-0 z-10 bg-gray-900/90 backdrop-blur border-b border-gray-800 px-4 sm:px-6 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            {/* Hamburger */}
            <button
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden text-gray-400 hover:text-white"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>
            {/* Breadcrumb */}
            <div className="flex items-center gap-2 text-sm">
              <span className="text-gray-500">cTrader</span>
              <span className="text-gray-600">/</span>
              <span className="text-white font-medium capitalize">
                {activeView === 'add-account' ? 'Add Account' : activeView}
              </span>
            </div>
          </div>
          <div className="flex items-center gap-3">
            {/* Connection Status */}
            <ConnectionStatus />
            
            {/* Account quick switcher */}
            {selectedAccount && (
              <div className="hidden sm:flex items-center gap-2 bg-gray-800 border border-gray-700 rounded-xl px-3 py-1.5 text-sm">
                <span className={`w-1.5 h-1.5 rounded-full ${selectedAccount.is_active ? 'bg-green-400' : 'bg-red-400'}`} />
                <span className="text-gray-300 max-w-[140px] truncate">{selectedAccount.label}</span>
              </div>
            )}
            {/* Notification bell */}
            <button className="relative text-gray-400 hover:text-white transition">
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6 6 0 10-12 0v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
              </svg>
              <span className="absolute -top-1 -right-1 w-4 h-4 bg-red-500 rounded-full text-white text-xs flex items-center justify-center">3</span>
            </button>
            <button
              onClick={() => setActiveView('add-account')}
              className="hidden sm:inline-flex items-center gap-1.5 bg-gradient-to-r from-blue-600 to-cyan-500 text-white text-xs font-semibold px-3.5 py-2 rounded-xl hover:opacity-90 transition shadow-lg shadow-blue-500/20"
            >
              ＋ Add Account
            </button>
          </div>
        </header>

        {/* Page content */}
        <main className="flex-1 px-4 sm:px-6 py-6 overflow-auto">
          {renderView()}
        </main>

        {/* Footer */}
        <footer className="border-t border-gray-800 px-6 py-3 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-gray-500">
          <span>© 2024 cTrader Async · Signal Copier</span>
          <div className="flex items-center gap-4">
            <a href="#" className="hover:text-gray-300 transition">Docs</a>
            <a href="#" className="hover:text-gray-300 transition">Support</a>
          </div>
        </footer>
      </div>
    </div>
  );
}
