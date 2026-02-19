import { useState, useEffect } from 'react';
import healthCheckService, { BackendStatus, HealthCheckResult } from '../services/healthCheck';

/**
 * Hook to monitor backend connection status
 */
export function useBackendStatus() {
  const [status, setStatus] = useState<BackendStatus>('checking');
  const [lastCheck, setLastCheck] = useState<HealthCheckResult | null>(null);

  useEffect(() => {
    // Start health checks
    healthCheckService.start(10000); // Check every 10 seconds

    // Subscribe to updates
    const unsubscribe = healthCheckService.subscribe((result) => {
      setStatus(result.status);
      setLastCheck(result);
    });

    // Initial check
    healthCheckService.check().then((result) => {
      setStatus(result.status);
      setLastCheck(result);
    });

    return () => {
      unsubscribe();
      healthCheckService.stop();
    };
  }, []);

  return { status, lastCheck };
}
