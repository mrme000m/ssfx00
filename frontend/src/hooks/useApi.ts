/**
 * React Hook for API Calls
 * Provides loading states and error handling for API requests
 */

import { useState, useCallback } from 'react';

interface UseApiState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

export function useApi<T = any>() {
  const [state, setState] = useState<UseApiState<T>>({
    data: null,
    loading: false,
    error: null,
  });

  const execute = useCallback(
    async (apiCall: () => Promise<{ data?: T; error?: string }>) => {
      setState({ data: null, loading: true, error: null });

      try {
        const response = await apiCall();

        if (response.error) {
          setState({ data: null, loading: false, error: response.error });
          return { success: false, error: response.error };
        }

        setState({ data: response.data || null, loading: false, error: null });
        return { success: true, data: response.data };
      } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        setState({ data: null, loading: false, error: errorMessage });
        return { success: false, error: errorMessage };
      }
    },
    []
  );

  const reset = useCallback(() => {
    setState({ data: null, loading: false, error: null });
  }, []);

  return {
    ...state,
    execute,
    reset,
  };
}

export default useApi;
