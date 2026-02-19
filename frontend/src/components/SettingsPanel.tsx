/**
 * Settings Panel - Configuration and system settings
 * 
 * Consolidates account configuration, channel management, and system settings
 * Connected to backend /settings API
 */

import { useState, useEffect, useCallback } from 'react';
import { Account, SettingsResponse, SystemStatusResponse } from '../types';
import { cn } from '../utils/cn';
import apiClient from '../services/api';

interface SettingsPanelProps {
  accounts: Account[];
  onNavigate: (view: 'accounts' | 'channels' | 'broker') => void;
}

export default function SettingsPanel({ accounts, onNavigate }: SettingsPanelProps) {
  const [activeTab, setActiveTab] = useState<'general' | 'risk' | 'notifications'>('general');
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [settingsRes, statusRes] = await Promise.all([
        apiClient.getSettings(),
        apiClient.getSystemStatus(),
      ]);
      
      if (settingsRes.data) {
        setSettings(settingsRes.data as SettingsResponse);
      }
      if (statusRes.data) {
        setSystemStatus(statusRes.data as SystemStatusResponse);
      }
    } catch (err) {
      console.error('Failed to load settings:', err);
      setError('Failed to load settings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  const handleSave = async () => {
    if (!settings) return;
    
    setSaving(true);
    setError(null);
    try {
      await apiClient.updateSettings({
        general: settings.general,
        risk: settings.risk,
        notifications: settings.notifications,
      });
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      console.error('Failed to save settings:', err);
      setError('Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  const updateGeneralSetting = <K extends keyof SettingsResponse['general']>(
    key: K,
    value: SettingsResponse['general'][K]
  ) => {
    if (!settings) return;
    setSettings({
      ...settings,
      general: { ...settings.general, [key]: value },
    });
  };

  const updateRiskSetting = <K extends keyof SettingsResponse['risk']>(
    key: K,
    value: SettingsResponse['risk'][K]
  ) => {
    if (!settings) return;
    setSettings({
      ...settings,
      risk: { ...settings.risk, [key]: value },
    });
  };

  const updateNotificationPreference = <K extends keyof SettingsResponse['notifications']>(
    key: K,
    value: SettingsResponse['notifications'][K]
  ) => {
    if (!settings) return;
    setSettings({
      ...settings,
      notifications: { ...settings.notifications, [key]: value },
    });
  };

  const handleTestNotification = async (channel: 'telegram' | 'discord' | 'all') => {
    try {
      const result = await apiClient.sendTestNotification(channel);
      if (result.data?.success) {
        alert(`Test notification sent successfully via ${channel}!`);
      } else {
        alert(`Failed to send test notification: ${result.error || 'Unknown error'}`);
      }
    } catch (err) {
      console.error('Failed to send test notification:', err);
      alert('Failed to send test notification');
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="text-gray-400">Loading settings...</div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Settings</h1>
          <p className="text-gray-400 text-sm mt-1">Configure system preferences and risk parameters</p>
        </div>
        {systemStatus && (
          <div className={cn(
            "px-3 py-1.5 rounded-full text-xs font-medium",
            systemStatus.status === 'ok' 
              ? "bg-green-500/20 text-green-400"
              : systemStatus.status === 'degraded'
              ? "bg-yellow-500/20 text-yellow-400"
              : "bg-red-500/20 text-red-400"
          )}>
            System: {systemStatus.status.toUpperCase()}
          </div>
        )}
      </div>

      {/* Quick Access Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <QuickAccessCard
          icon="👤"
          title="Trading Accounts"
          description={`${accounts.length} account${accounts.length !== 1 ? 's' : ''} configured`}
          onClick={() => onNavigate('accounts')}
        />
        <QuickAccessCard
          icon="📡"
          title="Signal Channels"
          description="Manage Telegram channels"
          onClick={() => onNavigate('channels')}
        />
        <QuickAccessCard
          icon="🔗"
          title="Broker Settings"
          description="Configure broker connections"
          onClick={() => onNavigate('broker')}
        />
      </div>

      {/* System Status Card */}
      {systemStatus && (
        <div className="bg-gray-800 border border-gray-700 rounded-2xl p-5">
          <h2 className="text-white font-semibold mb-4">System Status</h2>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <StatusIndicator
              label="Database"
              status={systemStatus.database.status}
            />
            <StatusIndicator
              label="Telegram"
              status={systemStatus.telegram.connected ? 'connected' : 'disconnected'}
            />
            <StatusIndicator
              label="cTrader"
              status={systemStatus.ctrader.connected ? 'connected' : 'disconnected'}
              count={systemStatus.ctrader.accounts}
            />
            <StatusIndicator
              label="Notifications"
              status={systemStatus.notifications.enabled ? 'enabled' : 'disabled'}
            />
          </div>
        </div>
      )}

      {/* Error Display */}
      {error && (
        <div className="bg-red-500/10 border border-red-500/30 rounded-lg px-4 py-3">
          <p className="text-red-300 text-sm">{error}</p>
        </div>
      )}

      {/* Settings Tabs */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl overflow-hidden">
        <div className="flex border-b border-gray-700">
          <TabButton
            label="General"
            active={activeTab === 'general'}
            onClick={() => setActiveTab('general')}
          />
          <TabButton
            label="Risk Management"
            active={activeTab === 'risk'}
            onClick={() => setActiveTab('risk')}
          />
          <TabButton
            label="Notifications"
            active={activeTab === 'notifications'}
            onClick={() => setActiveTab('notifications')}
          />
        </div>

        <div className="p-6">
          {settings && (
            <>
              {activeTab === 'general' && (
                <GeneralSettings 
                  settings={settings.general} 
                  onChange={updateGeneralSetting}
                />
              )}
              {activeTab === 'risk' && (
                <RiskSettings 
                  settings={settings.risk} 
                  onChange={updateRiskSetting}
                />
              )}
              {activeTab === 'notifications' && (
                <NotificationSettings 
                  preferences={settings.notifications}
                  config={settings.notification_config}
                  onPreferenceChange={updateNotificationPreference}
                  onTestNotification={handleTestNotification}
                />
              )}
            </>
          )}
        </div>
      </div>

      {/* Save Button */}
      <div className="flex justify-end">
        <button 
          onClick={handleSave}
          disabled={saving}
          className={cn(
            'px-6 py-2.5 rounded-xl text-sm font-semibold transition shadow-lg',
            saving
              ? 'bg-gray-600 text-gray-300 cursor-not-allowed'
              : saved
              ? 'bg-green-500 text-white shadow-green-500/25'
              : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white shadow-blue-500/25 hover:opacity-90'
          )}>
          {saving ? 'Saving...' : saved ? '✓ Saved!' : 'Save Settings'}
        </button>
      </div>
    </div>
  );
}

function QuickAccessCard({ icon, title, description, onClick }: {
  icon: string;
  title: string;
  description: string;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="bg-gray-800 border border-gray-700 rounded-xl p-5 hover:border-cyan-500 transition-all text-left group"
    >
      <div className="flex items-start gap-3">
        <div className="text-2xl">{icon}</div>
        <div className="flex-1">
          <h3 className="text-white font-semibold mb-1 group-hover:text-cyan-400 transition">{title}</h3>
          <p className="text-gray-400 text-sm">{description}</p>
        </div>
        <div className="text-gray-500 group-hover:text-cyan-400 transition">→</div>
      </div>
    </button>
  );
}

function TabButton({ label, active, onClick }: {
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "px-6 py-3 text-sm font-medium transition-colors relative",
        active
          ? "text-cyan-400"
          : "text-gray-400 hover:text-white"
      )}
    >
      {label}
      {active && (
        <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-cyan-400" />
      )}
    </button>
  );
}

function StatusIndicator({ label, status, count }: {
  label: string;
  status: string;
  count?: number;
}) {
  const statusColor = {
    online: 'bg-green-500',
    connected: 'bg-green-500',
    enabled: 'bg-green-500',
    offline: 'bg-red-500',
    disconnected: 'bg-gray-500',
    disabled: 'bg-gray-500',
    error: 'bg-red-500',
  }[status] || 'bg-gray-500';

  return (
    <div className="bg-gray-700/50 rounded-lg p-3">
      <div className="flex items-center gap-2 mb-1">
        <div className={cn("w-2 h-2 rounded-full", statusColor)} />
        <span className="text-gray-400 text-xs">{label}</span>
      </div>
      <p className="text-white text-sm font-medium capitalize">
        {status}
        {count !== undefined && count > 0 && ` (${count})`}
      </p>
    </div>
  );
}

function GeneralSettings({ settings, onChange }: {
  settings: SettingsResponse['general'];
  onChange: <K extends keyof SettingsResponse['general']>(
    key: K,
    value: SettingsResponse['general'][K]
  ) => void;
}) {
  return (
    <div className="space-y-6">
      <SettingRow
        label="Auto-parse signals"
        description="Automatically parse incoming Telegram messages using AI"
        control={
          <ToggleSwitch 
            checked={settings.auto_parse_signals} 
            onChange={(v) => onChange('auto_parse_signals', v)}
          />
        }
      />
      <SettingRow
        label="Auto-execute trades"
        description="Automatically execute parsed signals without manual approval"
        control={
          <ToggleSwitch 
            checked={settings.auto_execute_signals} 
            onChange={(v) => onChange('auto_execute_signals', v)}
          />
        }
      />
      <SettingRow
        label="Enable sound notifications"
        description="Play sound alerts for new signals and trade events"
        control={
          <ToggleSwitch 
            checked={settings.enable_sound_notifications} 
            onChange={(v) => onChange('enable_sound_notifications', v)}
          />
        }
      />
      <SettingRow
        label="Dashboard refresh rate"
        description="How often to update live position data"
        control={
          <select 
            value={settings.dashboard_refresh_rate}
            onChange={(e) => onChange('dashboard_refresh_rate', parseInt(e.target.value))}
            className="bg-gray-700 text-white px-3 py-2 rounded-lg text-sm border border-gray-600 focus:outline-none focus:border-cyan-500"
          >
            <option value={1}>1 second</option>
            <option value={5}>5 seconds</option>
            <option value={10}>10 seconds</option>
            <option value={30}>30 seconds</option>
          </select>
        }
      />
      <SettingRow
        label="Timezone"
        description="Display times in your local timezone"
        control={
          <select 
            value={settings.timezone}
            onChange={(e) => onChange('timezone', e.target.value)}
            className="bg-gray-700 text-white px-3 py-2 rounded-lg text-sm border border-gray-600 focus:outline-none focus:border-cyan-500"
          >
            {['UTC-8', 'UTC-5', 'UTC+0', 'UTC+1', 'UTC+2', 'UTC+3', 'UTC+5:30', 'UTC+8', 'UTC+9'].map(tz => (
              <option key={tz} value={tz}>{tz}</option>
            ))}
          </select>
        }
      />
    </div>
  );
}

function RiskSettings({ settings, onChange }: {
  settings: SettingsResponse['risk'];
  onChange: <K extends keyof SettingsResponse['risk']>(
    key: K,
    value: SettingsResponse['risk'][K]
  ) => void;
}) {
  return (
    <div className="space-y-6">
      <SettingRow
        label="Max risk per trade"
        description="Maximum percentage of balance to risk on a single trade"
        control={
          <input
            type="number"
            value={settings.max_risk_percent}
            onChange={(e) => onChange('max_risk_percent', parseFloat(e.target.value))}
            step="0.1"
            min="0"
            max="10"
            className="bg-gray-700 text-white px-3 py-2 rounded-lg text-sm border border-gray-600 focus:outline-none focus:border-cyan-500 w-24"
          />
        }
      />
      <SettingRow
        label="Max daily drawdown"
        description="Stop trading if daily loss exceeds this percentage"
        control={
          <input
            type="number"
            value={settings.max_daily_drawdown_percent}
            onChange={(e) => onChange('max_daily_drawdown_percent', parseFloat(e.target.value))}
            step="0.1"
            min="0"
            max="20"
            className="bg-gray-700 text-white px-3 py-2 rounded-lg text-sm border border-gray-600 focus:outline-none focus:border-cyan-500 w-24"
          />
        }
      />
      <SettingRow
        label="Max concurrent trades"
        description="Maximum number of open positions allowed simultaneously"
        control={
          <input
            type="number"
            value={settings.max_concurrent_trades}
            onChange={(e) => onChange('max_concurrent_trades', parseInt(e.target.value))}
            min="1"
            max="100"
            className="bg-gray-700 text-white px-3 py-2 rounded-lg text-sm border border-gray-600 focus:outline-none focus:border-cyan-500 w-24"
          />
        }
      />
      <SettingRow
        label="Default lot multiplier"
        description="Multiply signal lot sizes by this factor"
        control={
          <input
            type="number"
            value={settings.default_lot_multiplier}
            onChange={(e) => onChange('default_lot_multiplier', parseFloat(e.target.value))}
            step="0.1"
            min="0.1"
            max="10"
            className="bg-gray-700 text-white px-3 py-2 rounded-lg text-sm border border-gray-600 focus:outline-none focus:border-cyan-500 w-24"
          />
        }
      />
    </div>
  );
}

function NotificationSettings({ preferences, config, onPreferenceChange, onTestNotification }: {
  preferences: SettingsResponse['notifications'];
  config: SettingsResponse['notification_config'];
  onPreferenceChange: <K extends keyof SettingsResponse['notifications']>(
    key: K,
    value: SettingsResponse['notifications'][K]
  ) => void;
  onTestNotification: (channel: 'telegram' | 'discord' | 'all') => void;
}) {
  return (
    <div className="space-y-6">
      {/* Notification Channel Status */}
      <div className="bg-gray-700/30 rounded-xl p-4 space-y-3">
        <h3 className="text-white font-medium text-sm">Notification Channels</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="flex items-center justify-between bg-gray-700/50 rounded-lg p-3">
            <div className="flex items-center gap-2">
              <span className="text-lg">📱</span>
              <div>
                <p className="text-white text-sm font-medium">Telegram Bot</p>
                <p className="text-gray-400 text-xs">
                  {config.telegram_bot_enabled 
                    ? 'Configured' 
                    : 'Not configured (set ADMIN_TG_BOT_TOKEN & ADMIN_TG_USER_ID)'}
                </p>
              </div>
            </div>
            {config.telegram_bot_enabled && (
              <button
                onClick={() => onTestNotification('telegram')}
                className="text-xs bg-cyan-500/20 text-cyan-400 px-3 py-1.5 rounded-lg hover:bg-cyan-500/30 transition"
              >
                Test
              </button>
            )}
          </div>
          <div className="flex items-center justify-between bg-gray-700/50 rounded-lg p-3">
            <div className="flex items-center gap-2">
              <span className="text-lg">💬</span>
              <div>
                <p className="text-white text-sm font-medium">Discord Webhook</p>
                <p className="text-gray-400 text-xs">
                  {config.discord_enabled 
                    ? 'Configured' 
                    : 'Not configured (set DISCORD_WEBHOOK_URL)'}
                </p>
              </div>
            </div>
            {config.discord_enabled && (
              <button
                onClick={() => onTestNotification('discord')}
                className="text-xs bg-cyan-500/20 text-cyan-400 px-3 py-1.5 rounded-lg hover:bg-cyan-500/30 transition"
              >
                Test
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Notification Preferences */}
      <div className="space-y-1">
        <h3 className="text-white font-medium text-sm mb-3">Notification Events</h3>
        <SettingRow
          label="Signal received"
          description="Notify when a new signal is received from Telegram"
          control={
            <ToggleSwitch 
              checked={preferences.notify_signal_received} 
              onChange={(v) => onPreferenceChange('notify_signal_received', v)}
            />
          }
        />
        <SettingRow
          label="Trade opened"
          description="Notify when a trade is successfully executed"
          control={
            <ToggleSwitch 
              checked={preferences.notify_trade_opened} 
              onChange={(v) => onPreferenceChange('notify_trade_opened', v)}
            />
          }
        />
        <SettingRow
          label="Trade closed"
          description="Notify when a position is closed (TP/SL hit or manual)"
          control={
            <ToggleSwitch 
              checked={preferences.notify_trade_closed} 
              onChange={(v) => onPreferenceChange('notify_trade_closed', v)}
            />
          }
        />
        <SettingRow
          label="Execution errors"
          description="Notify when a signal fails to execute"
          control={
            <ToggleSwitch 
              checked={preferences.notify_execution_error} 
              onChange={(v) => onPreferenceChange('notify_execution_error', v)}
            />
          }
        />
        <SettingRow
          label="Daily summary"
          description="Receive end-of-day trading summary"
          control={
            <ToggleSwitch 
              checked={preferences.notify_daily_summary} 
              onChange={(v) => onPreferenceChange('notify_daily_summary', v)}
            />
          }
        />
      </div>
    </div>
  );
}

function SettingRow({ label, description, control }: {
  label: string;
  description: string;
  control: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between py-3 border-b border-gray-700 last:border-0">
      <div className="flex-1">
        <p className="text-white font-medium">{label}</p>
        <p className="text-gray-400 text-sm mt-0.5">{description}</p>
      </div>
      <div className="ml-4">
        {control}
      </div>
    </div>
  );
}

function ToggleSwitch({ checked, onChange }: { checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <button
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 items-center rounded-full transition-colors",
        checked ? "bg-cyan-500" : "bg-gray-600"
      )}
    >
      <span
        className={cn(
          "inline-block h-4 w-4 transform rounded-full bg-white transition-transform",
          checked ? "translate-x-6" : "translate-x-1"
        )}
      />
    </button>
  );
}
