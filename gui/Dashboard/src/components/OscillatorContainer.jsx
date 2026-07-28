import { useEffect, useRef } from 'react';
import { createChart, LineSeries, HistogramSeries, LineStyle } from 'lightweight-charts';
import { prepareChartData } from '../utils/chartData';

// Known oscillator type keys — never use badge `value` (e.g. "14", "12,26,9") as type.
const KNOWN_OSCILLATOR_TYPES = [
  'rsi', 'macd', 'macd_histogram', 'adx', 'stoch', 'cci', 'demarker',
  'atr', 'stc', 'williams_r', 'roc',
];

/**
 * Resolve canonical oscillator type for multi-series rendering.
 * Priority: ind.type → id prefix → ind.key → never badge value.
 */
const resolveOscillatorType = (ind) => {
  if (ind?.type && typeof ind.type === 'string') return ind.type;
  if (typeof ind?.id === 'string') {
    const match = KNOWN_OSCILLATOR_TYPES.find((t) => ind.id.startsWith(`${t}-`));
    if (match) return match;
  }
  if (typeof ind?.key === 'string' && ind.key) {
    // key may be series column e.g. rsi_14 → rsi
    if (ind.key.startsWith('rsi')) return 'rsi';
    if (ind.key.startsWith('macd')) return 'macd_histogram';
    if (ind.key.startsWith('stoch')) return 'stoch';
    if (ind.key.startsWith('atr')) return 'atr';
    if (ind.key === 'schaff_tc' || ind.key === 'stc') return 'stc';
    return ind.key;
  }
  // Last resort: only accept value if it is a known type key (not a badge)
  if (typeof ind?.value === 'string' && KNOWN_OSCILLATOR_TYPES.includes(ind.value)) {
    return ind.value;
  }
  return '';
};

const OscillatorContainer = ({
  mainChart,
  selectedAsset,
  selectedTimeframe,
  oscillatorIndicators = [],
  indicatorSeries = {},
  indicatorStatus,
  onError,
  height = 200,
}) => {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const seriesRefsMap = useRef({}); // Store references to active series { indId: { seriesKey: seriesInstance } }
  const syncSubscriptionRef = useRef(null);
  const isDisposedRef = useRef(false);
  const dataRef = useRef([]);

  // 1. Initialize Single Chart Canvas
  useEffect(() => {
    if (!containerRef.current) return;
    isDisposedRef.current = false;

    const chart = createChart(containerRef.current, {
      layout: {
        background: { color: '#111827' },
        textColor: '#9CA3AF',
      },
      grid: {
        vertLines: { color: '#1F2937' },
        horzLines: { color: '#1F2937' },
      },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
      },
      width: containerRef.current.clientWidth,
      height: height,
    });

    chartRef.current = chart;

    // Set up ResizeObserver
    const resizeObserver = new ResizeObserver((entries) => {
      if (isDisposedRef.current || !chartRef.current) return;
      if (!entries.length || !entries[0].contentRect) return;
      const { width } = entries[0].contentRect;
      try {
        chartRef.current.applyOptions({ width, height });
      } catch (err) {
        if (!isDisposedRef.current) {
          console.error('Oscillator container resize failed:', err);
        }
      }
    });

    resizeObserver.observe(containerRef.current);

    return () => {
      isDisposedRef.current = true;
      resizeObserver.disconnect();
      if (chartRef.current) {
        try {
          chartRef.current.remove();
        } catch (err) {
          console.error('Oscillator container dispose failed:', err);
        }
      }
      chartRef.current = null;
      seriesRefsMap.current = {};
      syncSubscriptionRef.current = null;
    };
  }, [height]);

  // 2. Add/Remove Oscillator Series Dynamically based on active/visible indicators list
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    // Clear previous series instances
    Object.values(seriesRefsMap.current).forEach((seriesGroup) => {
      Object.values(seriesGroup).forEach((s) => {
        try { chart.removeSeries(s); } catch (_) {}
      });
    });
    seriesRefsMap.current = {};

    if (!oscillatorIndicators.length) return;

    const newSeriesMap = {};

    oscillatorIndicators.forEach((ind) => {
      const type = resolveOscillatorType(ind);
      const scaleId = ind.id; // Each indicator gets its own priceScaleId for auto-scaling overlay
      const baseColor = ind.options?.color || ind.color || '#a78bfa';

      const addLine = (key, color, lineWidth = 1.5, lineStyle = LineStyle.Solid) => {
        return chart.addSeries(LineSeries, {
          color,
          lineWidth,
          lineStyle,
          priceScaleId: scaleId,
          priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
        });
      };

      const addHist = (key, color) => {
        return chart.addSeries(HistogramSeries, {
          color,
          priceScaleId: scaleId,
          priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
        });
      };

      const group = {};

      if (type === 'macd' || type === 'macd_histogram') {
        group['hist'] = addHist('hist', '#60a5fa');
        group['macd'] = addLine('macd', '#3b82f6', 2);
        group['signal'] = addLine('signal', '#ef4444', 2);
      } else if (type === 'stoch') {
        group['k'] = addLine('k', '#3b82f6', 2);
        group['d'] = addLine('d', '#ef4444', 2, LineStyle.Dashed);
      } else if (type === 'adx') {
        group['adx'] = addLine('adx', '#ffffff', 2);
        group['plus'] = addLine('plus', '#22c55e', 1);
        group['minus'] = addLine('minus', '#ef4444', 1);
      } else {
        // Single line indicators (RSI, ATR, CCI, Williams %R, ROC, DeMarker, STC)
        const isRSI = type === 'rsi';
        const isCCI = type === 'cci';
        const isATR = type === 'atr';
        const isWilliams = type === 'williams_r';
        const color = isATR ? '#38bdf8' : isCCI ? '#facc15' : isWilliams ? '#a855f7' : baseColor;

        group['default'] = chart.addSeries(LineSeries, {
          color,
          lineWidth: 1.5,
          priceScaleId: scaleId,
          ...(isATR
            ? {
                priceFormat: {
                  type: 'custom',
                  minMove: 0.00001,
                  formatter: (price) => (Number.isFinite(price) ? price.toFixed(5) : ''),
                },
              }
            : {}),
        });
      }

      // Add Price lines/levels for overbought/oversold markers
      const primarySeries = Object.values(group)[0];
      if (primarySeries) {
        if (ind.params && ind.params.overbought !== undefined) {
          primarySeries.createPriceLine({
            price: ind.params.overbought,
            color: type === 'rsi' ? '#ef4444' : '#facc15',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: type === 'rsi' ? 'OB' : 'Level',
          });
        }
        if (ind.params && ind.params.oversold !== undefined) {
          primarySeries.createPriceLine({
            price: ind.params.oversold,
            color: type === 'rsi' ? '#3b82f6' : '#facc15',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: type === 'rsi' ? 'OS' : 'Level',
          });
        }
        if (type === 'macd' || type === 'macd_histogram' || type === 'cci' || type === 'roc') {
          primarySeries.createPriceLine({
            price: 0,
            color: '#4b5563',
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: false,
          });
        }
      }

      newSeriesMap[ind.id] = group;
    });

    seriesRefsMap.current = newSeriesMap;
  }, [oscillatorIndicators]);

  // 3. Handle Real-Time Data Stream Updates
  useEffect(() => {
    if (!chartRef.current || !seriesRefsMap.current) return;
    const key = selectedAsset && selectedTimeframe ? `${selectedAsset}|${selectedTimeframe}` : null;
    const seriesForKey = key && indicatorSeries ? indicatorSeries[key] : null;

    // Clear painted data when series missing (asset/TF switch) — prevent stale lines.
    if (!seriesForKey) {
      Object.values(seriesRefsMap.current).forEach((group) => {
        Object.values(group || {}).forEach((s) => {
          try { s.setData([]); } catch (_) { /* ignore */ }
        });
      });
      return;
    }

    try {
      let maxPoints = [];
      oscillatorIndicators.forEach((ind) => {
        const type = resolveOscillatorType(ind);
        const group = seriesRefsMap.current[ind.id];
        if (!group) return;

        let primaryData = null;
        if (type === 'macd' || type === 'macd_histogram') {
          const histData = seriesForKey['macd_histogram'] || [];
          const macdData = seriesForKey['macd'] || [];
          const signalData = seriesForKey['macd_signal'] || [];

          if (group['hist']) group['hist'].setData(prepareChartData(histData));
          if (group['macd']) group['macd'].setData(prepareChartData(macdData));
          if (group['signal']) group['signal'].setData(prepareChartData(signalData));

          primaryData = macdData;
        } else if (type === 'stoch') {
          const kData = seriesForKey['stoch_k'] || [];
          const dData = seriesForKey['stoch_d'] || [];

          if (group['k']) group['k'].setData(prepareChartData(kData));
          if (group['d']) group['d'].setData(prepareChartData(dData));

          primaryData = kData;
        } else if (type === 'adx') {
          const adxData = seriesForKey['adx'] || [];
          const plusData = seriesForKey['plus_di'] || [];
          const minusData = seriesForKey['minus_di'] || [];

          if (group['adx']) group['adx'].setData(prepareChartData(adxData));
          if (group['plus']) group['plus'].setData(prepareChartData(plusData));
          if (group['minus']) group['minus'].setData(prepareChartData(minusData));

          primaryData = adxData;
        } else {
          // Single line indicator
          const dataArr = seriesForKey[ind.key] || [];
          if (group['default'] && Array.isArray(dataArr)) {
            group['default'].setData(prepareChartData(dataArr));
            primaryData = dataArr;
          }
        }

        if (primaryData && primaryData.length > maxPoints.length) {
          maxPoints = primaryData;
        }
      });
      dataRef.current = maxPoints;
    } catch (err) {
      console.error('Error updating consolidated oscillator data:', err);
    }
  }, [indicatorSeries, selectedAsset, selectedTimeframe, oscillatorIndicators]);

  // 4. Synchronize timescale with Main Chart
  useEffect(() => {
    if (!mainChart || !chartRef.current || !mainChart.timeScale) {
      return;
    }

    const mainTimeScale = mainChart.timeScale();
    const sync = (range) => {
      if (isDisposedRef.current || !chartRef.current) return;
      if (!range || typeof range.from !== 'number' || typeof range.to !== 'number') return;
      if (!Number.isFinite(range.from) || !Number.isFinite(range.to) || range.from >= range.to) return;

      const points = dataRef.current;
      if (!Array.isArray(points) || points.length < 2) return;

      const toNumericTime = (time) => {
        if (typeof time === 'number') return time;
        if (typeof time === 'string') {
          const n = Number(time);
          return Number.isFinite(n) ? n : null;
        }
        return null;
      };

      const firstTime = toNumericTime(points[0]?.time);
      const lastTime = toNumericTime(points[points.length - 1]?.time);
      if (firstTime == null || lastTime == null) return;

      if (range.to < firstTime || range.from > lastTime) return;

      try {
        const oscTimeScale = chartRef.current.timeScale();
        oscTimeScale.setVisibleRange(range);
      } catch {}
    };

    mainTimeScale.subscribeVisibleTimeRangeChange(sync);

    const timeoutId = setTimeout(() => {
      if (isDisposedRef.current) return;
      const range = mainTimeScale.getVisibleRange();
      if (range) sync(range);
    }, 100);

    syncSubscriptionRef.current = { mainTimeScale, sync };

    return () => {
      if (syncSubscriptionRef.current) {
        mainTimeScale.unsubscribeVisibleTimeRangeChange(syncSubscriptionRef.current.sync);
      }
      clearTimeout(timeoutId);
    };
  }, [mainChart]);

  return <div ref={containerRef} className="w-full h-full" />;
};

export default OscillatorContainer;
