import { useState, useEffect } from 'react';
import { cn } from '../utils/cn';
import apiClient from '../services/api';
import ChannelSearchBox from './ChannelSearchBox';

interface Channel {
  id: number;
  tg_channel_id: string;
  name: string;
  is_enabled: boolean;
  lot_multiplier: number;
  symbol_filter: string;
  cooldown_min: number;
  last_signal_at?: string;
  created_at: string;
}

export default function ChannelsView() {
  const [channels, setChannels] = useState<Channel[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [editingChannel, setEditingChannel] = useState<number | null>(null);
  const [exportingChannel, setExportingChannel] = useState<number | null>(null);

  // Fetch channels when component mounts
  useEffect(() => {
    fetchChannels();
  }, []);

  const fetchChannels = async () => {
    try {
      const response = await apiClient.getChannels();
      if (response.data) {
        setChannels(response.data);
      }
    } catch (error) {
      console.error('Failed to fetch channels:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleChannelSelected = async (result: { id: number; title: string; username?: string }) => {
    setSaving(true);
    try {
      const response = await apiClient.createChannel({
        tg_channel_id: String(result.id),
        name: result.title,
        is_enabled: true,
        lot_multiplier: 1.0,
        symbol_filter: '',
        cooldown_min: 0,
      });

      if (response.data) {
        await fetchChannels();
      } else if (response.error) {
        alert(`Error: ${response.error}`);
      }
    } catch (error) {
      console.error('Failed to add channel:', error);
      alert('Failed to add channel');
    } finally {
      setSaving(false);
    }
  };

  const toggleChannel = async (channel: Channel) => {
    try {
      const response = await apiClient.updateChannel(String(channel.id), {
        is_enabled: !channel.is_enabled,
      });

      if (response.data) {
        await fetchChannels();
      }
    } catch (error) {
      console.error('Failed to toggle channel:', error);
    }
  };

  const updateChannelSettings = async (channelId: number, updates: Partial<Channel>) => {
    try {
      const response = await apiClient.updateChannel(String(channelId), updates);
      if (response.data) {
        await fetchChannels();
        setEditingChannel(null);
      }
    } catch (error) {
      console.error('Failed to update channel:', error);
    }
  };

  const removeChannel = async (channelId: number) => {
    if (!confirm('Are you sure you want to remove this channel?')) return;

    try {
      await apiClient.deleteChannel(String(channelId));
      await fetchChannels();
    } catch (error) {
      console.error('Failed to remove channel:', error);
    }
  };

  const exportChannelMessages = async (channelId: number, days: number, format: 'json' | 'text') => {
    setExportingChannel(channelId);
    try {
      const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
      const token = localStorage.getItem('auth_token');
      
      if (!token) {
        throw new Error('Not authenticated. Please log in again.');
      }
      
      const url = `${baseUrl}/channels/${channelId}/export?days=${days}&format=${format}`;
      
      const response = await fetch(url, {
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      });

      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || 'Export failed');
      }

      // Get filename from Content-Disposition header
      const contentDisposition = response.headers.get('Content-Disposition');
      const filenameMatch = contentDisposition?.match(/filename="(.+)"/);
      const filename = filenameMatch ? filenameMatch[1] : `channel_export_${days}days.${format === 'json' ? 'json' : 'txt'}`;

      // Download file
      const blob = await response.blob();
      const downloadUrl = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = downloadUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(downloadUrl);
      document.body.removeChild(a);
    } catch (error: any) {
      console.error('Failed to export messages:', error);
      alert(error.message || 'Failed to export messages');
    } finally {
      setExportingChannel(null);
    }
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <h1 className="text-white text-2xl font-bold">Source Channels</h1>
        <div className="flex items-center justify-center py-12">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-cyan-500"></div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-white text-2xl font-bold">Signal Source Channels</h1>
          <p className="text-gray-400 text-sm mt-0.5">
            Monitor Telegram channels for trading signals
          </p>
        </div>
        <div className="flex items-center gap-2 bg-gray-800 border border-gray-700 rounded-xl px-3 py-2">
          <span className="text-gray-400 text-xs">Total Channels:</span>
          <span className="text-white font-bold">{channels.length}</span>
          <span className="mx-1 text-gray-600">|</span>
          <span className="text-green-400 text-xs">●</span>
          <span className="text-gray-400 text-xs">{channels.filter(c => c.is_enabled).length} active</span>
        </div>
      </div>

      {/* Add Channel - Interactive Search */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-6">
        <h2 className="text-white font-semibold text-lg mb-4">Add Signal Channel</h2>
        <ChannelSearchBox onChannelSelected={handleChannelSelected} />
        {saving && (
          <div className="mt-4 bg-blue-500/10 border border-blue-500/30 rounded-xl p-3 flex items-center gap-2">
            <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-400"></div>
            <span className="text-blue-400 text-sm">Adding channel...</span>
          </div>
        )}
      </div>

      {/* Channels List */}
      <div>
        <h2 className="text-white font-semibold text-lg mb-4">Active Channels ({channels.length})</h2>
        <div className="space-y-3">
          {channels.length === 0 && (
            <div className="text-center py-12 border border-dashed border-gray-600 rounded-2xl">
              <div className="text-5xl mb-3">📡</div>
              <p className="text-gray-400 text-lg font-medium mb-2">No channels added yet</p>
              <p className="text-gray-500 text-sm">Search and add your first signal channel above</p>
            </div>
          )}
          {channels.map(ch => (
            <div key={ch.id} className="bg-gray-800 border border-gray-700 rounded-2xl hover:border-cyan-500/50 transition">
              <div className="px-5 py-4 flex flex-col sm:flex-row sm:items-center gap-4">
                <div className="flex items-center gap-3 flex-1 min-w-0">
                  <div className={cn(
                    'w-12 h-12 rounded-xl flex items-center justify-center text-2xl flex-shrink-0 transition-all',
                    ch.is_enabled ? 'bg-cyan-500/15 ring-2 ring-cyan-500/30' : 'bg-gray-700'
                  )}>
                    📡
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="text-white font-semibold text-lg truncate">{ch.name || `Channel ${ch.tg_channel_id}`}</p>
                    <p className="text-gray-400 text-xs font-mono truncate">ID: {ch.tg_channel_id}</p>
                    {ch.last_signal_at && (
                      <p className="text-gray-500 text-xs mt-1">
                        Last signal: {new Date(ch.last_signal_at).toLocaleString()}
                      </p>
                    )}
                  </div>
                </div>
                
                <div className="flex items-center gap-3">
                  {/* Toggle */}
                  <label className="relative inline-flex items-center cursor-pointer">
                    <input 
                      type="checkbox" 
                      checked={ch.is_enabled} 
                      onChange={() => toggleChannel(ch)} 
                      className="sr-only peer" 
                    />
                    <div className="w-11 h-6 bg-gray-600 peer-checked:bg-cyan-500 rounded-full transition-colors peer-focus:outline-none after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:after:translate-x-5 shadow-inner" />
                  </label>
                  <span className={cn(
                    'text-xs font-medium px-2.5 py-1 rounded-full whitespace-nowrap',
                    ch.is_enabled ? 'bg-green-500/15 text-green-400' : 'bg-gray-700 text-gray-500'
                  )}>
                    {ch.is_enabled ? '● Active' : '○ Disabled'}
                  </span>
                  
                  {/* Settings button */}
                  <button
                    onClick={() => setEditingChannel(editingChannel === ch.id ? null : ch.id)}
                    className={cn(
                      'p-2 rounded-lg transition-colors',
                      editingChannel === ch.id 
                        ? 'bg-cyan-500/20 text-cyan-400' 
                        : 'text-gray-400 hover:text-white hover:bg-gray-700'
                    )}
                  >
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                    </svg>
                  </button>
                  
                  {/* Delete button */}
                  <button
                    onClick={() => removeChannel(ch.id)}
                    className="p-2 text-gray-400 hover:text-red-400 hover:bg-red-500/10 rounded-lg transition-colors"
                  >
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                    </svg>
                  </button>
                </div>
              </div>

              {/* Channel Settings Panel */}
              {editingChannel === ch.id && (
                <div className="border-t border-gray-700 p-5 bg-gray-750 animate-fadeIn">
                  <h3 className="text-white font-semibold text-sm mb-4">Channel Settings</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
                    <div>
                      <label className="text-gray-300 text-xs font-medium block mb-2">Lot Multiplier</label>
                      <input
                        type="number"
                        step="0.1"
                        min="0.1"
                        defaultValue={ch.lot_multiplier}
                        onBlur={(e) => updateChannelSettings(ch.id, { lot_multiplier: parseFloat(e.target.value) })}
                        className="w-full bg-gray-700 border border-gray-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-cyan-500"
                      />
                      <p className="text-gray-500 text-xs mt-1">Multiply lot size by this factor</p>
                    </div>
                    <div>
                      <label className="text-gray-300 text-xs font-medium block mb-2">Cooldown (min)</label>
                      <input
                        type="number"
                        min="0"
                        defaultValue={ch.cooldown_min}
                        onBlur={(e) => updateChannelSettings(ch.id, { cooldown_min: parseInt(e.target.value) })}
                        className="w-full bg-gray-700 border border-gray-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-cyan-500"
                      />
                      <p className="text-gray-500 text-xs mt-1">Min time between signals</p>
                    </div>
                    <div>
                      <label className="text-gray-300 text-xs font-medium block mb-2">Symbol Filter</label>
                      <input
                        type="text"
                        defaultValue={ch.symbol_filter}
                        onBlur={(e) => updateChannelSettings(ch.id, { symbol_filter: e.target.value })}
                        placeholder="e.g., EURUSD,GBPUSD"
                        className="w-full bg-gray-700 border border-gray-600 text-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-cyan-500"
                      />
                      <p className="text-gray-500 text-xs mt-1">Comma-separated pairs</p>
                    </div>
                  </div>

                  {/* Export Messages Section */}
                  <div className="border-t border-gray-700 pt-5 mt-5">
                    <h3 className="text-white font-semibold text-sm mb-3">📥 Export Messages</h3>
                    <p className="text-gray-400 text-xs mb-4">Download channel messages for analysis</p>
                    
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {/* 7 days exports */}
                      <button
                        onClick={() => exportChannelMessages(ch.id, 7, 'json')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-cyan-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📊</span>
                        <span>7 Days (JSON)</span>
                      </button>
                      <button
                        onClick={() => exportChannelMessages(ch.id, 7, 'text')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-cyan-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📄</span>
                        <span>7 Days (Text)</span>
                      </button>

                      {/* 30 days exports */}
                      <button
                        onClick={() => exportChannelMessages(ch.id, 30, 'json')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-violet-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📊</span>
                        <span>30 Days (JSON)</span>
                      </button>
                      <button
                        onClick={() => exportChannelMessages(ch.id, 30, 'text')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-violet-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📄</span>
                        <span>30 Days (Text)</span>
                      </button>

                      {/* 90 days exports */}
                      <button
                        onClick={() => exportChannelMessages(ch.id, 90, 'json')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-orange-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📊</span>
                        <span>90 Days (JSON)</span>
                      </button>
                      <button
                        onClick={() => exportChannelMessages(ch.id, 90, 'text')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-orange-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📄</span>
                        <span>90 Days (Text)</span>
                      </button>

                      {/* All time exports */}
                      <button
                        onClick={() => exportChannelMessages(ch.id, 365, 'json')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-green-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📊</span>
                        <span>1 Year (JSON)</span>
                      </button>
                      <button
                        onClick={() => exportChannelMessages(ch.id, 365, 'text')}
                        disabled={exportingChannel === ch.id}
                        className="bg-gray-700 hover:bg-green-600 text-white text-xs font-medium px-3 py-2.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex flex-col items-center gap-1"
                      >
                        <span className="text-base">📄</span>
                        <span>1 Year (Text)</span>
                      </button>
                    </div>

                    {exportingChannel === ch.id && (
                      <div className="mt-3 bg-blue-500/10 border border-blue-500/30 rounded-lg p-3 flex items-center gap-2">
                        <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-400"></div>
                        <span className="text-blue-400 text-sm">Preparing export...</span>
                      </div>
                    )}

                    <div className="mt-3 text-xs text-gray-500">
                      <p>💡 <strong>JSON format:</strong> Raw structured data for programmatic analysis</p>
                      <p>💡 <strong>Text format:</strong> Human-readable formatted messages</p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
