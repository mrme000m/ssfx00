/**
 * SignalChart Component
 * 
 * Visualizes trading signals using TradingView Lightweight Charts
 * Shows entry price, stop loss, take profit levels against live price action
 */

import { useEffect, useRef, useState } from 'react';
import { createChart, IChartApi, ISeriesApi, LineStyle, Time } from 'lightweight-charts';
import { cn } from '../utils/cn';

interface Signal {
  id: number;
  symbol: string;
  direction: 'BUY' | 'SELL';
  entry_price?: number;
  stop_loss?: number;
  take_profits?: number[];
  received_at: string;
  status: string;
}

interface PriceData {
  time: number;
  value: number;
}

interface SignalChartProps {
  signal: Signal;
  livePrice?: number;
  historicalData?: PriceData[];
  timeframe?: string;
  onTimeframeChange?: (timeframe: string) => void;
  className?: string;
}

export default function SignalChart({ 
  signal, 
  livePrice, 
  historicalData = [],
  timeframe = '5m',
  onTimeframeChange,
  className 
}: SignalChartProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const lineSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const [chartReady, setChartReady] = useState(false);

  // Initialize chart
  useEffect(() => {
    if (!chartContainerRef.current) return;

    const chart = createChart(chartContainerRef.current, {
      layout: {
        background: { color: '#1F2937' },
        textColor: '#D1D5DB',
      },
      grid: {
        vertLines: { color: '#374151' },
        horzLines: { color: '#374151' },
      },
      width: chartContainerRef.current.clientWidth,
      height: 400,
      timeScale: {
        borderColor: '#4B5563',
        timeVisible: true,
        secondsVisible: false,
      },
      rightPriceScale: {
        borderColor: '#4B5563',
      },
      crosshair: {
        mode: 1,
        vertLine: {
          color: '#6B7280',
          width: 1,
          style: LineStyle.Dashed,
        },
        horzLine: {
          color: '#6B7280',
          width: 1,
          style: LineStyle.Dashed,
        },
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: true,
      },
      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
      },
    });

    const lineSeries = chart.addLineSeries({
      color: '#3B82F6',
      lineWidth: 2,
      priceLineVisible: false,
    });

    chartRef.current = chart;
    lineSeriesRef.current = lineSeries;
    setChartReady(true);

    // Handle resize
    const handleResize = () => {
      if (chartContainerRef.current && chartRef.current) {
        chartRef.current.applyOptions({
          width: chartContainerRef.current.clientWidth,
        });
      }
    };

    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      chart.remove();
    };
  }, []);

  // Update historical data
  useEffect(() => {
    if (!lineSeriesRef.current || !chartReady) return;

    if (historicalData.length > 0) {
      const formattedData = historicalData.map(d => ({
        time: Math.floor(d.time / 1000) as Time,
        value: d.value,
      }));
      lineSeriesRef.current.setData(formattedData);
    }
  }, [historicalData, chartReady]);

  // Update live price
  useEffect(() => {
    if (!lineSeriesRef.current || !chartReady || !livePrice) return;

    const now = Math.floor(Date.now() / 1000) as Time;
    lineSeriesRef.current.update({
      time: now,
      value: livePrice,
    });
  }, [livePrice, chartReady]);

  // Draw signal levels (Entry, SL, TP)
  useEffect(() => {
    if (!chartRef.current || !chartReady) return;

    const chart = chartRef.current;

    // Clear existing price lines
    lineSeriesRef.current?.priceScale().applyOptions({});

    // Entry price line
    if (signal.entry_price) {
      lineSeriesRef.current?.createPriceLine({
        price: signal.entry_price,
        color: signal.direction === 'BUY' ? '#10B981' : '#EF4444',
        lineWidth: 2,
        lineStyle: LineStyle.Solid,
        axisLabelVisible: true,
        title: 'Entry',
      });
    }

    // Stop Loss line
    if (signal.stop_loss) {
      lineSeriesRef.current?.createPriceLine({
        price: signal.stop_loss,
        color: '#F59E0B',
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: 'SL',
      });
    }

    // Take Profit lines
    if (signal.take_profits && signal.take_profits.length > 0) {
      signal.take_profits.forEach((tp, index) => {
        lineSeriesRef.current?.createPriceLine({
          price: tp,
          color: '#06B6D4',
          lineWidth: 2,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: `TP${index + 1}`,
        });
      });
    }
  }, [signal, chartReady]);

  // Calculate risk/reward ratio
  const getRiskReward = () => {
    if (!signal.entry_price || !signal.stop_loss) return null;
    
    const risk = Math.abs(signal.entry_price - signal.stop_loss);
    const firstTP = signal.take_profits?.[0];
    
    if (!firstTP) return null;
    
    const reward = Math.abs(firstTP - signal.entry_price);
    const ratio = reward / risk;
    
    return {
      risk,
      reward,
      ratio: ratio.toFixed(2),
    };
  };

  const rr = getRiskReward();

  const timeframes = [
    { value: '1m', label: '1m' },
    { value: '5m', label: '5m' },
    { value: '15m', label: '15m' },
    { value: '30m', label: '30m' },
    { value: '1h', label: '1h' },
    { value: '4h', label: '4h' },
    { value: '1d', label: '1d' },
  ];

  const handleResetChart = () => {
    if (chartRef.current) {
      chartRef.current.timeScale().fitContent();
    }
  };

  return (
    <div className={cn('bg-gray-800 rounded-xl border border-gray-700 overflow-hidden', className)}>
      {/* Chart Header */}
      <div className="px-4 py-3 border-b border-gray-700 flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <h3 className="text-white font-semibold">{signal.symbol}</h3>
          <span className={cn(
            'text-xs font-medium px-2 py-1 rounded',
            signal.direction === 'BUY' 
              ? 'bg-green-500/20 text-green-400' 
              : 'bg-red-500/20 text-red-400'
          )}>
            {signal.direction}
          </span>
          {livePrice && (
            <span className="text-gray-400 text-sm font-mono">
              {livePrice.toFixed(5)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-3">
          {/* Timeframe Selector */}
          {onTimeframeChange && (
            <div className="flex items-center gap-2">
              <span className="text-gray-400 text-xs">Timeframe:</span>
              <select
                value={timeframe}
                onChange={(e) => onTimeframeChange(e.target.value)}
                className="bg-gray-700 text-white text-xs px-2 py-1 rounded border border-gray-600 focus:outline-none focus:border-cyan-500"
              >
                {timeframes.map(tf => (
                  <option key={tf.value} value={tf.value}>{tf.label}</option>
                ))}
              </select>
            </div>
          )}

          {/* R:R Ratio */}
          {rr && (
            <div className="flex items-center gap-2 text-sm">
              <span className="text-gray-400">R:R</span>
              <span className={cn(
                'font-semibold',
                parseFloat(rr.ratio) >= 2 ? 'text-green-400' : 
                parseFloat(rr.ratio) >= 1 ? 'text-yellow-400' : 
                'text-red-400'
              )}>
                1:{rr.ratio}
              </span>
            </div>
          )}

          {/* Reset Zoom Button */}
          <button
            onClick={handleResetChart}
            className="text-gray-400 hover:text-white text-xs transition px-2 py-1 rounded hover:bg-gray-700"
            title="Reset zoom"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
            </svg>
          </button>
        </div>
      </div>

      {/* Chart Canvas */}
      <div ref={chartContainerRef} className="w-full" />

      {/* Price Levels Legend */}
      <div className="px-4 py-3 border-t border-gray-700 grid grid-cols-2 md:grid-cols-4 gap-3">
        {signal.entry_price && (
          <PriceLevelBadge
            label="Entry"
            price={signal.entry_price}
            color={signal.direction === 'BUY' ? 'green' : 'red'}
          />
        )}
        {signal.stop_loss && (
          <PriceLevelBadge
            label="Stop Loss"
            price={signal.stop_loss}
            color="orange"
          />
        )}
        {signal.take_profits && signal.take_profits.length > 0 && (
          <>
            {signal.take_profits.slice(0, 2).map((tp, idx) => (
              <PriceLevelBadge
                key={idx}
                label={`TP${idx + 1}`}
                price={tp}
                color="cyan"
              />
            ))}
          </>
        )}
      </div>
    </div>
  );
}

function PriceLevelBadge({ 
  label, 
  price, 
  color 
}: { 
  label: string; 
  price: number; 
  color: 'green' | 'red' | 'orange' | 'cyan';
}) {
  const colorClasses = {
    green: 'bg-green-500/10 text-green-400',
    red: 'bg-red-500/10 text-red-400',
    orange: 'bg-orange-500/10 text-orange-400',
    cyan: 'bg-cyan-500/10 text-cyan-400',
  };

  return (
    <div className="flex flex-col gap-1">
      <span className="text-gray-400 text-xs uppercase">{label}</span>
      <span className={cn(
        'text-sm font-mono font-semibold px-2 py-1 rounded',
        colorClasses[color]
      )}>
        {price.toFixed(5)}
      </span>
    </div>
  );
}
