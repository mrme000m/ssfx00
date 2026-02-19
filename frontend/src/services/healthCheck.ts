/**
 * Backend Health Check Service
 * Monitors backend connectivity and provides status to the UI
 */

export type BackendStatus = 'online' | 'offline' | 'checking';

export interface DatabaseInfo {
  type: string;
  status: string;
  info?: {
    version: string;
    database: string;
  };
}

export interface ExternalAPI {
  connected?: boolean;
  configured?: boolean;
  status: string;
  required: boolean;
  accounts?: number;
}

export interface HealthCheckResult {
  status: BackendStatus;
  timestamp: number;
  latency?: number;
  version?: string;
  error?: string;
  database?: DatabaseInfo;
  external_apis?: {
    telegram: ExternalAPI;
    ctrader: ExternalAPI;
    metaapi: ExternalAPI;
    gemini: ExternalAPI;
  };
  ws_clients?: number;
}

class HealthCheckService {
  private status: BackendStatus = 'checking';
  private listeners: Set<(result: HealthCheckResult) => void> = new Set();
  private checkInterval: NodeJS.Timeout | null = null;
  private baseUrl: string;

  constructor() {
    this.baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
  }

  /**
   * Start periodic health checks
   */
  start(intervalMs: number = 10000): void {
    // Do initial check immediately
    this.check();

    // Then check periodically
    if (this.checkInterval) {
      clearInterval(this.checkInterval);
    }
    this.checkInterval = setInterval(() => this.check(), intervalMs);
  }

  /**
   * Stop health checks
   */
  stop(): void {
    if (this.checkInterval) {
      clearInterval(this.checkInterval);
      this.checkInterval = null;
    }
  }

  /**
   * Perform a health check
   */
  async check(): Promise<HealthCheckResult> {
    const startTime = Date.now();
    
    try {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 5000); // 5 second timeout

      const response = await fetch(`${this.baseUrl}/health`, {
        signal: controller.signal,
        headers: {
          'Accept': 'application/json',
        },
      });

      clearTimeout(timeoutId);

      const latency = Date.now() - startTime;

      if (response.ok) {
        const data = await response.json();
        const result: HealthCheckResult = {
          status: 'online',
          timestamp: Date.now(),
          latency,
          version: data.version,
          database: data.database,
          external_apis: data.external_apis,
          ws_clients: data.ws_clients,
        };
        
        this.updateStatus(result);
        return result;
      } else {
        throw new Error(`Health check failed: ${response.status}`);
      }
    } catch (error) {
      const result: HealthCheckResult = {
        status: 'offline',
        timestamp: Date.now(),
        error: error instanceof Error ? error.message : 'Unknown error',
      };
      
      this.updateStatus(result);
      return result;
    }
  }

  /**
   * Subscribe to health check updates
   */
  subscribe(listener: (result: HealthCheckResult) => void): () => void {
    this.listeners.add(listener);
    
    // Return unsubscribe function
    return () => {
      this.listeners.delete(listener);
    };
  }

  /**
   * Get current status
   */
  getStatus(): BackendStatus {
    return this.status;
  }

  /**
   * Update status and notify listeners
   */
  private updateStatus(result: HealthCheckResult): void {
    this.status = result.status;
    this.listeners.forEach(listener => listener(result));
  }
}

// Export singleton instance
export const healthCheckService = new HealthCheckService();
export default healthCheckService;
