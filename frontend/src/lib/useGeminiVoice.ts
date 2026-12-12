'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { getBackendWsUrl, type VoiceName, type VoiceState } from './aiClient';

export interface UseGeminiVoiceOptions {
  sessionId: string;
  userId: string;
  selectedSymbol?: string | null;
  portfolioAuthorized?: boolean;
  voice?: VoiceName;
  getChatHistory: () => { role: 'user' | 'assistant'; content: string }[];
  onUserTranscript?: (text: string, final: boolean) => void;
  onAssistantTranscript?: (text: string, final: boolean) => void;
  onToolCall?: (name: string) => void;
  onFallbackNotice?: (msg: string) => void;
}

export interface UseGeminiVoiceReturn {
  state: VoiceState;
  isConnected: boolean;
  isMuted: boolean;
  inputLevel: number;
  outputLevel: number;
  liveInputTranscript: string;
  liveOutputTranscript: string;
  error: string | null;
  startVoice: () => Promise<void>;
  stopVoice: () => void;
  toggleMute: () => void;
  interruptAssistant: () => void;
}

const TARGET_INPUT_SAMPLE_RATE = 16000;
const OUTPUT_SAMPLE_RATE_DEFAULT = 24000;
const CHUNK_DURATION_MS = 100;
const CHUNK_SAMPLE_COUNT = (TARGET_INPUT_SAMPLE_RATE * CHUNK_DURATION_MS) / 1000; // 1600 samples
const VAD_RMS_THRESHOLD = 0.025;
const BARGE_IN_DEBOUNCE_MS = 180;
const MAX_RECONNECT_ATTEMPTS = 2;

function resampleLinear(input: Float32Array, fromRate: number, toRate: number): Float32Array {
  if (fromRate === toRate || input.length === 0) {
    return input;
  }
  const ratio = fromRate / toRate;
  const outputLength = Math.max(1, Math.floor(input.length / ratio));
  const output = new Float32Array(outputLength);
  for (let i = 0; i < outputLength; i++) {
    const srcIndex = i * ratio;
    const idx0 = Math.floor(srcIndex);
    const idx1 = Math.min(idx0 + 1, input.length - 1);
    const frac = srcIndex - idx0;
    output[i] = input[idx0] * (1 - frac) + input[idx1] * frac;
  }
  return output;
}

function encodePcm16LeBase64(samples: Int16Array): string {
  const bytes = new Uint8Array(samples.length * 2);
  const view = new DataView(bytes.buffer);
  for (let i = 0; i < samples.length; i++) {
    view.setInt16(i * 2, samples[i], true);
  }
  let binary = '';
  const stride = 0x8000;
  for (let i = 0; i < bytes.length; i += stride) {
    binary += String.fromCharCode(...bytes.subarray(i, i + stride));
  }
  return btoa(binary);
}

function decodePcm16LeBase64(base64: string): Float32Array<ArrayBuffer> {
  const binary = atob(base64);
  const byteLength = binary.length;
  const sampleCount = Math.floor(byteLength / 2);
  const bytes = new Uint8Array(sampleCount * 2);
  for (let i = 0; i < sampleCount * 2; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const view = new DataView(bytes.buffer);
  const float32 = new Float32Array(new ArrayBuffer(sampleCount * 4));
  for (let i = 0; i < sampleCount; i++) {
    float32[i] = view.getInt16(i * 2, true) / 32768;
  }
  return float32;
}

function computeRms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sumSq = 0;
  for (let i = 0; i < samples.length; i++) {
    const v = samples[i];
    sumSq += v * v;
  }
  return Math.sqrt(sumSq / samples.length);
}

function parseSampleRateFromMime(mimeType: unknown): number {
  if (typeof mimeType !== 'string') return OUTPUT_SAMPLE_RATE_DEFAULT;
  const match = /rate=(\d+)/i.exec(mimeType);
  if (!match) return OUTPUT_SAMPLE_RATE_DEFAULT;
  const parsed = Number.parseInt(match[1], 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : OUTPUT_SAMPLE_RATE_DEFAULT;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function describeMicError(err: unknown): string {
  if (err instanceof DOMException) {
    switch (err.name) {
      case 'NotAllowedError':
      case 'PermissionDeniedError':
        return 'Permiso de micrófono denegado. Habilitalo en tu navegador para usar la voz.';
      case 'NotFoundError':
      case 'DevicesNotFoundError':
        return 'No se detectó ningún micrófono conectado.';
      case 'NotReadableError':
      case 'TrackStartError':
        return 'El micrófono está siendo usado por otra aplicación.';
      default:
        return err.message || 'No se pudo acceder al micrófono.';
    }
  }
  if (err instanceof Error) {
    return err.message;
  }
  return 'No se pudo inicializar el micrófono.';
}

export function useGeminiVoice(options: UseGeminiVoiceOptions): UseGeminiVoiceReturn {
  const [state, setState] = useState<VoiceState>('idle');
  const [isConnected, setIsConnected] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [inputLevel, setInputLevel] = useState(0);
  const [outputLevel, setOutputLevel] = useState(0);
  const [liveInputTranscript, setLiveInputTranscript] = useState('');
  const [liveOutputTranscript, setLiveOutputTranscript] = useState('');
  const [error, setError] = useState<string | null>(null);

  const optionsRef = useRef<UseGeminiVoiceOptions>(options);
  optionsRef.current = options;

  const stateRef = useRef<VoiceState>('idle');
  const isConnectedRef = useRef(false);
  const isMutedRef = useRef(false);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const micSourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const silentGainRef = useRef<GainNode | null>(null);
  const playbackGainRef = useRef<GainNode | null>(null);
  const outputAnalyserRef = useRef<AnalyserNode | null>(null);
  const outputMeterRafRef = useRef<number | null>(null);
  const outputTimeDataRef = useRef<Float32Array<ArrayBuffer> | null>(null);

  const activeSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const nextPlayTimeRef = useRef<number>(0);
  const pcmQueueRef = useRef<number[]>([]);

  const vadSpeechStartRef = useRef<number | null>(null);
  const reconnectAttemptsRef = useRef<number>(0);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const attemptRef = useRef(0);
  const handshakeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const manualStopRef = useRef<boolean>(false);
  const permissionDeniedRef = useRef<boolean>(false);
  const unmountedRef = useRef<boolean>(false);

  const updateState = useCallback((next: VoiceState) => {
    stateRef.current = next;
    if (!unmountedRef.current) {
      setState(next);
    }
  }, []);

  const stopOutputMeter = useCallback(() => {
    if (outputMeterRafRef.current !== null) {
      cancelAnimationFrame(outputMeterRafRef.current);
      outputMeterRafRef.current = null;
    }
    if (!unmountedRef.current) {
      setOutputLevel(0);
    }
  }, []);

  const startOutputMeter = useCallback(() => {
    if (outputMeterRafRef.current !== null) return;

    const tick = () => {
      if (unmountedRef.current || activeSourcesRef.current.size === 0) {
        outputMeterRafRef.current = null;
        if (!unmountedRef.current) {
          setOutputLevel(0);
        }
        return;
      }

      const analyser = outputAnalyserRef.current;
      if (analyser) {
        if (!outputTimeDataRef.current || outputTimeDataRef.current.length !== analyser.fftSize) {
          outputTimeDataRef.current = new Float32Array(new ArrayBuffer(analyser.fftSize * 4));
        }
        analyser.getFloatTimeDomainData(outputTimeDataRef.current);
        const rms = computeRms(outputTimeDataRef.current);
        const normalized = Math.min(1, rms * 4.5);
        setOutputLevel(normalized);
      }

      outputMeterRafRef.current = requestAnimationFrame(tick);
    };

    outputMeterRafRef.current = requestAnimationFrame(tick);
  }, []);

  const clearPlaybackQueue = useCallback(() => {
    for (const source of activeSourcesRef.current) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // Source may already be stopped
      }
      try {
        source.disconnect();
      } catch {
        // Already disconnected
      }
    }
    activeSourcesRef.current.clear();
    nextPlayTimeRef.current = 0;
    stopOutputMeter();
  }, [stopOutputMeter]);

  const interruptAssistant = useCallback(() => {
    clearPlaybackQueue();
    vadSpeechStartRef.current = null;
    if (!unmountedRef.current) {
      setLiveOutputTranscript('');
    }
    if (isConnectedRef.current && stateRef.current === 'speaking') {
      updateState('listening');
    }

    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify({ type: 'activity_start' }));
      } catch {
        // Ignore send errors on closing socket
      }
    }
  }, [clearPlaybackQueue, updateState]);

  const teardownAudio = useCallback(() => {
    clearPlaybackQueue();
    pcmQueueRef.current = [];
    vadSpeechStartRef.current = null;

    if (processorRef.current) {
      processorRef.current.onaudioprocess = null;
      try {
        processorRef.current.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      processorRef.current = null;
    }

    if (micSourceRef.current) {
      try {
        micSourceRef.current.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      micSourceRef.current = null;
    }

    if (silentGainRef.current) {
      try {
        silentGainRef.current.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      silentGainRef.current = null;
    }

    if (playbackGainRef.current) {
      try {
        playbackGainRef.current.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      playbackGainRef.current = null;
    }

    if (outputAnalyserRef.current) {
      try {
        outputAnalyserRef.current.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      outputAnalyserRef.current = null;
    }

    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors
        }
      }
      mediaStreamRef.current = null;
    }

    if (audioCtxRef.current) {
      const ctx = audioCtxRef.current;
      audioCtxRef.current = null;
      ctx.close().catch(() => {});
    }

    if (!unmountedRef.current) {
      setInputLevel(0);
      setOutputLevel(0);
    }
  }, [clearPlaybackQueue]);

  const clearHandshakeTimer = useCallback(() => {
    if (handshakeTimerRef.current !== null) {
      clearTimeout(handshakeTimerRef.current);
      handshakeTimerRef.current = null;
    }
  }, []);

  const closeWebSocket = useCallback((code = 1000, reason = 'client_closed') => {
    clearHandshakeTimer();
    pcmQueueRef.current = [];
    if (reconnectTimerRef.current !== null) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onerror = null;
      ws.onclose = null;
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
        try {
          ws.close(code, reason);
        } catch {
          // Ignore close errors
        }
      }
    }
    isConnectedRef.current = false;
    if (!unmountedRef.current) {
      setIsConnected(false);
    }
  }, [clearHandshakeTimer]);

  const stopVoice = useCallback(() => {
    attemptRef.current++;
    manualStopRef.current = true;
    reconnectAttemptsRef.current = 0;
    closeWebSocket(1000, 'user_stopped');
    teardownAudio();
    if (!unmountedRef.current) {
      setLiveInputTranscript('');
      setLiveOutputTranscript('');
      setError(null);
      updateState('idle');
    }
  }, [closeWebSocket, teardownAudio, updateState]);

  const enqueueAudioOutput = useCallback(
    (base64Data: string, mimeType?: unknown) => {
      const audioCtx = audioCtxRef.current;
      const playbackGain = playbackGainRef.current;
      if (!audioCtx || !playbackGain || !base64Data) return;

      if (audioCtx.state === 'suspended') {
        audioCtx.resume().catch(() => {});
      }

      let floatSamples: Float32Array<ArrayBuffer>;
      try {
        floatSamples = decodePcm16LeBase64(base64Data);
      } catch {
        return;
      }

      if (floatSamples.length === 0) return;

      const sampleRate = parseSampleRateFromMime(mimeType);
      const buffer = audioCtx.createBuffer(1, floatSamples.length, sampleRate);
      buffer.copyToChannel(floatSamples, 0);

      const now = audioCtx.currentTime;
      if (nextPlayTimeRef.current < now) {
        nextPlayTimeRef.current = now + 0.02;
      }

      const source = audioCtx.createBufferSource();
      source.buffer = buffer;
      source.connect(playbackGain);
      activeSourcesRef.current.add(source);

      source.onended = () => {
        activeSourcesRef.current.delete(source);
        try {
          source.disconnect();
        } catch {
          // Ignore
        }
        if (activeSourcesRef.current.size === 0) {
          stopOutputMeter();
          if (stateRef.current === 'speaking' && isConnectedRef.current) {
            updateState('listening');
          }
        }
      };

      source.start(nextPlayTimeRef.current);
      nextPlayTimeRef.current += buffer.duration;

      updateState('speaking');
      startOutputMeter();
    },
    [startOutputMeter, stopOutputMeter, updateState]
  );

  const handleServerMessage = useCallback(
    (parsed: Record<string, unknown>) => {
      const type = typeof parsed.type === 'string' ? parsed.type : '';
      const opts = optionsRef.current;

      switch (type) {
        case 'audio': {
          const data = typeof parsed.data === 'string' ? parsed.data : '';
          if (data) {
            enqueueAudioOutput(data, parsed.mimeType ?? parsed.mime_type);
          }
          break;
        }
        case 'interrupted': {
          clearPlaybackQueue();
          if (!unmountedRef.current) {
            setLiveOutputTranscript('');
          }
          if (isConnectedRef.current) {
            updateState('listening');
          }
          break;
        }
        case 'user_transcript':
        case 'input_transcript': {
          const text =
            typeof parsed.text === 'string'
              ? parsed.text
              : typeof parsed.transcript === 'string'
                ? parsed.transcript
                : '';
          const isFinal = Boolean(parsed.final ?? parsed.is_final);
          if (!unmountedRef.current) {
            setLiveInputTranscript(isFinal ? '' : text);
          }
          if (text) {
            opts.onUserTranscript?.(text, isFinal);
          }
          break;
        }
        case 'assistant_transcript':
        case 'output_transcript':
        case 'model_transcript': {
          const text =
            typeof parsed.text === 'string'
              ? parsed.text
              : typeof parsed.transcript === 'string'
                ? parsed.transcript
                : '';
          const isFinal = Boolean(parsed.final ?? parsed.is_final);
          if (!unmountedRef.current) {
            setLiveOutputTranscript(isFinal ? '' : text);
          }
          if (text) {
            opts.onAssistantTranscript?.(text, isFinal);
          }
          break;
        }
        case 'transcript': {
          const text =
            typeof parsed.text === 'string'
              ? parsed.text
              : typeof parsed.transcript === 'string'
                ? parsed.transcript
                : '';
          const role = parsed.role === 'user' ? 'user' : 'assistant';
          const isFinal = Boolean(parsed.final ?? parsed.is_final);
          if (role === 'user') {
            if (!unmountedRef.current) {
              setLiveInputTranscript(isFinal ? '' : text);
            }
            if (text) opts.onUserTranscript?.(text, isFinal);
          } else {
            if (!unmountedRef.current) {
              setLiveOutputTranscript(isFinal ? '' : text);
            }
            if (text) opts.onAssistantTranscript?.(text, isFinal);
          }
          break;
        }
        case 'tool_call': {
          const name =
            typeof parsed.name === 'string'
              ? parsed.name
              : typeof parsed.tool === 'string'
                ? parsed.tool
                : 'tool';
          if (activeSourcesRef.current.size === 0 && isConnectedRef.current) {
            updateState('processing');
          }
          opts.onToolCall?.(name);
          break;
        }
        case 'turn_complete': {
          // Los mensajes definitivos reemplazan las dos burbujas en vivo.
          setLiveInputTranscript('');
          setLiveOutputTranscript('');
          if (typeof parsed.input_transcript === 'string') opts.onUserTranscript?.(parsed.input_transcript, true);
          if (typeof parsed.output_transcript === 'string') opts.onAssistantTranscript?.(parsed.output_transcript, true);
          if (activeSourcesRef.current.size === 0 && isConnectedRef.current) {
            updateState('listening');
          }
          break;
        }
        case 'fallback':
        case 'notice': {
          const msg =
            typeof parsed.message === 'string'
              ? parsed.message
              : typeof parsed.detail === 'string'
                ? parsed.detail
                : 'La sesión de voz cambió a modo de respaldo.';
          opts.onFallbackNotice?.(msg);
          break;
        }
        case 'error': {
          const detail =
            typeof parsed.detail === 'string'
              ? parsed.detail
              : typeof parsed.message === 'string'
                ? parsed.message
                : 'Error en la sesión de voz.';
          if (!unmountedRef.current) {
            setError(detail);
          }
          if (parsed.fallback === true) {
            opts.onFallbackNotice?.(detail);
          } else {
            updateState('error');
          }
          break;
        }
        default:
          break;
      }
    },
    [clearPlaybackQueue, enqueueAudioOutput, updateState]
  );

  const openWebSocket = useCallback(() => {
    if (manualStopRef.current || permissionDeniedRef.current || unmountedRef.current) {
      return;
    }

    closeWebSocket(1000, 'reconnecting');
    updateState('connecting');

    const opts = optionsRef.current;
    const baseUrl = getBackendWsUrl();
    const params = new URLSearchParams({
      session_id: opts.sessionId,
      user_id: opts.userId,
      voice: opts.voice ?? 'Aoede',
      portfolio_authorized: String(Boolean(opts.portfolioAuthorized)),
    });
    if (opts.selectedSymbol) {
      params.set('selected_symbol', opts.selectedSymbol);
    }

    const ws = new WebSocket(`${baseUrl}?${params.toString()}`);
    wsRef.current = ws;

    const attempt = attemptRef.current;
    const current = () => wsRef.current === ws && attempt === attemptRef.current &&
      opts.sessionId === optionsRef.current.sessionId && !manualStopRef.current && !unmountedRef.current;
    let phase: 'ready' | 'history' | 'active' = 'ready';

    const failHandshake = (detail: string) => {
      if (!current()) return;
      closeWebSocket(1000, 'handshake_failed');
      teardownAudio();
      setError(detail);
      updateState('error');
    };

    handshakeTimerRef.current = setTimeout(() => {
      failHandshake('Se agotó el tiempo de conexión de voz. Volvé a intentar.');
    }, 30000);

    // El servidor toma la configuración de la URL. Hasta recibir los
    // acuses de esta conexión no se encola ni se envía ningún fragmento.
    ws.onmessage = (event: MessageEvent<unknown>) => {
      if (!current() || typeof event.data !== 'string') return;
      let message: unknown;
      try {
        message = JSON.parse(event.data);
      } catch {
        return;
      }
      if (!isRecord(message)) return;
      if (phase === 'active') {
        handleServerMessage(message);
        return;
      }
      if (message.type === 'error') {
        const detail = message.detail ?? message.message;
        failHandshake(typeof detail === 'string' ? detail : 'No se pudo iniciar la sesión de voz.');
        return;
      }
      if (phase === 'ready' && message.type === 'ready') {
        const history = optionsRef.current.getChatHistory();
        if (history.length) {
          phase = 'history';
          clearHandshakeTimer();
          handshakeTimerRef.current = setTimeout(() => {
            failHandshake('No se pudo recuperar el contexto de voz a tiempo. Volvé a intentar.');
          }, 16000);
          try {
            ws.send(JSON.stringify({ type: 'history', history }));
          } catch {
            failHandshake('No se pudo enviar el contexto del chat.');
          }
          return;
        }
      } else if (phase !== 'history' || message.type !== 'history_ready') {
        return;
      }
      clearHandshakeTimer();
      phase = 'active';
      reconnectAttemptsRef.current = 0;
      isConnectedRef.current = true;
      setIsConnected(true);
      setError(null);
      updateState('listening');
    };

    ws.onerror = () => {
      // Errors are surfaced through onclose with backoff or terminal state
    };

    ws.onclose = (event: CloseEvent) => {
      if (!current()) return;
      clearHandshakeTimer();
      pcmQueueRef.current = [];
      wsRef.current = null;
      isConnectedRef.current = false;
      if (!unmountedRef.current) {
        setIsConnected(false);
      }
      clearPlaybackQueue();

      if (manualStopRef.current || permissionDeniedRef.current || unmountedRef.current) {
        return;
      }

      const isNonRetryable =
        event.code === 1000 ||
        event.code === 1008 ||
        (event.code >= 4000 && event.code < 5000);

      if (!isNonRetryable && reconnectAttemptsRef.current < MAX_RECONNECT_ATTEMPTS) {
        reconnectAttemptsRef.current += 1;
        const backoffMs = 1000 * Math.pow(2, reconnectAttemptsRef.current - 1);
        updateState('connecting');
        reconnectTimerRef.current = setTimeout(() => {
          if (attempt !== attemptRef.current || opts.sessionId !== optionsRef.current.sessionId) return;
          reconnectTimerRef.current = null;
          openWebSocket();
        }, backoffMs);
        return;
      }

      teardownAudio();
      if (!unmountedRef.current) {
        if (event.code === 1000) {
          updateState('idle');
        } else {
          setError(event.reason || 'Se perdió la conexión de voz con el servidor.');
          updateState('error');
        }
      }
    };
  }, [clearHandshakeTimer, clearPlaybackQueue, closeWebSocket, handleServerMessage, teardownAudio, updateState]);

  const startVoice = useCallback(async () => {
    if (
      stateRef.current === 'connecting' ||
      stateRef.current === 'listening' ||
      stateRef.current === 'speaking' ||
      stateRef.current === 'processing'
    ) {
      return;
    }

    const attempt = ++attemptRef.current;
    const sessionId = optionsRef.current.sessionId;
    const cancelled = () => attempt !== attemptRef.current || sessionId !== optionsRef.current.sessionId ||
      manualStopRef.current || unmountedRef.current;
    manualStopRef.current = false;
    permissionDeniedRef.current = false;
    reconnectAttemptsRef.current = 0;
    setError(null);
    setLiveInputTranscript('');
    setLiveOutputTranscript('');
    updateState('connecting');

    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      permissionDeniedRef.current = true;
      setError('Tu navegador no soporta captura de audio por micrófono.');
      updateState('error');
      return;
    }

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err) {
      if (cancelled()) return;
      permissionDeniedRef.current = true;
      setError(describeMicError(err));
      updateState('error');
      return;
    }

    if (cancelled()) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      return;
    }

    mediaStreamRef.current = stream;

    try {
      const AudioContextCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const audioCtx = new AudioContextCtor();
      audioCtxRef.current = audioCtx;
      if (audioCtx.state === 'suspended') {
        await audioCtx.resume();
        if (cancelled()) return;
      }

      const playbackGain = audioCtx.createGain();
      playbackGain.gain.value = 1;
      const outputAnalyser = audioCtx.createAnalyser();
      outputAnalyser.fftSize = 512;
      playbackGain.connect(outputAnalyser);
      outputAnalyser.connect(audioCtx.destination);
      playbackGainRef.current = playbackGain;
      outputAnalyserRef.current = outputAnalyser;

      const micSource = audioCtx.createMediaStreamSource(stream);
      const processor = audioCtx.createScriptProcessor(4096, 1, 1);
      const silentGain = audioCtx.createGain();
      silentGain.gain.value = 0;

      micSourceRef.current = micSource;
      processorRef.current = processor;
      silentGainRef.current = silentGain;

      processor.onaudioprocess = (event: AudioProcessingEvent) => {
        if (cancelled() || !isConnectedRef.current) return;

        const inputData = event.inputBuffer.getChannelData(0);
        if (isMutedRef.current) {
          vadSpeechStartRef.current = null;
          setInputLevel(0);
          return;
        }

        const rms = computeRms(inputData);
        const level = Math.min(1, rms * 5);
        setInputLevel(level);

        if (stateRef.current === 'speaking') {
          if (rms >= VAD_RMS_THRESHOLD) {
            const nowMs = performance.now();
            if (vadSpeechStartRef.current === null) {
              vadSpeechStartRef.current = nowMs;
            } else if (nowMs - vadSpeechStartRef.current >= BARGE_IN_DEBOUNCE_MS) {
              interruptAssistant();
            }
          } else {
            vadSpeechStartRef.current = null;
          }
        } else {
          vadSpeechStartRef.current = null;
        }

        const ws = wsRef.current;
        if (!ws || ws.readyState !== WebSocket.OPEN) return;

        const resampled = resampleLinear(inputData, audioCtx.sampleRate, TARGET_INPUT_SAMPLE_RATE);
        const queue = pcmQueueRef.current;
        for (let i = 0; i < resampled.length; i++) {
          const clamped = Math.max(-1, Math.min(1, resampled[i]));
          const intSample = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
          queue.push(intSample);
        }

        while (queue.length >= CHUNK_SAMPLE_COUNT) {
          const slice = queue.splice(0, CHUNK_SAMPLE_COUNT);
          const chunk = new Int16Array(slice);
          const base64 = encodePcm16LeBase64(chunk);
          try {
            ws.send(
              JSON.stringify({
                type: 'audio',
                data: base64,
                mimeType: 'audio/pcm;rate=16000',
              })
            );
          } catch {
            break;
          }
        }
      };

      micSource.connect(processor);
      processor.connect(silentGain);
      silentGain.connect(audioCtx.destination);
      openWebSocket();
    } catch (err) {
      if (cancelled()) return;
      teardownAudio();
      setError(
        err instanceof Error ? err.message : 'No se pudo inicializar el procesador de audio.'
      );
      updateState('error');
      return;
    }
  }, [interruptAssistant, openWebSocket, teardownAudio, updateState]);

  const toggleMute = useCallback(() => {
    setIsMuted((prev) => {
      const next = !prev;
      isMutedRef.current = next;
      if (next) {
        vadSpeechStartRef.current = null;
        pcmQueueRef.current = [];
        setInputLevel(0);
      }
      return next;
    });
  }, []);

  useEffect(() => {
    stopVoice();
  }, [options.sessionId, stopVoice]);

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      attemptRef.current++;
      unmountedRef.current = true;
      manualStopRef.current = true;
      closeWebSocket(1000, 'component_unmounted');
      teardownAudio();
    };
  }, [closeWebSocket, teardownAudio]);

  return {
    state,
    isConnected,
    isMuted,
    inputLevel,
    outputLevel,
    liveInputTranscript,
    liveOutputTranscript,
    error,
    startVoice,
    stopVoice,
    toggleMute,
    interruptAssistant,
  };
}
