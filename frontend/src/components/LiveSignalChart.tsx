/**
 * LiveSignalChart Component
 * 
 * Wrapper around SignalChart with live price updates via WebSocket
 * Automatically fetches historical data and subscribes to real-time price feeds
 */

import { useEffect, useState } from 'react';
import SignalChart from './SignalChart';
import useWebSocket from '../hooks/useWebSocket';
import { WebSocketEventType } from '../services/websocket';
import apiClient from '../services/api';

interface Signal {
  id: number;
  symbol: string;
  direction: 'BUY' | 'SELL';
  entry_price?: number;
  stop_loss?: number;
  take_profits?: number[];
  received_at: string;
  status: string;
  parsed_json?: any;
}

interface LiveSignalChartProps {
  signal: Signal;
  className?: string;
  autoFetch?: boolean;
  defaultTimeframe?: string;
}

interface PriceData {
  time: number;
  value: number;
}

export default function LiveSignalChart({ 
  signal, 
  className,
  autoFetch = true,
  defaultTimeframe = '5m',
}: LiveSignalChartProps) {
  const [livePrice, setLivePrice] = useState<number | undefined>();
  const [historicalData, setHistoricalData] = useState<PriceData[]>([]);
  const [loading, setLoading] = useState(true);
  const [timeframe, setTimeframe] = useState(defaultTimeframe);
  const { subscribe } = useWebSocket();

  // Extract signal data
  const signalData = {
    id: signal.id,
    symbol: signal.symbol || signal.parsed_json?.symbol || 'UNKNOWN',
    direction: (signal.direction || signal.parsed_json?.direction || 'BUY') as 'BUY' | 'SELL',
    entry_price: signal.entry_price || signal.parsed_json?.entry_price,
    stop_loss: signal.stop_loss || signal.parsed_json?.stop_loss,
    take_profits: signal.take_profits || signal.parsed_json?.take_profits || [],
    received_at: signal.received_at,
    status: signal.status,
  };

  // Fetch historical price data when timeframe changes
  useEffect(() => {
    if (!autoFetch || !signalData.symbol) return;

    const fetchHistoricalData = async () => {
      try {
        setLoading(true);
        
        // Fetch last 100 candles with selected timeframe
        const response = await apiClient.getHistoricalPrices(
          signalData.symbol,
          timeframe,
          100
        );

        if (response.data && Array.isArray(response.data)) {
          const formattedData: PriceData[] = response.data.map((candle: any) => ({
            time: new Date(candle.time).getTime(),
            value: candle.close,
          }));
          
          setHistoricalData(formattedData);
          
          // Set initial live price to latest candle
          if (formattedData.length > 0) {
            setLivePrice(formattedData[formattedData.length - 1].value);
          }
        }
      } catch (error) {
        console.error('Failed to fetch historical price data:', error);
        
        // Fallback: Generate synthetic data around entry price
        if (signalData.entry_price) {
          setHistoricalData(generateSyntheticData(signalData.entry_price));
          setLivePrice(signalData.entry_price);
        }
      } finally {
        setLoading(false);
      }
    };

    fetchHistoricalData();
  }, [signalData.symbol, autoFetch, signalData.entry_price, timeframe]);

  // Save timeframe preference to localStorage
  const handleTimeframeChange = (newTimeframe: string) => {
    setTimeframe(newTimeframe);
    localStorage.setItem('chart_timeframe_preference', newTimeframe);
  };

  // Load timeframe preference on mount
  useEffect(() => {
    const saved = localStorage.getItem('chart_timeframe_preference');
    if (saved) {
      setTimeframe(saved);
    }
  }, []);

  // Subscribe to live price updates
  useEffect(() => {
    const unsubscribe = subscribe(WebSocketEventType.ACCOUNT_UPDATE, (message) => {
      const { data } = message;
      
      // Check if this is a price update for our symbol
      if (data.symbol === signalData.symbol && data.current_price) {
        setLivePrice(data.current_price);
      }
    });

    // Also subscribe to trade updates which may contain price info
    const unsubscribeTrade = subscribe(WebSocketEventType.TRADE_MODIFIED, (message) => {
      const { data } = message;
      
      if (data.symbol === signalData.symbol && data.current_price) {
        setLivePrice(data.current_price);
      }
    });

    return () => {
      unsubscribe();
      unsubscribeTrade();
    };
  }, [subscribe, signalData.symbol]);

  if (loading) {
    return (
      <div className="bg-gray-800 rounded-xl border border-gray-700 p-8 flex items-center justify-center">
        <div className="text-gray-400 flex items-center gap-2">
          <svg className="animate-spin h-5 w-5" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
          </svg>
          <span>Loading chart data...</span>
        </div>
      </div>
    );
  }

  return (
    <SignalChart
      signal={signalData}
      livePrice={livePrice}
      historicalData={historicalData}
      timeframe={timeframe}
      onTimeframeChange={handleTimeframeChange}
      className={className}
    />
  );
}

// Helper function to generate synthetic price data
function generateSyntheticData(entryPrice: number, count: number = 100): PriceData[] {
  const data: PriceData[] = [];
  const now = Date.now();
  const interval = 5 * 60 * 1000; // 5 minutes
  
  let price = entryPrice * 0.998; // Start slightly below entry
  
  for (let i = count; i >= 0; i--) {
    const time = now - (i * interval);
    
    // Random walk with slight upward bias toward entry price
    const change = (Math.random() - 0.48) * (entryPrice * 0.0005);
    price += change;
    
    // Keep price within reasonable range
    price = Math.max(entryPrice * 0.995, Math.min(entryPrice * 1.005, price));
    
    data.push({
      time,
      value: price,
    });
  }
  
  return data;
}
