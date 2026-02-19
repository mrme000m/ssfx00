import { useState } from 'react';
import { cn } from '../utils/cn';
import apiClient from '../services/api';
import { useBackendStatus } from '../hooks/useBackendStatus';

interface AddAccountWizardProps {
  onSuccess: () => void;
  onCancel: () => void;
}

type WizardStep = 'telegram-auth' | 'channels' | 'broker' | 'review';
type TelegramAuthStep = 'credentials' | 'phone-code' | '2fa-password' | 'connected';

export default function AddAccountWizard({ onSuccess, onCancel }: AddAccountWizardProps) {
  const [currentStep, setCurrentStep] = useState<WizardStep>('telegram-auth');
  const [telegramAuthStep, setTelegramAuthStep] = useState<TelegramAuthStep>('credentials');
  const { status: backendStatus } = useBackendStatus();

  // Telegram Auth State
  const [phone, setPhone] = useState('');
  const [apiId, setApiId] = useState('');
  const [apiHash, setApiHash] = useState('');
  const [sessionId, setSessionId] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');

  // Channels State
  const [channels, setChannels] = useState<Array<{ tg_channel_id: string; name: string }>>([]);
  const [channelInput, setChannelInput] = useState('');
  const [channelName, setChannelName] = useState('');

  // Broker/Account State
  const [accountType, setAccountType] = useState<'ctrader'>('ctrader');
  const [accountLabel, setAccountLabel] = useState('');
  const [accountCredentials, setAccountCredentials] = useState<Record<string, any>>({});

  // Handle Telegram Session Start
  const handleStartSession = async () => {
    if (!phone || !apiId || !apiHash) {
      setError('Please fill in all fields');
      return;
    }

    setIsLoading(true);
    setError('');

    try {
      const response = await apiClient.startTelegramSession(phone, apiId, apiHash);
      
      if (response.error) {
        setError(response.error);
      } else if (response.data?.session_id) {
        setSessionId(response.data.session_id);
        setTelegramAuthStep('phone-code');
      }
    } catch (err) {
      setError('Failed to start Telegram session');
    } finally {
      setIsLoading(false);
    }
  };

  // Handle Code Verification
  const handleVerifyCode = async () => {
    if (!code) {
      setError('Please enter the verification code');
      return;
    }

    setIsLoading(true);
    setError('');

    try {
      const response = await apiClient.verifyTelegramCode(sessionId, code);
      
      if (response.error) {
        setError(response.error);
      } else if (response.data?.status === '2fa_required') {
        // 2FA is enabled, need password
        setTelegramAuthStep('2fa-password');
      } else {
        setTelegramAuthStep('connected');
        // Auto-advance to next step after 1.5 seconds
        setTimeout(() => setCurrentStep('channels'), 1500);
      }
    } catch (err) {
      setError('Failed to verify code');
    } finally {
      setIsLoading(false);
    }
  };

  // Handle 2FA Password
  const handleSubmit2FA = async () => {
    if (!password) {
      setError('Please enter your 2FA password');
      return;
    }

    setIsLoading(true);
    setError('');

    try {
      const response = await apiClient.submit2FAPassword(password);
      
      if (response.error) {
        setError(response.error);
      } else {
        setTelegramAuthStep('connected');
        // Auto-advance to next step after 1.5 seconds
        setTimeout(() => setCurrentStep('channels'), 1500);
      }
    } catch (err) {
      setError('Failed to verify 2FA password');
    } finally {
      setIsLoading(false);
    }
  };

  // Add Channel
  const handleAddChannel = () => {
    if (!channelInput.trim()) return;

    setChannels([...channels, {
      tg_channel_id: channelInput.trim(),
      name: channelName.trim() || channelInput.trim(),
    }]);
    setChannelInput('');
    setChannelName('');
  };

  // Remove Channel
  const handleRemoveChannel = (index: number) => {
    setChannels(channels.filter((_, i) => i !== index));
  };

  // Final Submit
  const handleSubmit = async () => {
    setIsLoading(true);
    setError('');

    try {
      // 1. Create the trading account
      const accountResponse = await apiClient.createAccount({
        type: accountType,
        label: accountLabel || `${accountType.toUpperCase()} Account`,
        credentials: accountCredentials,
        is_active: true,
      });

      if (accountResponse.error) {
        setError(accountResponse.error);
        setIsLoading(false);
        return;
      }

      // 2. Create channels
      for (const channel of channels) {
        await apiClient.createChannel({
          ...channel,
          is_enabled: true,
          lot_multiplier: 1.0,
          symbol_filter: '',
          cooldown_min: 0,
        });
      }

      // Success!
      onSuccess();
    } catch (err) {
      setError('Failed to complete setup');
    } finally {
      setIsLoading(false);
    }
  };

  const steps = [
    { id: 'telegram-auth', label: 'Telegram', icon: '📱' },
    { id: 'channels', label: 'Channels', icon: '📡' },
    { id: 'broker', label: 'Broker', icon: '🔗' },
    { id: 'review', label: 'Review', icon: '✓' },
  ];

  const stepIndex = steps.findIndex(s => s.id === currentStep);

  if (backendStatus !== 'online') {
    return (
      <div className="space-y-6 max-w-2xl">
        <h1 className="text-white text-2xl font-bold">Add Account</h1>
        <div className="bg-gray-800 border border-gray-700 rounded-2xl p-12 text-center">
          <div className="w-16 h-16 mx-auto mb-4 bg-red-500/10 rounded-full flex items-center justify-center">
            <svg className="w-8 h-8 text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
          </div>
          <h2 className="text-white text-xl font-semibold mb-2">Backend Offline</h2>
          <p className="text-gray-400 text-sm">
            Please start the backend server to add accounts.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-white text-2xl font-bold">Add New Account</h1>
        <p className="text-gray-400 text-sm mt-0.5">Set up Telegram monitoring and broker connection</p>
      </div>

      {/* Progress Steps */}
      <div className="flex items-center gap-2">
        {steps.map((s, idx) => (
          <div key={s.id} className="flex items-center flex-1">
            <div className={cn(
              'flex items-center gap-2 flex-1 px-3 py-2 rounded-lg transition-all',
              idx === stepIndex ? 'bg-blue-500/10 border border-blue-500/30' : 
              idx < stepIndex ? 'bg-green-500/10 border border-green-500/30' :
              'bg-gray-800 border border-gray-700'
            )}>
              <span className="text-lg">{s.icon}</span>
              <span className={cn(
                'text-sm font-medium',
                idx === stepIndex ? 'text-blue-400' :
                idx < stepIndex ? 'text-green-400' :
                'text-gray-400'
              )}>
                {s.label}
              </span>
            </div>
            {idx < steps.length - 1 && (
              <div className={cn(
                'h-0.5 w-4 mx-1',
                idx < stepIndex ? 'bg-green-500' : 'bg-gray-700'
              )} />
            )}
          </div>
        ))}
      </div>

      {/* Error Display */}
      {error && (
        <div className="bg-red-500/10 border border-red-500/30 rounded-xl p-4 flex items-start gap-3">
          <svg className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          <div>
            <p className="text-red-400 font-medium text-sm">Error</p>
            <p className="text-red-300 text-sm">{error}</p>
          </div>
        </div>
      )}

      {/* Step Content */}
      <div className="bg-gray-800 border border-gray-700 rounded-2xl p-6">
        {currentStep === 'telegram-auth' && (
          <div className="space-y-6">
            {telegramAuthStep === 'credentials' && (
              <>
                <div>
                  <h2 className="text-white font-semibold text-lg mb-2">Telegram Authentication</h2>
                  <p className="text-gray-400 text-sm">
                    Get your API credentials from <a href="https://my.telegram.org/apps" target="_blank" rel="noopener noreferrer" className="text-cyan-400 hover:underline">my.telegram.org/apps</a>
                  </p>
                </div>

                <div className="space-y-4">
                  <div>
                    <label className="text-gray-300 text-sm font-medium block mb-2">Phone Number</label>
                    <input
                      type="tel"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      placeholder="+1234567890"
                      className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="text-gray-300 text-sm font-medium block mb-2">API ID</label>
                      <input
                        type="text"
                        value={apiId}
                        onChange={(e) => setApiId(e.target.value)}
                        placeholder="12345678"
                        className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                      />
                    </div>
                    <div>
                      <label className="text-gray-300 text-sm font-medium block mb-2">API Hash</label>
                      <input
                        type="text"
                        value={apiHash}
                        onChange={(e) => setApiHash(e.target.value)}
                        placeholder="abcdef1234567890"
                        className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                      />
                    </div>
                  </div>

                  <button
                    onClick={handleStartSession}
                    disabled={isLoading || !phone || !apiId || !apiHash}
                    className={cn(
                      'w-full py-3 rounded-xl font-semibold transition-all',
                      isLoading || !phone || !apiId || !apiHash
                        ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                        : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white hover:opacity-90 shadow-lg shadow-blue-500/25'
                    )}
                  >
                    {isLoading ? 'Sending...' : 'Send Verification Code'}
                  </button>
                </div>
              </>
            )}

            {telegramAuthStep === 'phone-code' && (
              <>
                <div>
                  <h2 className="text-white font-semibold text-lg mb-2">Enter Verification Code</h2>
                  <p className="text-gray-400 text-sm">
                    Check your Telegram app for the verification code sent to <span className="text-cyan-400">{phone}</span>
                  </p>
                </div>

                <div className="space-y-4">
                  <div>
                    <label className="text-gray-300 text-sm font-medium block mb-2">Verification Code</label>
                    <input
                      type="text"
                      value={code}
                      onChange={(e) => setCode(e.target.value)}
                      placeholder="12345"
                      maxLength={5}
                      className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 text-center text-2xl tracking-widest focus:outline-none focus:border-cyan-500"
                      autoFocus
                    />
                  </div>

                  <button
                    onClick={handleVerifyCode}
                    disabled={isLoading || code.length < 5}
                    className={cn(
                      'w-full py-3 rounded-xl font-semibold transition-all',
                      isLoading || code.length < 5
                        ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                        : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white hover:opacity-90 shadow-lg shadow-blue-500/25'
                    )}
                  >
                    {isLoading ? 'Verifying...' : 'Verify Code'}
                  </button>
                </div>
              </>
            )}

            {telegramAuthStep === '2fa-password' && (
              <>
                <div>
                  <h2 className="text-white font-semibold text-lg mb-2">Two-Factor Authentication</h2>
                  <p className="text-gray-400 text-sm">
                    Your account has 2FA enabled. Please enter your cloud password.
                  </p>
                </div>

                <div className="space-y-4">
                  <div>
                    <label className="text-gray-300 text-sm font-medium block mb-2">2FA Password</label>
                    <input
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter your cloud password"
                      className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                      autoFocus
                    />
                  </div>

                  <button
                    onClick={handleSubmit2FA}
                    disabled={isLoading || !password}
                    className={cn(
                      'w-full py-3 rounded-xl font-semibold transition-all',
                      isLoading || !password
                        ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                        : 'bg-gradient-to-r from-blue-600 to-cyan-500 text-white hover:opacity-90 shadow-lg shadow-blue-500/25'
                    )}
                  >
                    {isLoading ? 'Verifying...' : 'Verify Password'}
                  </button>
                </div>
              </>
            )}

            {telegramAuthStep === 'connected' && (
              <div className="text-center py-8">
                <div className="w-20 h-20 mx-auto mb-4 bg-green-500/10 rounded-full flex items-center justify-center">
                  <svg className="w-10 h-10 text-green-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                  </svg>
                </div>
                <h2 className="text-white text-xl font-semibold mb-2">Telegram Connected!</h2>
                <p className="text-gray-400 text-sm">Proceeding to channel setup...</p>
              </div>
            )}
          </div>
        )}

        {currentStep === 'channels' && (
          <div className="space-y-6">
            <div>
              <h2 className="text-white font-semibold text-lg mb-2">Add Signal Channels</h2>
              <p className="text-gray-400 text-sm">Add Telegram channels or groups to monitor for trading signals</p>
            </div>

            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-gray-300 text-xs font-medium block mb-1.5">Channel ID or @username</label>
                  <input
                    type="text"
                    value={channelInput}
                    onChange={(e) => setChannelInput(e.target.value)}
                    placeholder="@signalchannel or -1001234567890"
                    className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
                    onKeyDown={(e) => e.key === 'Enter' && handleAddChannel()}
                  />
                </div>
                <div>
                  <label className="text-gray-300 text-xs font-medium block mb-1.5">Channel Name (optional)</label>
                  <input
                    type="text"
                    value={channelName}
                    onChange={(e) => setChannelName(e.target.value)}
                    placeholder="Premium Signals"
                    className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-cyan-500"
                    onKeyDown={(e) => e.key === 'Enter' && handleAddChannel()}
                  />
                </div>
              </div>

              <button
                onClick={handleAddChannel}
                disabled={!channelInput.trim()}
                className={cn(
                  'px-5 py-2.5 rounded-xl text-sm font-semibold transition-all',
                  !channelInput.trim()
                    ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                    : 'bg-cyan-600 text-white hover:bg-cyan-500'
                )}
              >
                ＋ Add Channel
              </button>

              {/* Channel List */}
              {channels.length > 0 && (
                <div className="space-y-2 mt-4">
                  <p className="text-gray-400 text-xs font-medium">Added Channels ({channels.length})</p>
                  {channels.map((ch, idx) => (
                    <div key={idx} className="flex items-center gap-3 bg-gray-700 rounded-lg px-4 py-3">
                      <span className="text-xl">📡</span>
                      <div className="flex-1 min-w-0">
                        <p className="text-white text-sm font-medium truncate">{ch.name}</p>
                        <p className="text-gray-400 text-xs truncate">{ch.tg_channel_id}</p>
                      </div>
                      <button
                        onClick={() => handleRemoveChannel(idx)}
                        className="text-gray-400 hover:text-red-400 transition"
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {currentStep === 'broker' && (
          <div className="space-y-6">
            <div>
              <h2 className="text-white font-semibold text-lg mb-2">Broker Account Setup</h2>
              <p className="text-gray-400 text-sm">Connect your trading account to execute signals</p>
            </div>

            <div className="space-y-4">
              <div>
                <label className="text-gray-300 text-sm font-medium block mb-2">Account Label</label>
                <input
                  type="text"
                  value={accountLabel}
                  onChange={(e) => setAccountLabel(e.target.value)}
                  placeholder="My Trading Account"
                  className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                />
              </div>

              <div>
                <label className="text-gray-300 text-sm font-medium block mb-2">Platform Type</label>
                <select
                  value={accountType}
                  onChange={(e) => setAccountType(e.target.value as any)}
                  className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                >
                  <option value="ctrader">cTrader</option>
                  <option value="mt4" disabled>MetaTrader 4 (Coming Soon)</option>
                  <option value="mt5" disabled>MetaTrader 5 (Coming Soon)</option>
                </select>
              </div>

              {accountType === 'ctrader' && (
                <>
                  <div>
                    <label className="text-gray-300 text-sm font-medium block mb-2">Client ID</label>
                    <input
                      type="text"
                      value={accountCredentials.client_id || ''}
                      onChange={(e) => setAccountCredentials({ ...accountCredentials, client_id: e.target.value })}
                      placeholder="Your cTrader Client ID"
                      className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                    />
                  </div>
                  <div>
                    <label className="text-gray-300 text-sm font-medium block mb-2">Client Secret</label>
                    <input
                      type="password"
                      value={accountCredentials.client_secret || ''}
                      onChange={(e) => setAccountCredentials({ ...accountCredentials, client_secret: e.target.value })}
                      placeholder="Your cTrader Client Secret"
                      className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                    />
                  </div>
                  <div>
                    <label className="text-gray-300 text-sm font-medium block mb-2">Account ID</label>
                    <input
                      type="text"
                      value={accountCredentials.account_id || ''}
                      onChange={(e) => setAccountCredentials({ ...accountCredentials, account_id: e.target.value })}
                      placeholder="Your cTrader Account ID"
                      className="w-full bg-gray-700 border border-gray-600 text-white rounded-xl px-4 py-3 focus:outline-none focus:border-cyan-500"
                    />
                  </div>
                </>
              )}
            </div>
          </div>
        )}

        {currentStep === 'review' && (
          <div className="space-y-6">
            <div>
              <h2 className="text-white font-semibold text-lg mb-2">Review & Confirm</h2>
              <p className="text-gray-400 text-sm">Review your setup before finalizing</p>
            </div>

            <div className="space-y-4">
              <div className="bg-gray-700 rounded-xl p-4">
                <p className="text-gray-400 text-xs mb-2">Telegram</p>
                <p className="text-white font-medium">{phone}</p>
              </div>

              <div className="bg-gray-700 rounded-xl p-4">
                <p className="text-gray-400 text-xs mb-2">Channels</p>
                <p className="text-white font-medium">{channels.length} channel(s) configured</p>
              </div>

              <div className="bg-gray-700 rounded-xl p-4">
                <p className="text-gray-400 text-xs mb-2">Trading Account</p>
                <p className="text-white font-medium">{accountLabel || `${accountType.toUpperCase()} Account`}</p>
                <p className="text-gray-400 text-sm">{accountType.toUpperCase()}</p>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Navigation Buttons */}
      <div className="flex items-center justify-between gap-4">
        <button
          onClick={onCancel}
          className="px-6 py-2.5 rounded-xl text-gray-300 hover:text-white transition font-medium"
        >
          Cancel
        </button>

        <div className="flex items-center gap-3">
          {stepIndex > 0 && currentStep !== 'telegram-auth' && (
            <button
              onClick={() => setCurrentStep(steps[stepIndex - 1].id as WizardStep)}
              className="px-6 py-2.5 rounded-xl bg-gray-700 text-white hover:bg-gray-600 transition font-medium"
            >
              Back
            </button>
          )}

          {currentStep !== 'review' && telegramAuthStep === 'connected' && (
            <button
              onClick={() => setCurrentStep(steps[stepIndex + 1].id as WizardStep)}
              className="px-6 py-2.5 rounded-xl bg-gradient-to-r from-blue-600 to-cyan-500 text-white hover:opacity-90 transition font-semibold shadow-lg shadow-blue-500/25"
            >
              Continue
            </button>
          )}

          {currentStep === 'review' && (
            <button
              onClick={handleSubmit}
              disabled={isLoading}
              className={cn(
                'px-6 py-2.5 rounded-xl font-semibold transition shadow-lg',
                isLoading
                  ? 'bg-gray-700 text-gray-500 cursor-not-allowed'
                  : 'bg-gradient-to-r from-green-600 to-emerald-500 text-white hover:opacity-90 shadow-green-500/25'
              )}
            >
              {isLoading ? 'Creating...' : 'Complete Setup'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
