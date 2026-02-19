import { useState, useEffect } from 'react';
import { cn } from '../utils/cn';
import { useTelegram } from '../contexts/TelegramContext';
import TelegramSessionModal from './TelegramSessionModal';
import RiskSettingsPanel from './RiskSettingsPanel';
import apiClient from '../services/api';

export default function SettingsView() {
  const { session, loading } = useTelegram();
  const [showTelegramModal, setShowTelegramModal] = useState(false);
  const [notifyEmail, setNotifyEmail] = useState(true);
  const [notifyTelegram, setNotifyTelegram] = useState(true);
  const [timezone, setTimezone] = useState('UTC+0');
  const [saved, setSaved] = useState(false);
  const [accounts, setAccounts] = useState<any[]>([]);
  const [loadingAccounts, setLoadingAccounts] = useState(true);

  useEffect(() => {
    fetchAccounts();
  }, []);

  const fetchAccounts = async () => {
    setLoadingAccounts(true);
    try {
      const response = await apiClient.getAccounts();
      setAccounts(response.data || []);
    } catch (error) {
      console.error('Failed to fetch accounts:', error);
    } finally {
      setLoadingAccounts(false);
    }
  };

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h1 className="text-white text-2xl font-bold">Settings</h1>
        <p className="text-gray-400 text-sm mt-0.5">Configure application preferences and integrations</p>
      </div>

      {/* Telegram Session */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-white font-semibold">Telegram Session</h2>
          <span className={`px-3 py-1 rounded-full text-xs font-medium ${
            session.connected 
              ? 'bg-green-500/20 text-green-400' 
              : 'bg-red-500/20 text-red-400'
          }`}>
            {loading ? 'Checking...' : session.connected ? 'Connected' : 'Disconnected'}
          </span>
        </div>
        
        {session.connected ? (
          <div className="bg-green-500/10 border border-green-500/30 rounded-lg px-4 py-3">
            <p className="text-green-300 text-sm">
              Connected as <strong>{session.phone}</strong>
            </p>
          </div>
        ) : (
          <div className="bg-yellow-500/10 border border-yellow-500/30 rounded-lg px-4 py-3">
            <p className="text-yellow-300 text-sm">
              You need to connect your Telegram account to start monitoring channels.
            </p>
          </div>
        )}
        
        <button
          onClick={() => setShowTelegramModal(true)}
          className="bg-gradient-to-r from-blue-600 to-cyan-500 text-white font-semibold px-6 py-2.5 rounded-lg hover:opacity-90 transition"
        >
          {session.connected ? 'Reconnect Account' : 'Connect Telegram'}
        </button>
      </div>

      {/* Notifications */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-4">
        <h2 className="text-white font-semibold">Notifications</h2>
        <div className="space-y-3">
          {[
            { label: 'Email Notifications', sub: 'Receive signal execution alerts by email', value: notifyEmail, set: setNotifyEmail },
            { label: 'Telegram Notifications', sub: 'Get alerts via Telegram bot', value: notifyTelegram, set: setNotifyTelegram },
          ].map(n => (
            <div key={n.label} className="flex items-center justify-between">
              <div>
                <p className="text-gray-200 text-sm font-medium">{n.label}</p>
                <p className="text-gray-500 text-xs">{n.sub}</p>
              </div>
              <label className="relative inline-flex items-center cursor-pointer">
                <input type="checkbox" checked={n.value} onChange={e => n.set(e.target.checked)} className="sr-only peer" />
                <div className="w-10 h-5 bg-gray-600 peer-checked:bg-cyan-500 rounded-full transition-colors after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:after:translate-x-5" />
              </label>
            </div>
          ))}
        </div>
      </div>

      {/* Preferences */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-4">
        <h2 className="text-white font-semibold">Preferences</h2>
        <div>
          <label className="text-gray-300 text-xs font-medium block mb-1.5">Timezone</label>
          <select value={timezone} onChange={e => setTimezone(e.target.value)}
            className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500">
            {['UTC-8', 'UTC-5', 'UTC+0', 'UTC+1', 'UTC+2', 'UTC+3', 'UTC+5:30', 'UTC+8', 'UTC+9'].map(tz => (
              <option key={tz} value={tz}>{tz}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Risk Management Settings */}
      {!loadingAccounts && accounts.length > 0 && (
        <RiskSettingsPanel accounts={accounts} onUpdate={fetchAccounts} />
      )}

      {/* API Configuration */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5 space-y-4">
        <h2 className="text-white font-semibold">API Configuration</h2>
        <p className="text-gray-400 text-sm">Configure backend API connection settings and authentication tokens</p>
        <div>
          <label className="text-gray-300 text-xs font-medium block mb-1.5">API Endpoint</label>
          <input type="text" placeholder="https://api.example.com" className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
        </div>
        <div>
          <label className="text-gray-300 text-xs font-medium block mb-1.5">API Key</label>
          <div className="flex gap-2">
            <input type="password" placeholder="Enter your API key" className="flex-1 bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500" />
            <button className="bg-gray-700 hover:bg-gray-600 text-gray-300 text-sm px-4 py-2.5 rounded-xl transition">Show</button>
          </div>
        </div>
      </div>

      <div className="flex justify-end">
        <button onClick={handleSave}
          className={cn(
            'px-6 py-2.5 rounded-xl text-sm font-semibold transition shadow-lg',
            saved
              ? 'bg-green-500 text-white shadow-green-500/25'
              : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white shadow-blue-500/25 hover:opacity-90'
          )}>
          {saved ? '✓ Saved!' : 'Save Settings'}
        </button>
      </div>

      {/* Telegram Session Modal */}
      <TelegramSessionModal
        isOpen={showTelegramModal}
        onClose={() => setShowTelegramModal(false)}
        onSuccess={() => {
          console.log('Telegram session connected');
        }}
      />
    </div>
  );
}
