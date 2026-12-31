import CollapsiblePanel from './CollapsiblePanel';
import AssetPayoutPanel from './AssetPayoutPanel';
import { Volume2 } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import AnalysisToggle from './AnalysisToggle';
import { EntryIcon, LevelsIcon, TopDownIcon, IndicatorsIcon } from './AnalysisIcons';
import useMarketStore from '../store/marketStore';
import useSettingsStore from '../store/settingsStore';
import useAskAi from '../hooks/useAskAi';
import { askAI, askAIStream } from '../api/aiClient';
import { getAiImageSourceLabel, buildAiContext } from '../utils/aiContext';
import useVoiceAgent from '../hooks/useVoiceAgent';
import useTextToSpeech from '../utils/useTextToSpeech';
import useNaturalVoice from '../hooks/useNaturalVoice';
import useAiProvidersStore from '../store/aiProvidersStore';
import AiModelSelector from './AiModelSelector';

const selectVisibleOscillators = (state) => state.settings?.analysis?.visibleOscillators;
const defaultVisibleOscillators = {
  rsi: true, macd: true, williams_r: true, roc: true,
  demarker: true, adx: true, atr: true, stc: true,
  stoch: false, cci: false,
};

const AiInsightsPanel = () => {
  const { settings } = useSettingsStore();
  const visibleOscillators = useSettingsStore(selectVisibleOscillators) || defaultVisibleOscillators;
  const [selectedModel, setSelectedModel] = useState(settings?.ai?.defaultModel || 'grok-4-fast');
  const providers = useAiProvidersStore((state) => state.providers);
  const providersError = useAiProvidersStore((state) => state.error);
  const refreshAiProviders = useAiProvidersStore((state) => state.refresh);
  const {
    aiMessages,
    appendAiMessage,
    clearAiMessages,
    aiDraftPrompt,
    setAiDraftPrompt,
    captureChartImage,
    lastAnnotatedScreenshotDataUrl,
    marketData,
    historyCandles,
    selectedAssetKey,
    indicatorSeries,
    activeIndicators,
    selectedAsset,
    selectedTimeframe,
    setError,
  } = useMarketStore();

  const imageSourceLabel = useMemo(() => {
    return getAiImageSourceLabel({
      imageSource: settings?.ai?.imageSource,
      lastAnnotatedImage: lastAnnotatedScreenshotDataUrl,
    });
  }, [settings?.ai?.imageSource, lastAnnotatedScreenshotDataUrl]);

  const { isAsking, ask } = useAskAi({
    askAI,
    askAIStream,
    captureImage: captureChartImage,
    lastAnnotatedImage: lastAnnotatedScreenshotDataUrl,
    imageSource: settings?.ai?.imageSource,
    autoIncludeContext: settings?.ai?.autoIncludeContext,
    responseVerbosity: settings?.ai?.responseVerbosity,
    uiMode: 'insights',
    customInstructions: settings?.ai?.customInstructions,
    marketData,
    historyCandles,
    selectedAssetKey,
    indicatorSeries,
    activeIndicators,
    selectedAsset,
    selectedTimeframe,
    onError: setError,
    visibleOscillators,
  });

  const messagesEndRef = useRef(null);
  const [analysisFilters, setAnalysisFilters] = useState({
    entries: false,
    levels: false,
    confluences: false,
    topDown: false
  });

  const [transcriptDraft, setTranscriptDraft] = useState('');

  // Browser TTS
  const {
    supported: ttsSupported,
    isSpeaking: isTtsSpeaking,
    isPaused: isTtsPaused,
    speak: speakTts,
    stop: stopTts,
    pause: pauseTts,
    resume: resumeTts,
  } = useTextToSpeech({ onError: setError });

  // xAI Natural Voice TTS
  const {
    isSpeaking: isNaturalSpeaking,
    speak: speakNatural,
    stop: stopNatural,
  } = useNaturalVoice({
    onError: setError,
    voice: settings?.ai?.voiceReadBackVoice || 'Ara',
  });

  const readBackMode = settings?.ai?.voiceReadBackMode || 'browser';
  const readBackEnabled = Boolean(settings?.ai?.voiceReadBackEnabled);

  // Unified speaking state
  const isSpeaking = readBackMode === 'server' ? isNaturalSpeaking : isTtsSpeaking;

  const ttsEnabled = readBackEnabled && (readBackMode === 'server' || ttsSupported);
  const ttsOptions = useMemo(
    () => ({
      rate: settings?.ai?.voiceReadBackRate,
      pitch: settings?.ai?.voiceReadBackPitch,
      voiceURI: settings?.ai?.voiceReadBackVoiceURI || '',
    }),
    [settings?.ai?.voiceReadBackPitch, settings?.ai?.voiceReadBackRate, settings?.ai?.voiceReadBackVoiceURI]
  );

  const speakMessage = (m) => {
    if (!readBackEnabled) {
      setError('Enable Voice Read-Back in Settings.');
      return;
    }
    const text = String(m?.content || '').trim();
    if (!text) return;

    if (readBackMode === 'server') {
      speakNatural(text);
    } else {
      if (!ttsSupported) {
        setError('Voice Read-Back not supported in this browser.');
        return;
      }
      speakTts(text, ttsOptions);
    }
  };

  const stopSpeaking = useCallback(() => {
    if (readBackMode === 'server') {
      stopNatural();
    } else {
      stopTts();
    }
  }, [readBackMode, stopNatural, stopTts]);

  useEffect(() => {
    if (!isAsking) return;
    if (isSpeaking) stopSpeaking();
  }, [isAsking, isSpeaking, stopSpeaking]);

  useEffect(() => {
    // Auto-scroll to bottom when messages change
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [aiMessages]);

  useEffect(() => {
    void refreshAiProviders();
  }, [refreshAiProviders]);


  const contextInstructions = useMemo(() => {
    const custom = settings?.ai?.customInstructions;
    const ctx = buildAiContext({
      autoIncludeContext: true,
      marketData,
      historyCandles,
      selectedAssetKey,
      indicatorSeries,
      activeIndicators,
      selectedAsset,
      selectedTimeframe,
      uiMode: 'insights',
      visibleOscillators,
    });

    const dataCtx = { ...ctx };
    delete dataCtx.asset;
    delete dataCtx.timeframe;

    let base = `You are the QuFLX AI Insights Assistant. Analyzing ${selectedAsset || 'the asset'} on ${selectedTimeframe || 'the chart'}.\n\n`;
    base += `Current Market Data Context:\n${JSON.stringify(dataCtx, null, 2)}\n\n`;
    base += `Respond concisely. If the user asks for current price or indicators, refer to the data provided above. NEVER say you are using simulation data.`;

    if (custom) {
      base = `${custom}\n\n${base}`;
    }
    return base;
  }, [selectedAsset, selectedTimeframe, settings?.ai?.customInstructions, marketData, historyCandles, selectedAssetKey, indicatorSeries, activeIndicators, visibleOscillators]);

  const {
    status: voiceStatus,
    transcript,
    partial: partialTranscript,
    connect: connectVoice,
    disconnect: disconnectVoice,
    startRecording,
    stopRecording,
    isConnected: isVoiceConnected,
    isRecording,
  } = useVoiceAgent({
    onError: setError,
    mode: settings?.ai?.voiceInputMode || 'off',
    voice: settings?.ai?.voiceReadBackVoice || 'Ara',
    instructions: contextInstructions
  });

  useEffect(() => {
    const text = String(transcript || '').trim();
    if (!text) return;
    setTranscriptDraft(text);
  }, [transcript]);

  const toggleFilter = (key) => {
    setAnalysisFilters(prev => ({ ...prev, [key]: !prev[key] }));
  };

  const handleInsertTranscript = () => {
    const merged = `${String(aiDraftPrompt || '').trim()} ${String(transcriptDraft || '').trim()}`.trim();
    if (!merged) return;
    setAiDraftPrompt(merged);
    setTranscriptDraft('');
  };

  const handleSend = async () => {
    let prompt = String(aiDraftPrompt || '').trim();

    // Construct additional prompt requirements if filters are active
    const requirements = [];
    if (analysisFilters.entries) requirements.push('- IMMEDIATE ENTRIES: Check for high-conviction entries (Rate X/10). Specify Expiry (15s/30s/1m/etc).');
    if (analysisFilters.levels) requirements.push('- KEY LEVELS: Identify Limit/Stop order zones & Breakout levels.');
    if (analysisFilters.confluences) requirements.push('- CONFLUENCES: List matching indicators (EMA, RSI, BB, etc) confirming bias.');
    if (analysisFilters.topDown) requirements.push(
      '- TOP-DOWN ANALYSIS (Insights): Walk HTF → mid → entry TF. State HTF bias, mid structure, entry trigger, confluence, invalidation, and expiry scaled to chart TF (not 15s scalps unless chart is 1m). Prefer aiEdgeStack when present.'
    );

    if (requirements.length) {
      const prefix = prompt ? `${prompt}\n\n` : '';
      prompt = `${prefix}Please include the following in your analysis:\n${requirements.join('\n')}`;
    }

    if (!prompt) return;

    appendAiMessage({ role: 'user', content: prompt, meta: { asset: selectedAsset, timeframe: selectedTimeframe } });
    setAiDraftPrompt('');

    // Placeholder assistant bubble for SSE streaming (same pattern as AskAiModal).
    appendAiMessage({
      role: 'assistant',
      content: '',
      meta: { asset: selectedAsset, timeframe: selectedTimeframe, streaming: true },
    });

    const result = await ask({
      prompt,
      model: selectedModel,
      onChunk: (partial) => {
        // Update the last assistant message in-place for progressive display.
        useMarketStore.setState((state) => {
          const messages = Array.isArray(state.aiMessages) ? [...state.aiMessages] : [];
          for (let i = messages.length - 1; i >= 0; i -= 1) {
            if (messages[i]?.role === 'assistant') {
              messages[i] = {
                ...messages[i],
                content: String(partial || ''),
                meta: { ...(messages[i].meta || {}), streaming: true },
              };
              break;
            }
          }
          return { aiMessages: messages };
        });
      },
    });
    if (result?.aborted) return;
    if (!result) {
      // Remove empty streaming placeholder on failure.
      useMarketStore.setState((state) => {
        const messages = Array.isArray(state.aiMessages) ? [...state.aiMessages] : [];
        const last = messages[messages.length - 1];
        if (last?.role === 'assistant' && !String(last.content || '').trim()) {
          messages.pop();
        }
        return { aiMessages: messages };
      });
      return;
    }
    useMarketStore.setState((state) => {
      const messages = Array.isArray(state.aiMessages) ? [...state.aiMessages] : [];
      for (let i = messages.length - 1; i >= 0; i -= 1) {
        if (messages[i]?.role === 'assistant') {
          messages[i] = {
            ...messages[i],
            content: result.answer,
            meta: {
              asset: selectedAsset,
              timeframe: selectedTimeframe,
              provider: result.meta?.model || null,
              streaming: false,
            },
          };
          break;
        }
      }
      return { aiMessages: messages };
    });
  };

  return (
    <div className="col-span-3 flex flex-col gap-3 h-full min-h-0 bg-dashboard-bg p-2 custom-scrollbar overflow-y-auto">
      {/* 92% Payout Assets Section */}
      <CollapsiblePanel
        id="ai-insights-assets"
        title="92% Payout Assets"
        defaultOpen={false}
        expandable={true}
        className="bg-section-bg"
      >
        <div className="overflow-hidden rounded-lg">
          <AssetPayoutPanel
            showControls={false}
          />
        </div>
      </CollapsiblePanel>

      <CollapsiblePanel
        id="ai-insights-main"
        title="AI Insights"
        expandable={true}
        className="bg-section-bg"
        headerLeft={
          <div className="flex items-center gap-2">
            <Volume2 className={isSpeaking ? "text-accent-primary animate-pulse" : "text-text-secondary"} size={18} />
            <h3 className="text-sm font-bold text-text-primary uppercase tracking-tight">AI Insights</h3>
            <AiModelSelector
              value={selectedModel}
              onChange={setSelectedModel}
              providers={providers}
              error={providersError}
              size="sm"
            />
          </div>
        }
      >
        <div className="flex flex-col h-full min-h-[400px]">
          {Array.isArray(aiMessages) && aiMessages.length ? (
            <div className="flex-1 space-y-2 overflow-y-auto custom-scrollbar pr-1 max-h-[500px]">
              {aiMessages.map((m, idx) => (
                <div
                  key={`${m.ts || 0}-${idx}`}
                  className={`rounded-xl border px-3 py-2 ${m.role === 'assistant' ? 'bg-[#0f1419] border-gray-800' : 'bg-[#0f1419]/60 border-gray-800/80'}`}
                >
                  <div className="text-[11px] text-gray-500 mb-1">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        {m.role === 'assistant' ? 'AI' : 'You'}
                        {m.meta?.asset ? ` · ${m.meta.asset}` : ''}
                        {m.meta?.timeframe ? ` · ${m.meta.timeframe}` : ''}
                      </div>
                      {m.role === 'assistant' ? (
                        <button
                          type="button"
                          onClick={() => speakMessage(m)}
                          className={`px-2 py-0.5 text-[10px] rounded border ${ttsEnabled
                            ? 'bg-[#0f1419] text-gray-300 border-gray-700 hover:bg-gray-800'
                            : 'bg-[#0f1419] text-gray-500 border-gray-800 opacity-70 cursor-not-allowed'
                            }`}
                          disabled={!ttsEnabled}
                        >
                          <Volume2 size={12} />
                        </button>
                      ) : null}
                    </div>
                  </div>
                  <pre className="whitespace-pre-wrap text-sm text-gray-100">{String(m.content || '')}</pre>
                </div>
              ))}
              <div ref={messagesEndRef} />
            </div>
          ) : (
            <div className="text-sm text-gray-500">
              Ask a question to start a session. Use this panel for top-down analysis, follow-ups, and journaling-style debriefs.
            </div>
          )}

          <div className="pt-3 mt-auto border-t border-gray-800 shrink-0">
            {/* Analysis Toggles */}
            <div className="flex items-center gap-2 mb-2 overflow-x-auto no-scrollbar pb-1">
              <AnalysisToggle
                active={analysisFilters.entries}
                onClick={() => toggleFilter('entries')}
                icon={EntryIcon}
                tooltip="Immediate Entries & Expiries"
                size={34}
              />
              <AnalysisToggle
                active={analysisFilters.levels}
                onClick={() => toggleFilter('levels')}
                icon={LevelsIcon}
                tooltip="Key Levels & Limit Orders"
                size={34}
              />
              <AnalysisToggle
                active={analysisFilters.confluences}
                onClick={() => toggleFilter('confluences')}
                icon={IndicatorsIcon}
                tooltip="Confluences (Indicators)"
                size={34}
              />
              <AnalysisToggle
                active={analysisFilters.topDown}
                onClick={() => toggleFilter('topDown')}
                icon={TopDownIcon}
                tooltip="Top-Down Analysis"
                size={34}
              />
            </div>

            <textarea
              value={aiDraftPrompt}
              onChange={(e) => setAiDraftPrompt(e.target.value)}
              rows={4}
              className="w-full bg-[#0f1419] border border-gray-800 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:ring-2 focus:ring-purple-500/40"
              placeholder="Type a follow-up question…"
            />

            {settings?.ai?.voiceInputMode !== 'off' && (
              <div className="mt-2">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={isVoiceConnected ? disconnectVoice : connectVoice}
                    className={`px-3 py-1.5 text-[12px] rounded border ${isVoiceConnected
                      ? 'bg-emerald-600 text-white border-emerald-700 hover:bg-emerald-700'
                      : voiceStatus === 'connecting'
                        ? 'bg-[#0f1419] text-gray-200 border-gray-800 opacity-80'
                        : 'bg-[#0f1419] text-gray-200 border-gray-800 hover:bg-gray-800'
                      }`}
                  >
                    {isVoiceConnected ? 'Voice Connected' : voiceStatus === 'connecting' ? 'Connecting…' : 'Voice'}
                  </button>
                  <button
                    type="button"
                    onClick={isRecording ? stopRecording : startRecording}
                    disabled={!isVoiceConnected}
                    className={`px-3 py-1.5 text-[12px] rounded border disabled:opacity-60 disabled:cursor-not-allowed ${isRecording
                      ? 'bg-red-600 text-white border-red-700 hover:bg-red-700'
                      : 'bg-indigo-600 text-white border-indigo-700 hover:bg-indigo-700'
                      }`}
                  >
                    {isRecording ? 'Stop' : 'Record'}
                  </button>
                  <div className="text-[11px] text-gray-500">{voiceStatus}</div>
                </div>

                {partialTranscript ? (
                  <div className="mt-2 text-[11px] text-gray-400 bg-[#0f1419] border border-gray-800 rounded-lg px-2 py-1">
                    {partialTranscript}
                  </div>
                ) : null}

                {transcriptDraft ? (
                  <div className="mt-2">
                    <div className="text-[11px] text-gray-400 bg-[#0f1419] border border-gray-800 rounded-lg px-2 py-1">
                      {transcriptDraft}
                    </div>
                    <button
                      type="button"
                      onClick={handleInsertTranscript}
                      className="w-full mt-2 px-3 py-2 text-sm rounded-xl bg-[#0f1419] border border-gray-800 text-gray-300 hover:bg-gray-800"
                    >
                      Insert Transcript
                    </button>
                  </div>
                ) : null}
              </div>
            )}

            <div className="flex items-center justify-between mt-2">
              <div className="text-[11px] text-gray-500">
                {captureChartImage ? 'Live capture available' : 'Live capture unavailable in panel'}
              </div>
              <button
                type="button"
                onClick={handleSend}
                disabled={isAsking}
                className="px-3 py-1.5 text-[12px] rounded bg-accent-green text-black font-semibold hover:bg-emerald-400 disabled:opacity-60 disabled:cursor-not-allowed"
              >
                {isAsking ? 'Asking…' : 'Send'}
              </button>
            </div>
          </div>
        </div>
      </CollapsiblePanel>
    </div >
  );
};

export default AiInsightsPanel;
