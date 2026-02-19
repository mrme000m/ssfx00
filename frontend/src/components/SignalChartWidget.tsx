/**
 * SignalChartWidget - Compact chart for LiveDashboard
 * 
 * Shows the last signal with a mini chart visualization
 */

import { useEffect, useState } from 'react';
import LiveSignalChart from './LiveSignalChart';
import apiClient from '../services/api';
import { cn } from '../utils/cn';

interface SignalChartWidgetProps {
  className?: string;
}

export default function SignalChartWidget({ className }: SignalChartWidgetProps) {
  const [lastSignal, setLastSignal] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchLastSignal();
  }, []);

  const fetchLastSignal = async () => {
    try {
      setLoading(true);
      const response = await apiClient.getSignals({ limit: 1 });
      
      if (response.data && response.data.length > 0) {
        const signal = response.data[0];
        const parsedData = signal.parsed_json ? 
          (typeof signal.parsed_json === 'string' ? JSON.parse(signal.parsed_json) : signal.parsed_json) 
          : null;
        
        if (parsedData && parsedData.symbol && parsedData.entry_price) {
          setLastSignal({
            ...signal,
            symbol: parsedData.symbol,
            direction: parsedData.direction,
            entry_price: parsedData.entry_price,
            stop_loss: parsedData.stop_loss,
            take_profits: parsedData.take_profits,
          });
        }
      }
    } catch (error) {
      console.error('Failed to fetch last signal:', error);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className={cn('bg-gray-800 rounded-xl border border-gray-700 p-6', className)}>
        <div className="animate-pulse">
          <div className="h-4 bg-gray-700 rounded w-1/3 mb-4"></div>
          <div className="h-64 bg-gray-700 rounded"></div>
        </div>
      </div>
    );
  }

  if (!lastSignal) {
    return (
      <div className={cn('bg-gray-800 rounded-xl border border-gray-700 p-8 text-center', className)}>
        <div className="text-gray-400">
          <div className="text-4xl mb-2">📊</div>
          <p className="text-sm">No signals with chart data yet</p>
        </div>
      </div>
    );
  }

  return (
    <div className={cn('', className)}>
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-white font-semibold">Latest Signal Chart</h3>
        <button
          onClick={fetchLastSignal}
          className="text-gray-400 hover:text-white text-xs transition"
        >
          Refresh
        </button>
      </div>
      <LiveSignalChart signal={lastSignal} />
    </div>
  );
}
