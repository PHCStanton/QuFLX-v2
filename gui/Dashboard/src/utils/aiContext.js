import { getHistoryKey } from './historyKey';

export const getAiImageSourceLabel = ({ imageSource, lastAnnotatedImage }) => {
  const src = String(imageSource || '').toLowerCase();
  const hasAnnotated = typeof lastAnnotatedImage === 'string' && lastAnnotatedImage.trim();

  if (src === 'none') return 'None';
  if (src === 'annotated') return hasAnnotated ? 'Annotated' : 'Annotated → Live fallback';
  return 'Live Snapshot';
};

export const resolveAiImage = async ({ imageSource, lastAnnotatedImage, captureImage }) => {
  const src = String(imageSource || '').toLowerCase();
  const hasAnnotated = typeof lastAnnotatedImage === 'string' && lastAnnotatedImage.trim();

  if (src === 'none') return null;
  if (src === 'annotated' && hasAnnotated) return lastAnnotatedImage;

  if ((src === 'live' || src === 'annotated') && typeof captureImage === 'function') {
    return captureImage();
  }

  return null;
};

const INDICATOR_SNAPSHOT_MAP = [
  ['RSI', 'rsi_14'],
  ['CCI', 'cci'],
  ['MACD Histogram', 'macd_histogram'],
  ['DeMarker', 'demarker'],
  ['ADX', 'adx'],
  ['ATR', 'atr_14'],
  ['Schaff Trend Cycle', 'schaff_tc'],
  ['SuperTrend', 'supertrend'],
  ['EMA', 'ema_16'],
  ['Bollinger Bands', 'bb_middle'],
  ['Support & Resistance', 'support_level'],
  ['EMA Cross-Over', 'ema_21'],
  ['RSI 21', 'rsi_21'],
  ['MACD', 'macd'],
  ['MACD Signal', 'macd_signal'],
  ['BB Upper', 'bb_upper'],
  ['BB Lower', 'bb_lower'],
  ['BB Width', 'bb_width'],
  ['ATR 21', 'atr_21'],
  ['Plus DI', 'plus_di'],
  ['Minus DI', 'minus_di'],
  ['Stochastic %K', 'stoch_k'],
  ['Stochastic %D', 'stoch_d'],
  ['Williams %R', 'williams_r'],
  ['ROC 10', 'roc_10'],
  ['EMA 50', 'ema_50'],
  ['EMA 100', 'ema_100'],
  ['SuperTrend Direction', 'supertrend_direction'],
  ['Resistance Level', 'resistance_level'],
  ['Distance to Resistance %', 'dist_to_resistance'],
  ['Distance to Support %', 'dist_to_support'],
  ['Resistance Freshness', 'resistance_freshness'],
  ['Support Freshness', 'support_freshness'],
  ['S/R Flip', 'sr_flip'],
];

const KEY_TO_INDICATOR_TYPE = {
  // Oscillators:
  rsi_14: 'rsi',
  rsi_21: 'rsi',
  cci: 'cci',
  macd_histogram: 'macd',
  macd: 'macd',
  macd_signal: 'macd',
  demarker: 'demarker',
  adx: 'adx',
  plus_di: 'adx',
  minus_di: 'adx',
  atr_14: 'atr',
  atr_21: 'atr',
  schaff_tc: 'stc',
  stoch_k: 'stoch',
  stoch_d: 'stoch',
  williams_r: 'williams_r',
  roc_10: 'roc',
  
  // Overlays:
  supertrend: 'supertrend',
  supertrend_direction: 'supertrend',
  ema_16: 'ema',
  ema_21: 'ema',
  ema_50: 'ema',
  ema_100: 'ema',
  bb_middle: 'bollinger_bands',
  bb_upper: 'bollinger_bands',
  bb_lower: 'bollinger_bands',
  bb_width: 'bollinger_bands',
  support_level: 'support_resistance',
  resistance_level: 'support_resistance',
  dist_to_resistance: 'support_resistance',
  dist_to_support: 'support_resistance',
  resistance_freshness: 'support_resistance',
  support_freshness: 'support_resistance',
  sr_flip: 'support_resistance',
};

const isKeyVisible = (key, activeIndicators, visibleOscillators) => {
  if (!Array.isArray(activeIndicators)) return false;

  const resolvedType = KEY_TO_INDICATOR_TYPE[key] || key;

  const activeInd = activeIndicators.find((ind) => {
    let t = ind.value || ind.type || '';
    if (t === 'macd_histogram') t = 'macd';
    return t === resolvedType || ind.key === key;
  });

  if (!activeInd) return false;
  if (activeInd.suspended) return false;

  if (activeInd.kind === 'oscillator') {
    let t = activeInd.value || activeInd.type || '';
    if (t === 'macd_histogram') t = 'macd';
    if (visibleOscillators[t] === false) return false;
  }

  return true;
};

const getContextWindowSizes = (uiMode) => {
  const mode = String(uiMode || '').toLowerCase();
  if (mode === 'modal') {
    return {
      tickKeep: 5,
      candleKeep: 10,
      snapshotKeep: 5,
    };
  }

  // Insights/default: keep context lean for lower TTFT and token cost.
  return {
    tickKeep: 12,
    candleKeep: 40,
    snapshotKeep: 12,
  };
};

const buildIndicatorSnapshots = ({ seriesForKey, activeIndicators, visibleOscillators, snapshotKeep }) => {
  const indicatorSnapshots = {};

  if (!seriesForKey || typeof seriesForKey !== 'object') {
    return indicatorSnapshots;
  }

  INDICATOR_SNAPSHOT_MAP.forEach(([name, key]) => {
    if (!isKeyVisible(key, activeIndicators, visibleOscillators)) return;
    const series = seriesForKey[key];
    if (!Array.isArray(series) || series.length === 0) return;
    indicatorSnapshots[name] = series.slice(-snapshotKeep);
  });

  if (Array.isArray(activeIndicators)) {
    activeIndicators.forEach((ind) => {
      if (!ind || !ind.key) return;
      const name = ind.name || ind.key;
      if (indicatorSnapshots[name]) return;

      if (!isKeyVisible(ind.key, activeIndicators, visibleOscillators)) return;

      const series = seriesForKey[ind.key];
      if (!Array.isArray(series) || series.length === 0) return;
      indicatorSnapshots[name] = series.slice(-snapshotKeep);
    });
  }

  return indicatorSnapshots;
};

export const buildAiContext = ({
  autoIncludeContext,
  marketData,
  historyCandles,
  selectedAssetKey,
  indicatorSeries,
  activeIndicators,
  selectedAsset,
  selectedTimeframe,
  visibleOscillators,
  uiMode = 'insights',
}) => {
  const includeContext = autoIncludeContext !== false;
  const { tickKeep, candleKeep, snapshotKeep } = getContextWindowSizes(uiMode);

  if (!includeContext) {
    return {
      asset: selectedAsset,
      timeframe: selectedTimeframe,
    };
  }

  const recentTicks = (marketData && selectedAssetKey && marketData[selectedAssetKey])
    ? marketData[selectedAssetKey].slice(-tickKeep)
    : [];

  const historyKey = getHistoryKey(selectedAssetKey || selectedAsset, selectedTimeframe);
  const rawCandles = (historyCandles && historyKey && historyCandles[historyKey]) || [];
  const recentCandles = Array.isArray(rawCandles) ? rawCandles.slice(-candleKeep) : [];

  const indicatorKey = selectedAsset && selectedTimeframe ? `${selectedAsset}|${selectedTimeframe}` : null;
  const seriesForKey = indicatorKey && indicatorSeries ? indicatorSeries[indicatorKey] : null;

  const visibleOscs = visibleOscillators || {};

  const indicatorSnapshots = buildIndicatorSnapshots({
    seriesForKey,
    activeIndicators,
    visibleOscillators: visibleOscs,
    snapshotKeep,
  });

  // FE chart indicators are for user reference only. Gateway injects backend
  // TA-Lib / TechnicalIndicatorsPipeline as the analysis source of truth.
  // We still send a light list of which overlays the user has enabled on-chart.
  const chartActiveIndicators = Array.isArray(activeIndicators)
    ? activeIndicators
        .filter((ind) => {
          if (ind.suspended) return false;
          let type = ind.value || ind.type || '';
          if (type === 'macd_histogram') type = 'macd';
          if (ind.kind === 'oscillator' && visibleOscs[type] === false) return false;
          return true;
        })
        .map((i) => i.name)
    : [];

  return {
    asset: selectedAsset,
    timeframe: selectedTimeframe,
    uiMode,
    currentPrice: recentTicks[recentTicks.length - 1]?.price,
    // Chart UI state only (not used as numeric analysis source).
    chartActiveIndicators,
    recentTicks,
    recentCandles,
    // Do NOT send FE indicator series as analysis input — backend overwrites.
    // Keep empty object so older servers still accept the field shape.
    indicatorSnapshots: {},
    // Explicit: gateway must run backend pipeline for entry analysis.
    skipBackendIndicators: false,
    preferBackendIndicators: true,
  };
};
