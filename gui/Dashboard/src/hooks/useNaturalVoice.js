/**
 * useNaturalVoice - xAI Realtime API Text-to-Speech Hook
 *
 * Sends text to xAI realtime API and plays back the natural voice audio response.
 * Waits for session.updated before speaking to avoid cold-start races.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getApiBaseUrl } from '../api/apiBase';

const toWsBaseUrl = (httpBaseUrl) => {
  const raw = String(httpBaseUrl || '').trim();
  if (!raw) return '';
  if (raw.startsWith('https://')) return `wss://${raw.slice('https://'.length)}`;
  if (raw.startsWith('http://')) return `ws://${raw.slice('http://'.length)}`;
  return raw;
};

const bytesFromBase64 = (b64) => {
  const binary = atob(String(b64 || ''));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
};

const pcm16BytesToFloat32 = (bytes) => {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const samples = new Float32Array(Math.floor(bytes.byteLength / 2));
  for (let i = 0; i < samples.length; i += 1) {
    const s = view.getInt16(i * 2, true);
    samples[i] = s / 0x8000;
  }
  return samples;
};

const tryParseJson = (raw) => {
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
};

const isAudioDeltaType = (type) => {
  const t = String(type || '').toLowerCase();
  return t.includes('audio') && !t.includes('transcript');
};

const extractAudioBase64 = (msg) => {
  if (!msg || typeof msg !== 'object') return null;
  const type = typeof msg.type === 'string' ? msg.type : '';
  if (typeof msg.audio === 'string') return { audio: msg.audio, type };
  if (typeof msg.delta === 'string' && isAudioDeltaType(type)) return { audio: msg.delta, type };
  return null;
};

const NaturalVoiceStatus = {
  idle: 'idle',
  connecting: 'connecting',
  ready: 'ready',
  speaking: 'speaking',
  error: 'error',
};

const SESSION_READY_TIMEOUT_MS = 2500;

const useNaturalVoice = ({ onError, voice = 'Ara', sampleRate = 24000 } = {}) => {
  const wsUrl = (() => {
    const base = toWsBaseUrl(getApiBaseUrl());
    return base ? `${base}/api/v1/ai/voice/ws` : '';
  })();

  const wsRef = useRef(null);
  const closingRef = useRef(false);
  const sessionReadyRef = useRef(false);
  const sessionReadyWaitersRef = useRef([]);
  const connectPromiseRef = useRef(null);
  const audioContextRef = useRef(null);
  const outputTimeRef = useRef(0);
  const outputSourcesRef = useRef([]);
  const pendingTextRef = useRef(null);

  const [status, setStatus] = useState(NaturalVoiceStatus.idle);
  const [isSpeaking, setIsSpeaking] = useState(false);

  const reportError = useCallback(
    (msg) => {
      if (onError) onError(String(msg || 'Natural voice error'));
      setStatus(NaturalVoiceStatus.error);
    },
    [onError]
  );

  const resolveSessionWaiters = useCallback((ok, err = null) => {
    const waiters = sessionReadyWaitersRef.current;
    sessionReadyWaitersRef.current = [];
    waiters.forEach(({ resolve, reject }) => {
      if (ok) resolve();
      else reject(err || new Error('Voice session not ready'));
    });
  }, []);

  const markSessionReady = useCallback(() => {
    sessionReadyRef.current = true;
    setStatus(NaturalVoiceStatus.ready);
    resolveSessionWaiters(true);
  }, [resolveSessionWaiters]);

  const waitForSessionReady = useCallback(() => {
    if (sessionReadyRef.current && wsRef.current?.readyState === WebSocket.OPEN) {
      return Promise.resolve();
    }
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        // Soft fallback: if session.updated never arrives, try speaking anyway.
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          sessionReadyRef.current = true;
          setStatus(NaturalVoiceStatus.ready);
          resolve();
        } else {
          reject(new Error('Voice session ready timeout'));
        }
      }, SESSION_READY_TIMEOUT_MS);

      sessionReadyWaitersRef.current.push({
        resolve: () => {
          clearTimeout(timer);
          resolve();
        },
        reject: (err) => {
          clearTimeout(timer);
          reject(err);
        },
      });
    });
  }, []);

  const stopPlayback = useCallback(() => {
    const sources = outputSourcesRef.current;
    outputSourcesRef.current = [];
    for (const source of sources) {
      try {
        source.stop();
      } catch {
        // ignore
      }
    }
    outputTimeRef.current = 0;
    setIsSpeaking(false);
    setStatus((prev) => (prev === NaturalVoiceStatus.speaking ? NaturalVoiceStatus.ready : prev));
  }, []);

  const ensureAudioContext = useCallback(() => {
    const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextCtor) throw new Error('AudioContext not available');
    let ctx = audioContextRef.current;
    if (!ctx) {
      ctx = new AudioContextCtor();
      audioContextRef.current = ctx;
    }
    if (ctx.state === 'suspended') {
      void ctx.resume();
    }
    return ctx;
  }, []);

  const schedulePcm16Audio = useCallback(
    (b64Audio) => {
      let ctx;
      try {
        ctx = ensureAudioContext();
      } catch (err) {
        reportError(err instanceof Error ? err.message : String(err));
        return;
      }

      let bytes;
      try {
        bytes = bytesFromBase64(b64Audio);
      } catch {
        return;
      }
      if (!bytes || bytes.byteLength < 2) return;

      const floatSamples = pcm16BytesToFloat32(bytes);
      const buffer = ctx.createBuffer(1, floatSamples.length, sampleRate);
      buffer.copyToChannel(floatSamples, 0);

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);

      const now = ctx.currentTime;
      const startAt = Math.max(now + 0.03, outputTimeRef.current || now);
      outputTimeRef.current = startAt + buffer.duration;

      outputSourcesRef.current.push(source);
      setIsSpeaking(true);
      setStatus(NaturalVoiceStatus.speaking);

      source.onended = () => {
        outputSourcesRef.current = outputSourcesRef.current.filter((s) => s !== source);
        if (outputSourcesRef.current.length === 0) {
          outputTimeRef.current = 0;
          setIsSpeaking(false);
          setStatus(NaturalVoiceStatus.ready);
        }
      };

      try {
        source.start(startAt);
      } catch {
        outputSourcesRef.current = outputSourcesRef.current.filter((s) => s !== source);
      }
    },
    [ensureAudioContext, reportError, sampleRate]
  );

  const disconnect = useCallback(() => {
    const ws = wsRef.current;
    wsRef.current = null;
    connectPromiseRef.current = null;
    sessionReadyRef.current = false;
    resolveSessionWaiters(false, new Error('Voice disconnected'));
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      try {
        closingRef.current = true;
        ws.close();
      } catch {
        // ignore
      }
    }

    const ctx = audioContextRef.current;
    audioContextRef.current = null;
    if (ctx) {
      try {
        void ctx.close();
      } catch {
        // ignore
      }
    }

    outputSourcesRef.current = [];
    outputTimeRef.current = 0;
    setIsSpeaking(false);
    setStatus(NaturalVoiceStatus.idle);
  }, [resolveSessionWaiters]);

  const sessionUpdateMessage = useMemo(
    () => ({
      type: 'session.update',
      session: {
        voice,
        instructions: 'Read the provided text naturally and expressively.',
        turn_detection: null,
        audio: {
          output: { format: { type: 'audio/pcm', rate: sampleRate } },
        },
      },
    }),
    [voice, sampleRate]
  );

  const sendSpeakRequest = useCallback((ws, text) => {
    const conversationItem = {
      type: 'conversation.item.create',
      item: {
        type: 'message',
        role: 'user',
        content: [{ type: 'input_text', text }],
      },
    };
    ws.send(JSON.stringify(conversationItem));

    const responseCreate = {
      type: 'response.create',
      response: {
        modalities: ['audio'],
        instructions: 'Read the user message aloud in a clear, natural voice. Do not add any commentary.',
      },
    };
    ws.send(JSON.stringify(responseCreate));
  }, []);

  const connect = useCallback(() => {
    if (!wsUrl) {
      const err = new Error('Voice WebSocket URL not configured');
      reportError(err.message);
      return Promise.reject(err);
    }

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN && sessionReadyRef.current) {
      try {
        wsRef.current.send(JSON.stringify(sessionUpdateMessage));
      } catch (err) {
        console.warn('Failed to update natural voice session:', err);
      }
      setStatus(NaturalVoiceStatus.ready);
      return Promise.resolve();
    }

    if (connectPromiseRef.current) {
      return connectPromiseRef.current;
    }

    setStatus(NaturalVoiceStatus.connecting);
    sessionReadyRef.current = false;

    connectPromiseRef.current = new Promise((resolve, reject) => {
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        try {
          ws.send(JSON.stringify(sessionUpdateMessage));
        } catch (err) {
          reportError('Failed to configure voice session');
          connectPromiseRef.current = null;
          reject(err);
        }
      };

      ws.onmessage = (event) => {
        const msg = tryParseJson(event.data);
        if (!msg) return;

        if (msg.type === 'error') {
          const detail =
            (typeof msg.detail === 'string' && msg.detail) ||
            (typeof msg.error?.message === 'string' && msg.error.message) ||
            'Voice error';
          reportError(detail);
          resolveSessionWaiters(false, new Error(detail));
          return;
        }

        if (msg.type === 'session.updated' || msg.type === 'session.created') {
          markSessionReady();
          if (pendingTextRef.current && ws.readyState === WebSocket.OPEN) {
            const text = pendingTextRef.current;
            pendingTextRef.current = null;
            sendSpeakRequest(ws, text);
          }
          connectPromiseRef.current = null;
          resolve();
          return;
        }

        if (msg.type === 'response.done' || msg.type === 'response.completed') {
          // Keep ready for next speak after audio finishes scheduling.
          return;
        }

        const audio = extractAudioBase64(msg);
        if (audio && typeof audio.audio === 'string' && audio.audio.trim()) {
          schedulePcm16Audio(audio.audio.trim());
        }
      };

      ws.onerror = () => {
        reportError('Voice connection error');
        connectPromiseRef.current = null;
        resolveSessionWaiters(false, new Error('WebSocket error'));
        reject(new Error('WebSocket error'));
      };

      ws.onclose = () => {
        const wasClosing = Boolean(closingRef.current);
        closingRef.current = false;
        connectPromiseRef.current = null;
        sessionReadyRef.current = false;
        if (wasClosing) {
          setStatus(NaturalVoiceStatus.idle);
          return;
        }
        setStatus((prev) => (prev === NaturalVoiceStatus.error ? prev : NaturalVoiceStatus.idle));
      };
    });

    return connectPromiseRef.current;
  }, [
    wsUrl,
    reportError,
    schedulePcm16Audio,
    sessionUpdateMessage,
    markSessionReady,
    resolveSessionWaiters,
    sendSpeakRequest,
  ]);

  // Keep session voice config in sync when already connected.
  useEffect(() => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      sessionReadyRef.current = false;
      try {
        ws.send(JSON.stringify(sessionUpdateMessage));
      } catch (err) {
        console.warn('Failed to update natural voice session:', err);
      }
    }
  }, [sessionUpdateMessage]);

  const speak = useCallback(
    async (text) => {
      const trimmed = String(text || '').trim();
      if (!trimmed) return;

      stopPlayback();

      try {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
          pendingTextRef.current = trimmed;
          await connect();
          await waitForSessionReady();
          if (pendingTextRef.current === trimmed) {
            pendingTextRef.current = null;
          }
        } else if (!sessionReadyRef.current) {
          await waitForSessionReady();
        }

        const ws = wsRef.current;
        if (!ws || ws.readyState !== WebSocket.OPEN) {
          reportError('Voice connection not available');
          return;
        }
        sendSpeakRequest(ws, trimmed);
      } catch (err) {
        pendingTextRef.current = null;
        reportError(err instanceof Error ? err.message : String(err));
      }
    },
    [connect, stopPlayback, waitForSessionReady, sendSpeakRequest, reportError]
  );

  useEffect(() => {
    return () => disconnect();
  }, [disconnect]);

  return {
    status,
    isSpeaking,
    speak,
    stop: stopPlayback,
    connect,
    disconnect,
    isReady: status === NaturalVoiceStatus.ready || status === NaturalVoiceStatus.speaking,
  };
};

export default useNaturalVoice;
