import { create } from 'zustand';
import { withQuFLXPersist, QFLX_PERSIST_KEYS } from './persistMiddleware';
import { getApiBaseUrl } from '../api/apiBase';

const SETTINGS_VERSION = 6;

const normalizeTheme = (value) => {
  if (value === 'black-white') return 'black-white';
  if (value === 'ironman') return 'ironman';
  if (value === 'orange-dark') return 'orange-dark';
  if (value === 'system') return 'system';
  if (value === 'dark') return 'dark';
  return 'dark';
};

const normalizeFontSize = (value) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return 13;
  // Limit to reasonable web app font sizes
  if (n < 10) return 10;
  if (n > 24) return 24;
  return n;
};

const normalizeAiImageSource = (value) => {
  const v = String(value || '').toLowerCase();
  if (v === 'none') return 'none';
  if (v === 'annotated') return 'annotated';
  return 'live';
};

const normalizeVoiceInputMode = (value) => {
  const v = String(value || '').toLowerCase();
  if (v === 'browser') return 'browser';
  if (v === 'server') return 'server';
  return 'off';
};

const normalizeVoiceReadBackRate = (value) => clampNumber(value, { min: 0.5, max: 2, fallback: 1 });
const normalizeVoiceReadBackPitch = (value) => clampNumber(value, { min: 0, max: 2, fallback: 1 });
const normalizeVoiceUri = (value) => {
  const v = typeof value === 'string' ? value.trim() : '';
  return v || null;
};

const normalizeVoiceReadBackMode = (value) => {
  const v = String(value || '').toLowerCase();
  if (v === 'server') return 'server';  // xAI natural voice
  return 'browser';  // Browser TTS (default)
};

const normalizeVoiceReadBackVoice = (value) => {
  const v = String(value || '').trim();
  const allowed = ['Ara', 'Eve', 'Leo', 'Orion', 'Nova', 'Sage'];
  if (allowed.includes(v)) return v;
  return 'Ara';  // Default xAI voice
};

const normalizeScreenshotTool = (value) => {
  const v = String(value || '').toLowerCase();
  if (v === 'line') return 'line';
  if (v === 'rect') return 'rect';
  if (v === 'text') return 'text';
  if (v === 'circle') return 'circle';
  return 'arrow';
};

const normalizeScreenshotColor = (value) => {
  const v = String(value || '').toLowerCase();
  if (v === 'blue') return 'blue';
  if (v === 'white') return 'white';
  if (v === 'yellow') return 'yellow';
  if (v === 'green') return 'green';
  return 'orange';
};

const normalizeScreenshotFontSize = (value) => {
  const n = Number(value);
  if (n === 12 || n === 16 || n === 20 || n === 28) return n;
  return defaultSettings.screenshot.defaultFontSize;
};

const normalizeScreenshotSaveMode = (value) => {
  const v = String(value || '').toLowerCase();
  if (v === 'crop') return 'crop';
  return 'full';
};

const normalizeAiModel = (value) => {
  const v = String(value || '').toLowerCase();
  const allowed = ['grok-4', 'grok-4-fast', 'gemma-local'];
  return allowed.includes(v) ? v : 'grok-4-fast';
};

const AUTO_SAVE_DELAY_MS = 800;

const defaultSettings = {
  version: SETTINGS_VERSION,
  global: {
    theme: 'dark',
    language: 'en',
    autoStartCollector: true,
    autoStartGateway: true,
    debugLevel: 'info',
    sidebarSkinDataUrl: null,
    dashboardBgDataUrl: null,
    fontSize: 13,
  },
  automation: {
    historyWaitTime: 1.5,
    linkTimeframeSync: false,
    retryAttempts: 2,
    retryDelay: 500,
    autoRefreshInterval: 5,
  },
  analysis: {
    defaultTimeframe: '1m',
    chartPrecision: 5,
    autoLoadIndicators: false,
    indicatorPresetId: 'custom',
    dataSourceMode: 'history_and_streaming',
    showIndicatorPriceLabels: true,
    showChartTooltip: true,
    showChartWatermark: true,
    visibleOscillators: { rsi: true, macd: true, williams_r: true, roc: true, demarker: true, adx: true, atr: true, stc: true, stoch: false, cci: false },
  },
  ai: {
    responseVerbosity: 'balanced',
    autoIncludeChart: true,
    autoIncludeContext: true,
    imageSource: 'none',
    voiceInputMode: 'off',
    voiceReadBackEnabled: false,
    voiceReadBackMode: 'browser',  // 'browser' (TTS) or 'server' (xAI natural voice)
    voiceReadBackVoice: 'Ara',     // xAI voice: Ara, Eve, Leo, Orion, Nova, Sage
    voiceReadBackRate: 1,
    voiceReadBackPitch: 1,
    voiceReadBackVoiceURI: null,
    customInstructions: '',
    defaultModel: 'grok-4-fast',
    alertDispatchModel: 'grok-4-fast',
  },
  screenshot: {
    defaultTool: 'arrow',
    defaultColor: 'orange',
    defaultFontSize: 16,
    notesMarginEnabled: false,
    notesMarginWidth: 320,
    saveMode: 'full',
    emojiStripEnabled: false,
  },
  userProfile: {
    displayName: '',
    experienceLevel: 'intermediate',
  },
  riskManager: {
    dailyMaxTrades: 10,
    maxConsecutiveLosses: 3,
    dailyProfitTarget: 50,
    maxDrawdownPercent: 5,
  },
  alerts: {
    // AI gate before Immediate Action signals (can disable for lower latency)
    enableAIConfirm: true,
    minAIConfidence: 0.7,
    candleCount: 100,
    discordWebhookUrl: '',
    // both | discord_only | native_only
    notificationChannel: 'both',
    alertCooldownMinutes: 5,
    enableTickLogging: false,
    tickChunkSize: 1000,
    tickLoggingDir: 'data/ticks',
  },
  calendarJournal: {},
  strategyLab: {},
  liveTrading: {
    defaultAmount: 10,
    defaultExpiration: 300,
    minAmount: 1,
    maxAmount: 1000,
    confirmRealTrades: true,
    tradeCooldownSeconds: 3,
  },
};

const clampNumber = (value, { min, max, fallback }) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  if (n < min) return min;
  if (n > max) return max;
  return n;
};

const sanitizeSettingsForBackend = (settings) => {
  const next = { ...settings };
  if (next.global) {
    next.global = { ...next.global };
    delete next.global.sidebarSkinDataUrl;
    delete next.global.dashboardBgDataUrl;
  }
  return next;
};

const normalizeSettings = (settings) => {
  const s = settings && typeof settings === 'object' ? settings : {};

  // Ensure analysis.visibleOscillators exists and is an object
  if (s.analysis && (!s.analysis.visibleOscillators || typeof s.analysis.visibleOscillators !== 'object')) {
    s.analysis.visibleOscillators = { ...defaultSettings.analysis.visibleOscillators };
  }

  const merged = {
    ...defaultSettings,
    ...s,
    global: {
      ...(defaultSettings.global || {}),
      ...(s.global || {}),
    },
    automation: {
      ...(defaultSettings.automation || {}),
      ...(s.automation || {}),
    },
    analysis: {
      ...(defaultSettings.analysis || {}),
      ...(s.analysis || {}),
    },
    ai: {
      ...(defaultSettings.ai || {}),
      ...(s.ai || {}),
    },
    screenshot: {
      ...(defaultSettings.screenshot || {}),
      ...(s.screenshot || {}),
    },
    userProfile: {
      ...(defaultSettings.userProfile || {}),
      ...(s.userProfile || {}),
    },
    riskManager: {
      ...(defaultSettings.riskManager || {}),
      ...(s.riskManager || {}),
    },
    alerts: {
      ...(defaultSettings.alerts || {}),
      ...(s.alerts || {}),
    },
    calendarJournal: {
      ...(defaultSettings.calendarJournal || {}),
      ...(s.calendarJournal || {}),
    },
    strategyLab: {
      ...(defaultSettings.strategyLab || {}),
      ...(s.strategyLab || {}),
    },
    liveTrading: {
      ...(defaultSettings.liveTrading || {}),
      ...(s.liveTrading || {}),
    },
  };

  merged.analysis.visibleOscillators = {
    ...defaultSettings.analysis.visibleOscillators,
    ...(merged.analysis.visibleOscillators || {}),
  };

  merged.global.theme = normalizeTheme(merged.global.theme);
  merged.global.fontSize = normalizeFontSize(merged.global.fontSize);
  merged.ai = { ...(merged.ai || {}) };
  merged.ai.imageSource = normalizeAiImageSource(merged.ai.imageSource);
  merged.ai.voiceInputMode = normalizeVoiceInputMode(merged.ai.voiceInputMode);
  merged.ai.voiceReadBackEnabled = Boolean(merged.ai.voiceReadBackEnabled);
  merged.ai.voiceReadBackMode = normalizeVoiceReadBackMode(merged.ai.voiceReadBackMode);
  merged.ai.voiceReadBackVoice = normalizeVoiceReadBackVoice(merged.ai.voiceReadBackVoice);
  merged.ai.voiceReadBackRate = normalizeVoiceReadBackRate(merged.ai.voiceReadBackRate);
  merged.ai.voiceReadBackPitch = normalizeVoiceReadBackPitch(merged.ai.voiceReadBackPitch);
  merged.ai.voiceReadBackVoiceURI = normalizeVoiceUri(merged.ai.voiceReadBackVoiceURI);
  merged.ai.customInstructions = String(merged.ai.customInstructions || '');
  merged.ai.defaultModel = normalizeAiModel(merged.ai.defaultModel);
  merged.ai.alertDispatchModel = normalizeAiModel(merged.ai.alertDispatchModel);


  merged.screenshot = { ...(merged.screenshot || {}) };
  merged.screenshot.defaultTool = normalizeScreenshotTool(merged.screenshot.defaultTool);
  merged.screenshot.defaultColor = normalizeScreenshotColor(merged.screenshot.defaultColor);
  merged.screenshot.defaultFontSize = normalizeScreenshotFontSize(merged.screenshot.defaultFontSize);
  merged.screenshot.notesMarginEnabled = Boolean(merged.screenshot.notesMarginEnabled);
  merged.screenshot.notesMarginWidth = clampNumber(merged.screenshot.notesMarginWidth, {
    min: 200,
    max: 600,
    fallback: defaultSettings.screenshot.notesMarginWidth,
  });
  merged.screenshot.saveMode = normalizeScreenshotSaveMode(merged.screenshot.saveMode);
  merged.screenshot.emojiStripEnabled = Boolean(merged.screenshot.emojiStripEnabled);

  merged.alerts = { ...(merged.alerts || {}) };
  merged.alerts.enableAIConfirm = merged.alerts.enableAIConfirm !== false;
  merged.alerts.minAIConfidence = clampNumber(merged.alerts.minAIConfidence, { min: 0, max: 1, fallback: 0.7 });
  merged.alerts.candleCount = clampNumber(merged.alerts.candleCount, { min: 30, max: 500, fallback: 100 });
  merged.alerts.alertCooldownMinutes = clampNumber(merged.alerts.alertCooldownMinutes, { min: 1, max: 1440, fallback: 5 });
  merged.alerts.enableTickLogging = Boolean(merged.alerts.enableTickLogging);
  merged.alerts.tickChunkSize = clampNumber(merged.alerts.tickChunkSize, { min: 10, max: 10000, fallback: 1000 });
  merged.alerts.discordWebhookUrl = String(merged.alerts.discordWebhookUrl || '');
  merged.alerts.tickLoggingDir = String(merged.alerts.tickLoggingDir || 'data/ticks');
  {
    const ch = String(merged.alerts.notificationChannel || 'both').toLowerCase().replace(/[\s-]+/g, '_');
    if (ch === 'discord' || ch === 'discord_only') {
      merged.alerts.notificationChannel = 'discord_only';
    } else if (ch === 'native' || ch === 'native_only' || ch === 'local' || ch === 'local_only') {
      merged.alerts.notificationChannel = 'native_only';
    } else {
      merged.alerts.notificationChannel = 'both';
    }
  }

  return merged;
};

const mergeSettings = (current, incoming) => {
  const localSidebarSkinDataUrl = current.global?.sidebarSkinDataUrl ?? null;
  const localDashboardBgDataUrl = current.global?.dashboardBgDataUrl ?? null;
  const merged = {
    ...current,
    ...(incoming || {}),
    global: {
      ...(current.global || {}),
      ...(incoming?.global || {}),
      sidebarSkinDataUrl: localSidebarSkinDataUrl,
      dashboardBgDataUrl: localDashboardBgDataUrl,
    },
    automation: {
      ...(current.automation || {}),
      ...(incoming?.automation || {}),
    },
    analysis: {
      ...(current.analysis || {}),
      ...(incoming?.analysis || {}),
    },
    ai: {
      ...(current.ai || {}),
      ...(incoming?.ai || {}),
    },
    screenshot: {
      ...(current.screenshot || {}),
      ...(incoming?.screenshot || {}),
    },
    userProfile: {
      ...(current.userProfile || {}),
      ...(incoming?.userProfile || {}),
    },
    riskManager: {
      ...(current.riskManager || {}),
      ...(incoming?.riskManager || {}),
    },
    alerts: {
      ...(current.alerts || {}),
      ...(incoming?.alerts || {}),
    },
    calendarJournal: {
      ...(current.calendarJournal || {}),
      ...(incoming?.calendarJournal || {}),
    },
    strategyLab: {
      ...(current.strategyLab || {}),
      ...(incoming?.strategyLab || {}),
    },
    liveTrading: {
      ...(current.liveTrading || {}),
      ...(incoming?.liveTrading || {}),
    },
  };

  merged.automation = {
    ...(merged.automation || {}),
    historyWaitTime: clampNumber(merged.automation?.historyWaitTime, {
      min: 0.5,
      max: 5,
      fallback: defaultSettings.automation.historyWaitTime,
    }),
    autoRefreshInterval: clampNumber(merged.automation?.autoRefreshInterval, {
      min: 1,
      max: 60,
      fallback: defaultSettings.automation.autoRefreshInterval || 5,
    }),
  };

  return normalizeSettings(merged);
};

const useSettingsStore = create(
  withQuFLXPersist(QFLX_PERSIST_KEYS.settings, SETTINGS_VERSION, {
    migrate: (persistedState) => {
      const next = { ...persistedState };
      if (next && next.settings) {
        next.settings = normalizeSettings(next.settings);
      }
      return next;
    }
  })((set, get) => {
    let saveTimeout = null;

    const scheduleSave = (nextSettings) => {
      if (saveTimeout) {
        clearTimeout(saveTimeout);
      }
      const payload = nextSettings || get().settings;
      saveTimeout = setTimeout(() => {
        get().saveSettings(payload);
      }, AUTO_SAVE_DELAY_MS);
    };

    return {
      settings: defaultSettings,

      fetchSettings: async () => {
        try {
          const current = get().settings;
          const response = await fetch(`${getApiBaseUrl()}/api/v1/settings`);
          if (response.ok) {
            const backendSettings = await response.json();
            set({ settings: mergeSettings(current, backendSettings) });
          }
        } catch (error) {
          console.error('Failed to fetch settings from backend:', error);
        }
      },

      saveSettings: async (newSettings) => {
        try {
          const current = get().settings;
          const payload = sanitizeSettingsForBackend(normalizeSettings(newSettings || current));
          const response = await fetch(`${getApiBaseUrl()}/api/v1/settings`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          if (response.ok) {
            const saved = await response.json();
            set({ settings: mergeSettings(current, saved) });
            return true;
          }
        } catch (error) {
          console.error('Failed to save settings to backend:', error);
        }
        return false;
      },

      setSettings: (next) => set({ settings: normalizeSettings(next) }),

      applyProfileSettings: (next) => {
        set({ settings: normalizeSettings(next) });
      },

      updateSection: (section, partial) => {
        const current = get().settings;
        const prevSection = current[section] || {};
        const nextSettings = {
          ...current,
          [section]: {
            ...prevSection,
            ...partial
          }
        };
        const normalized = normalizeSettings(nextSettings);
        set({ settings: normalized });
        scheduleSave(normalized);
      },

      resetSection: (section) => {
        const current = get().settings;
        const baseSection = defaultSettings[section] || {};
        const nextSettings = {
          ...current,
          [section]: baseSection
        };
        const normalized = normalizeSettings(nextSettings);
        set({ settings: normalized });
        scheduleSave(normalized);
      },

      resetAll: () => {
        set({ settings: defaultSettings });
        get().saveSettings(defaultSettings);
      },
    };
  })
);

export default useSettingsStore;
