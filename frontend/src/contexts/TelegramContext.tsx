/**
 * Telegram Context - Manages Telegram Session State
 * Provides session management and status across the app
 */

import React, { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import apiClient from '../services/api';

interface TelegramSession {
  connected: boolean;
  phone?: string;
  sessionId?: string;
}

interface TelegramContextValue {
  session: TelegramSession;
  loading: boolean;
  startSession: (phone: string, apiId: string, apiHash: string) => Promise<string | null>;
  verifyCode: (sessionId: string, code: string) => Promise<boolean>;
  refreshStatus: () => Promise<void>;
}

const TelegramContext = createContext<TelegramContextValue | undefined>(undefined);

export function TelegramProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<TelegramSession>({ connected: false });
  const [loading, setLoading] = useState(true);

  const refreshStatus = async () => {
    setLoading(true);
    try {
      const response = await apiClient.getTelegramStatus();
      if (response.data) {
        setSession({
          connected: response.data.connected,
          phone: response.data.phone,
        });
      }
    } catch (error) {
      console.error('Failed to fetch Telegram status:', error);
    } finally {
      setLoading(false);
    }
  };

  const startSession = async (phone: string, apiId: string, apiHash: string): Promise<string | null> => {
    try {
      const response = await apiClient.startTelegramSession(phone, apiId, apiHash);
      if (response.data?.session_id) {
        setSession((prev) => ({ ...prev, sessionId: response.data!.session_id, phone }));
        return response.data.session_id;
      }
      return null;
    } catch (error) {
      console.error('Failed to start Telegram session:', error);
      return null;
    }
  };

  const verifyCode = async (sessionId: string, code: string): Promise<boolean> => {
    try {
      const response = await apiClient.verifyTelegramCode(sessionId, code);
      if (response.data) {
        await refreshStatus();
        return true;
      }
      return false;
    } catch (error) {
      console.error('Failed to verify code:', error);
      return false;
    }
  };

  useEffect(() => {
    refreshStatus();
  }, []);

  return (
    <TelegramContext.Provider
      value={{
        session,
        loading,
        startSession,
        verifyCode,
        refreshStatus,
      }}
    >
      {children}
    </TelegramContext.Provider>
  );
}

export function useTelegram() {
  const context = useContext(TelegramContext);
  if (!context) {
    throw new Error('useTelegram must be used within TelegramProvider');
  }
  return context;
}

export default TelegramContext;
