/**
 * API Client for cTrader Async Backend
 * Base URL configured via environment variable
 */

const API_BASE_URL =
  ((import.meta as ImportMeta & { env?: Record<string, string> }).env?.VITE_API_BASE_URL ??
    'http://localhost:8000');

interface ApiResponse<T> {
  success?: boolean;
  status?: number;
  data?: T;
  error?: string;
  message?: string;
}

class ApiClient {
  private baseUrl: string;
  private token: string | null = null;

  private tradeDebugEnabled: boolean =
    ((import.meta as ImportMeta & { env?: Record<string, string> }).env?.VITE_TRADE_DEBUG_LOGS ?? '1') !== '0';

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
    this.token = localStorage.getItem('auth_token');
  }

  private createRequestId(prefix: 'exec' | 'preview' | 'api' = 'api'): string {
    return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  }

  private isTradeExecutionEndpoint(endpoint: string): boolean {
    return /\/signals\/\d+\/(execute|preview)$/.test(endpoint);
  }

  private logTradeDebug(stage: string, payload: Record<string, unknown>) {
    if (!this.tradeDebugEnabled) return;
    console.info(`[TRADE_EXEC_DEBUG] ${stage}`, payload);
  }

  private extractErrorMessage(data: any): string {
    const detail = data?.detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const validationMessages = detail
        .map((item: any) => item?.msg || item?.message)
        .filter((msg: unknown): msg is string => typeof msg === 'string' && msg.trim().length > 0);
      if (validationMessages.length > 0) {
        return validationMessages.join('; ');
      }
    }
    if (typeof data?.message === 'string' && data.message.trim()) {
      return data.message;
    }
    if (typeof data?.error === 'string' && data.error.trim()) {
      return data.error;
    }
    return 'Request failed';
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<ApiResponse<T>> {
    const method = (options.method || 'GET').toUpperCase();
    const isTradeEndpoint = this.isTradeExecutionEndpoint(endpoint);
    const requestId = this.createRequestId(
      endpoint.endsWith('/execute') ? 'exec' : endpoint.endsWith('/preview') ? 'preview' : 'api'
    );

    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...((options.headers as Record<string, string> | undefined) || {}),
    };

    if (this.token) {
      headers['Authorization'] = `Bearer ${this.token}`;
    }

    if (isTradeEndpoint) {
      headers['X-Client-Request-Id'] = requestId;
      this.logTradeDebug('request:start', {
        requestId,
        method,
        endpoint,
        url: `${this.baseUrl}${endpoint}`,
        body: options.body,
      });
    }

    try {
      const response = await fetch(`${this.baseUrl}${endpoint}`, {
        ...options,
        headers,
      });

      // Handle 204 No Content (DELETE responses)
      if (response.status === 204) {
        if (isTradeEndpoint) {
          this.logTradeDebug('request:response', {
            requestId,
            endpoint,
            status: response.status,
            ok: response.ok,
            body: null,
          });
        }
        return { success: true, status: 204, data: {} as T };
      }

      const rawText = await response.text();
      let data: any = {};
      if (rawText) {
        try {
          data = JSON.parse(rawText);
        } catch {
          data = { message: rawText };
        }
      }

      if (isTradeEndpoint) {
        this.logTradeDebug('request:response', {
          requestId,
          endpoint,
          status: response.status,
          ok: response.ok,
          data,
        });
      }

      if (!response.ok) {
        return {
          success: false,
          status: response.status,
          error: this.extractErrorMessage(data),
        };
      }

      return { success: true, status: response.status, data };
    } catch (error) {
      console.error('API request failed:', error);
      if (isTradeEndpoint) {
        this.logTradeDebug('request:error', {
          requestId,
          endpoint,
          method,
          error: error instanceof Error ? error.message : String(error),
        });
      }
      return {
        success: false,
        status: 0,
        error: error instanceof Error ? error.message : 'Network error',
      };
    }
  }

  // Generic HTTP methods
  async get<T>(endpoint: string): Promise<ApiResponse<T>> {
    return this.request<T>(endpoint, { method: 'GET' });
  }

  async post<T>(endpoint: string, data?: any): Promise<ApiResponse<T>> {
    return this.request<T>(endpoint, {
      method: 'POST',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  async put<T>(endpoint: string, data?: any): Promise<ApiResponse<T>> {
    return this.request<T>(endpoint, {
      method: 'PUT',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  async patch<T>(endpoint: string, data?: any): Promise<ApiResponse<T>> {
    return this.request<T>(endpoint, {
      method: 'PATCH',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  async delete<T>(endpoint: string): Promise<ApiResponse<T>> {
    return this.request<T>(endpoint, { method: 'DELETE' });
  }

  // Auth
  async login(username: string, password: string) {
    const response = await this.request<{ access_token: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });

    if (response.data?.access_token) {
      this.token = response.data.access_token;
      localStorage.setItem('auth_token', this.token);
    }

    return response;
  }

  logout() {
    this.token = null;
    localStorage.removeItem('auth_token');
  }

  // Telegram Accounts
  async getAccounts() {
    return this.request<any[]>('/accounts', { method: 'GET' });
  }

  async createAccount(account: any) {
    return this.request<any>('/accounts', {
      method: 'POST',
      body: JSON.stringify(account),
    });
  }

  async deleteAccount(id: string) {
    return this.request(`/accounts/${id}`, { method: 'DELETE' });
  }

  // Telegram Channels
  async getChannels() {
    return this.request<any[]>('/channels', { method: 'GET' });
  }

  async createChannel(channel: any) {
    return this.request<any>('/channels', {
      method: 'POST',
      body: JSON.stringify(channel),
    });
  }

  async updateChannel(id: string, updates: any) {
    return this.request(`/channels/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(updates),
    });
  }

  async deleteChannel(id: string) {
    return this.request(`/channels/${id}`, { method: 'DELETE' });
  }

  // Signals
  async getSignals(filters?: { status?: string; channel?: string; limit?: number }) {
    const params = new URLSearchParams(filters as any);
    return this.request<any[]>(`/signals?${params}`, { method: 'GET' });
  }

  async getActivityLogs(filters?: {
    status?: 'executed' | 'skipped' | 'error' | 'info';
    source?: 'all' | 'signal' | 'trade' | 'account';
    account_id?: number;
    limit?: number;
    offset?: number;
  }) {
    const params = new URLSearchParams();
    if (filters?.status) params.append('status', filters.status);
    if (filters?.source) params.append('source', filters.source);
    if (typeof filters?.account_id === 'number') params.append('account_id', String(filters.account_id));
    if (typeof filters?.limit === 'number') params.append('limit', String(filters.limit));
    if (typeof filters?.offset === 'number') params.append('offset', String(filters.offset));
    return this.request<any[]>(`/activity-logs?${params.toString()}`, { method: 'GET' });
  }

  async executeSignal(
    signalId: string,
    options?: {
      accountId?: number;
      overrides?: {
        symbol?: string;
        direction?: 'BUY' | 'SELL';
        order_type?: 'MARKET' | 'LIMIT' | 'STOP';
        entry?: number | null;
        sl?: number | null;
        tp1?: number | null;
        tp2?: number | null;
        tp3?: number | null;
        volume?: number | null;
      };
    }
  ) {
    this.logTradeDebug('executeSignal:call', {
      signalId,
      accountId: options?.accountId,
      overrides: options?.overrides,
    });
    return this.request(`/signals/${signalId}/execute`, {
      method: 'POST',
      body: JSON.stringify({
        account_id: options?.accountId,
        overrides: options?.overrides,
      }),
    });
  }

  // Trades
  async getTrades(filters?: { account_id?: number; status?: string; limit?: number }) {
    const params = new URLSearchParams();
    if (filters?.account_id) params.append('account_id', String(filters.account_id));
    if (filters?.status) params.append('status', filters.status);
    if (filters?.limit) params.append('limit', String(filters.limit));
    return this.request<any[]>(`/trades?${params.toString()}`, { method: 'GET' });
  }

  async closeTrade(tradeId: string, volume?: number) {
    return this.request(`/trades/${tradeId}/close`, {
      method: 'POST',
      body: JSON.stringify({ volume }),
    });
  }

  // Positions
  async getAccountPositions(accountId: number) {
    return this.request<any>(`/positions/${accountId}`, { method: 'GET' });
  }

  async reconcileAccountPositions(accountId: number) {
    return this.request<any>(`/positions/${accountId}/reconcile`, { method: 'POST' });
  }

  async getAccountInfo(accountId: number) {
    return this.request<any>(`/positions/${accountId}/info`, { method: 'GET' });
  }

  // Price Data
  async getHistoricalPrices(symbol: string, timeframe: string = '5m', count: number = 100, accountId?: number) {
    const params = new URLSearchParams({ timeframe, count: count.toString() });
    if (accountId) params.append('account_id', accountId.toString());
    return this.request<any>(`/prices/${symbol}/historical?${params}`, { method: 'GET' });
  }

  async getCurrentPrice(symbol: string, accountId?: number) {
    const params = new URLSearchParams();
    if (accountId) params.append('account_id', accountId.toString());
    return this.request<any>(`/prices/${symbol}/current?${params}`, { method: 'GET' });
  }

  // Dashboard
  async getDashboardStats(period?: string) {
    const params = period ? `?period=${period}` : '';
    return this.request<any>(`/dashboard/stats${params}`, { method: 'GET' });
  }

  // Routing Rules
  async getRoutingRules() {
    return this.request<any[]>('/routing', { method: 'GET' });
  }

  async createRoutingRule(rule: any) {
    return this.request<any>('/routing', {
      method: 'POST',
      body: JSON.stringify(rule),
    });
  }

  async deleteRoutingRule(id: string) {
    return this.request(`/routing/${id}`, { method: 'DELETE' });
  }

  // Broker Sync API
  async syncBrokerAccount(accountId: number) {
    return this.request(`/broker-sync/accounts/${accountId}/sync`, { method: 'POST' });
  }

  async getBrokerAccountInfo(accountId: number) {
    return this.request(`/broker-sync/accounts/${accountId}/info`);
  }

  async getBrokerSymbols(accountId: number) {
    return this.request(`/broker-sync/accounts/${accountId}/symbols`);
  }

  async getBrokerSymbol(accountId: number, symbol: string) {
    return this.request(`/broker-sync/accounts/${accountId}/symbols/${symbol}`);
  }

  // Telegram Session Management
  async startTelegramSession(phone: string, apiId: string, apiHash: string) {
    return this.request<{ session_id: string }>('/telegram/session/start', {
      method: 'POST',
      body: JSON.stringify({ phone, api_id: apiId, api_hash: apiHash }),
    });
  }

  async verifyTelegramCode(sessionId: string, code: string) {
    return this.request('/telegram/session/verify', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId, code }),
    });
  }

  async getTelegramStatus() {
    return this.request<{ connected: boolean; phone?: string }>('/telegram/status', {
      method: 'GET',
    });
  }

  async submit2FAPassword(password: string) {
    return this.request<{ status: string; message: string; session_string?: string }>('/telegram/session/2fa', {
      method: 'POST',
      body: JSON.stringify({ password }),
    });
  }

  async resolveChannel(identifier: string) {
    return this.request<{ id: number; title: string; username?: string }>('/telegram/resolve-channel', {
      method: 'POST',
      body: JSON.stringify({ identifier }),
    });
  }

  async searchTelegramChannels(query: string, includeGlobal: boolean = false, limit: number = 30) {
    const params = new URLSearchParams();
    params.append('q', query);
    params.append('include_global', String(includeGlobal));
    params.append('limit', String(limit));

    return this.request<{
      query: string;
      include_global: boolean;
      telegram_connected: boolean;
      count: number;
      results: Array<{
        id: number;
        title: string;
        username?: string | null;
        source?: 'subscribed' | 'dialogs' | 'global';
        is_subscribed?: boolean;
        is_enabled?: boolean | null;
        db_channel_id?: number | null;
        tg_channel_id?: string;
      }>;
    }>(`/telegram/channels/search?${params.toString()}`, {
      method: 'GET',
    });
  }

  async getReplayStats(days: number = 30, channelId?: number) {
    const params = new URLSearchParams();
    params.append('days', String(days));
    if (typeof channelId === 'number') {
      params.append('channel_id', String(channelId));
    }
    return this.request<any>(`/signals/replay-stats?${params.toString()}`, {
      method: 'GET',
    });
  }

  async replaySignalsBatch(limit: number = 50, channelId?: number) {
    const params = new URLSearchParams();
    params.append('limit', String(limit));
    if (typeof channelId === 'number') {
      params.append('channel_id', String(channelId));
    }
    return this.request<any>(`/signals/replay-batch?${params.toString()}`, {
      method: 'POST',
    });
  }

  // ────────────────────────────────────────────────────────────────────
  // Execution API (Phase 5+ - Direct Broker Execution)
  // ────────────────────────────────────────────────────────────────────

  async getExecutionPositions(accountId: number) {
    return this.request<any>(`/execution/${accountId}/positions`, { method: 'GET' });
  }

  async getExecutionAccountInfo(accountId: number) {
    return this.request<any>(`/execution/${accountId}/account`, { method: 'GET' });
  }

  async getExecutionPrices(accountId: number) {
    return this.request<any>(`/execution/${accountId}/prices`, { method: 'GET' });
  }

  async getPendingOrders(accountId: number) {
    return this.request<any>(`/execution/${accountId}/orders`, { method: 'GET' });
  }

  async placeOrder(accountId: number, orderData: any) {
    return this.request<any>(`/execution/${accountId}/orders`, {
      method: 'POST',
      body: JSON.stringify(orderData),
    });
  }

  async modifyOrder(accountId: number, orderId: number, modifyData: any) {
    return this.request<any>(`/execution/${accountId}/orders/${orderId}`, {
      method: 'PATCH',
      body: JSON.stringify(modifyData),
    });
  }

  async cancelOrder(accountId: number, orderId: number) {
    return this.request<any>(`/execution/${accountId}/orders/${orderId}`, { method: 'DELETE' });
  }

  async closePositionDirect(accountId: number, positionId: number, volume?: number) {
    return this.request<any>(`/execution/${accountId}/positions/${positionId}/close`, {
      method: 'POST',
      body: JSON.stringify({ volume }),
    });
  }

  // ────────────────────────────────────────────────────────────────────
  // Brokers API (Phase 5+ - Broker Configuration)
  // ────────────────────────────────────────────────────────────────────

  async getBrokerConfigStatus() {
    return this.request<any>('/brokers/config-status', { method: 'GET' });
  }

  async autoConfigureBrokers() {
    return this.request<any>('/brokers/auto-configure', { method: 'POST' });
  }

  // ────────────────────────────────────────────────────────────────────
  // Settings API (Phase 6+ - System Settings & Notifications)
  // ────────────────────────────────────────────────────────────────────

  async getSettings() {
    return this.request<any>('/settings', { method: 'GET' });
  }

  async updateSettings(settings: {
    general?: {
      auto_parse_signals?: boolean;
      auto_execute_signals?: boolean;
      enable_sound_notifications?: boolean;
      dashboard_refresh_rate?: number;
      timezone?: string;
    };
    risk?: {
      max_risk_percent?: number;
      max_daily_drawdown_percent?: number;
      max_concurrent_trades?: number;
      default_lot_multiplier?: number;
    };
    notifications?: {
      notify_signal_received?: boolean;
      notify_signal_parsed?: boolean;
      notify_trade_opened?: boolean;
      notify_trade_closed?: boolean;
      notify_trade_modified?: boolean;
      notify_execution_error?: boolean;
      notify_system_alert?: boolean;
      notify_daily_summary?: boolean;
    };
  }) {
    return this.request<any>('/settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    });
  }

  async getSystemStatus() {
    return this.request<any>('/settings/status', { method: 'GET' });
  }

  async sendTestNotification(channel: 'telegram' | 'discord' | 'all' = 'telegram') {
    return this.request<any>('/settings/test-notification', {
      method: 'POST',
      body: JSON.stringify({ channel }),
    });
  }

  async getNotificationStatus() {
    return this.request<any>('/settings/notification-status', { method: 'GET' });
  }

  async updateNotificationPreferences(preferences: {
    notify_signal_received?: boolean;
    notify_signal_parsed?: boolean;
    notify_trade_opened?: boolean;
    notify_trade_closed?: boolean;
    notify_trade_modified?: boolean;
    notify_execution_error?: boolean;
    notify_system_alert?: boolean;
    notify_daily_summary?: boolean;
  }) {
    return this.request<any>('/settings/notification-preferences', {
      method: 'POST',
      body: JSON.stringify(preferences),
    });
  }
}

export const apiClient = new ApiClient();
export default apiClient;
