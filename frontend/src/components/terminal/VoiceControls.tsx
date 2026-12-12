'use client';

import React, { useId } from 'react';
import {
  AlertCircle,
  Hand,
  Loader2,
  Mic,
  MicOff,
  PhoneOff,
  Volume2,
} from 'lucide-react';

export type VoiceUiState = 'idle' | 'connecting' | 'listening' | 'processing' | 'speaking' | 'error';
export type VoiceOption = 'Aoede' | 'Kore' | 'Puck' | 'Charon' | 'Fenrir' | 'Zephyr';

export interface VoiceControlsProps {
  state: VoiceUiState;
  isConnected: boolean;
  isMuted: boolean;
  inputLevel: number; // 0..1
  outputLevel: number; // 0..1
  selectedVoice: VoiceOption;
  availableVoices: VoiceOption[];
  liveInputTranscript: string;
  liveOutputTranscript: string;
  error: string | null;
  startDisabled?: boolean;
  onStart: () => void;
  onStop: () => void;
  onToggleMute: () => void;
  onInterrupt: () => void;
  onSelectVoice: (voice: VoiceOption) => void;
}

const BAR_WEIGHTS = [0.42, 0.68, 0.88, 1, 0.88, 0.68, 0.42] as const;

function clampLevel(level: number): number {
  if (!Number.isFinite(level)) return 0;
  return Math.max(0, Math.min(1, level));
}

function getStatusBadge(state: VoiceUiState, isConnected: boolean, isMuted: boolean) {
  if (state === 'error') {
    return {
      label: 'Error de voz',
      dotClass: 'bg-[#ff768c]',
      pillClass: 'border-[#ff768c]/35 bg-[#ff768c]/12 text-[#ffd5dc]',
    };
  }
  if (state === 'connecting') {
    return {
      label: 'Conectando…',
      dotClass: 'bg-[#b8a0ff] animate-pulse',
      pillClass: 'border-[#b8a0ff]/35 bg-[#b8a0ff]/12 text-[#c2afff]',
    };
  }
  if (state === 'speaking') {
    return {
      label: 'Hablando',
      dotClass: 'bg-[#b8a0ff] animate-pulse',
      pillClass: 'border-[#b8a0ff]/40 bg-[#b8a0ff]/15 text-[#c2afff]',
    };
  }
  if (state === 'processing') {
    return {
      label: 'Procesando',
      dotClass: 'bg-[#c2afff] animate-pulse',
      pillClass: 'border-[#b8a0ff]/30 bg-[#b8a0ff]/10 text-[#c2afff]',
    };
  }
  if (isConnected && isMuted) {
    return {
      label: 'Silenciado',
      dotClass: 'bg-[#9baac1]',
      pillClass: 'border-white/15 bg-white/[0.06] text-[#9baac1]',
    };
  }
  if (state === 'listening') {
    return {
      label: 'Escuchando',
      dotClass: 'bg-[#42dfb1] animate-pulse',
      pillClass: 'border-[#42dfb1]/35 bg-[#42dfb1]/12 text-[#42dfb1]',
    };
  }
  return {
    label: 'Listo para voz',
    dotClass: 'bg-[#9baac1]/70',
    pillClass: 'border-white/10 bg-white/[0.05] text-[#9baac1]',
  };
}

export function VoiceControls({
  state,
  isConnected,
  isMuted,
  inputLevel,
  outputLevel,
  selectedVoice,
  availableVoices,
  liveInputTranscript,
  liveOutputTranscript,
  error,
  startDisabled,
  onStart,
  onStop,
  onToggleMute,
  onInterrupt,
  onSelectVoice,
}: VoiceControlsProps) {
  const voiceSelectId = useId();
  const isSessionActive = isConnected || state === 'connecting';
  const showStartButton = !isSessionActive;
  const badge = getStatusBadge(state, isConnected, isMuted);

  const activeLevel =
    state === 'speaking'
      ? clampLevel(outputLevel)
      : state === 'listening' && !isMuted
        ? clampLevel(inputLevel)
        : 0;

  const isListeningPulse = isConnected && state === 'listening' && !isMuted;
  const isVioletPulse =
    state === 'connecting' || state === 'processing' || state === 'speaking';

  const hasLiveTranscript =
    liveInputTranscript.trim().length > 0 || liveOutputTranscript.trim().length > 0;

  const hasError = Boolean(error) || state === 'error';
  const errorText = error?.trim() || 'No se pudo conectar la sesión de voz.';
  const mentionsTextFallback = errorText.toLowerCase().includes('chat de texto');

  return (
    <section
      aria-label="Controles de voz"
      className="rounded-[12px] border border-white/10 bg-white/[0.04] p-2.5 space-y-2.5"
    >
      {/* Top row: status badge + voice selector */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <span
          role="status"
          aria-live="polite"
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11.5px] font-medium tracking-tight ${badge.pillClass}`}
        >
          <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${badge.dotClass}`} />
          <span>{badge.label}</span>
        </span>

        <div className="flex items-center gap-1.5">
          <label
            htmlFor={voiceSelectId}
            className="text-[11.5px] text-[#9baac1] select-none"
          >
            Voz
          </label>
          <select
            id={voiceSelectId}
            value={selectedVoice}
            disabled={isSessionActive}
            onChange={(e) => onSelectVoice(e.target.value as VoiceOption)}
            className="macos-inset px-2 py-1 text-[12px] text-white/90 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            {availableVoices.map((voice) => (
              <option key={voice} value={voice} className="bg-[#0e1322] text-white">
                {voice}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Main action / active visualizer row */}
      {showStartButton ? (
        <button
          type="button"
          disabled={startDisabled}
          onClick={onStart}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-[10px] bg-[#b8a0ff] text-[#140d31] font-semibold text-[13px] hover:brightness-105 active:scale-[0.98] transition cursor-pointer shadow-[0_6px_18px_-6px_rgba(184,160,255,0.55)]"
        >
          <Mic className="w-4 h-4 shrink-0" />
          <span>Hablar con Wiel</span>
        </button>
      ) : (
        <div className="space-y-2">
          <div className="flex items-center gap-2.5 px-2.5 py-2 rounded-[10px] macos-inset">
            {/* Pulsing active orb */}
            <div className="relative flex items-center justify-center w-8 h-8 shrink-0">
              {(isListeningPulse || isVioletPulse) && (
                <span
                  aria-hidden="true"
                  className={`absolute inset-0 rounded-full animate-ping opacity-30 ${
                    isListeningPulse ? 'bg-[#42dfb1]' : 'bg-[#b8a0ff]'
                  }`}
                />
              )}
              <span
                className={`relative flex items-center justify-center w-8 h-8 rounded-full border transition ${
                  isListeningPulse
                    ? 'bg-[#42dfb1]/20 border-[#42dfb1]/50 text-[#42dfb1]'
                    : isVioletPulse
                      ? 'bg-[#b8a0ff]/20 border-[#b8a0ff]/50 text-[#c2afff]'
                      : 'bg-white/[0.06] border-white/15 text-[#9baac1]'
                }`}
              >
                {state === 'connecting' ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : state === 'speaking' ? (
                  <Volume2 className="w-4 h-4" />
                ) : isMuted ? (
                  <MicOff className="w-4 h-4" />
                ) : (
                  <Mic className="w-4 h-4" />
                )}
              </span>
            </div>

            {/* 7-bar voice activity visualizer */}
            <div
              aria-hidden="true"
              className="flex-1 flex items-center justify-center gap-1 h-6"
            >
              {BAR_WEIGHTS.map((weight, idx) => {
                const heightPx =
                  state === 'processing' || state === 'connecting'
                    ? Math.round(5 + weight * 4)
                    : Math.round(4 + activeLevel * weight * 18);

                const barColor =
                  state === 'speaking'
                    ? 'bg-[#b8a0ff]'
                    : isListeningPulse
                      ? 'bg-[#42dfb1]'
                      : 'bg-white/25';

                return (
                  <span
                    key={idx}
                    style={{ height: `${heightPx}px` }}
                    className={`w-[3px] rounded-full transition-[height,background-color] duration-75 ${barColor} ${
                      state === 'processing' || state === 'connecting' ? 'animate-pulse' : ''
                    }`}
                  />
                );
              })}
            </div>
          </div>

          {/* Active session controls */}
          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              type="button"
              onClick={onToggleMute}
              disabled={state === 'connecting'}
              aria-pressed={isMuted}
              className={`macos-btn flex-1 min-w-[105px] inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 text-[12px] font-medium cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
                isMuted ? 'border-[#b8a0ff]/40 text-[#c2afff]' : ''
              }`}
            >
              {isMuted ? (
                <>
                  <Mic className="w-3.5 h-3.5 shrink-0" />
                  <span>Activar mic</span>
                </>
              ) : (
                <>
                  <MicOff className="w-3.5 h-3.5 shrink-0" />
                  <span>Silenciar</span>
                </>
              )}
            </button>

            {state === 'speaking' && (
              <button
                type="button"
                onClick={onInterrupt}
                className="macos-btn inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 text-[12px] font-medium text-[#c2afff] border-[#b8a0ff]/35 cursor-pointer"
              >
                <Hand className="w-3.5 h-3.5 shrink-0" />
                <span>Interrumpir</span>
              </button>
            )}

            <button
              type="button"
              onClick={onStop}
              className="macos-btn inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 text-[12px] font-medium text-[#ffd5dc] border-[#ff768c]/30 hover:border-[#ff768c]/50 hover:bg-[#ff768c]/15 cursor-pointer"
            >
              <PhoneOff className="w-3.5 h-3.5 shrink-0" />
              <span>Finalizar</span>
            </button>
          </div>
        </div>
      )}

      {/* Live transcript preview */}
      {hasLiveTranscript && (
        <div
          aria-live="polite"
          className="rounded-[9px] border border-white/10 bg-[#0c0f1a]/55 px-2.5 py-1.5 text-[12px] leading-[1.4] space-y-1 max-h-[76px] overflow-y-auto"
        >
          {liveInputTranscript.trim().length > 0 && (
            <p className="m-0 text-white/85 break-words">
              <span className="text-[#42dfb1] font-medium mr-1">Vos:</span>
              <span>{liveInputTranscript}</span>
            </p>
          )}
          {liveOutputTranscript.trim().length > 0 && (
            <p className="m-0 text-white/90 break-words">
              <span className="text-[#c2afff] font-medium mr-1">Wiel:</span>
              <span>{liveOutputTranscript}</span>
            </p>
          )}
        </div>
      )}

      {/* Error banner */}
      {hasError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-[9px] border border-[#ff768c]/35 bg-[#ff768c]/10 px-2.5 py-2 text-[12px] leading-[1.4] text-[#ffd5dc]"
        >
          <AlertCircle className="w-3.5 h-3.5 text-[#ff768c] shrink-0 mt-0.5" />
          <div className="min-w-0 space-y-0.5">
            <p className="m-0 break-words">{errorText}</p>
            {!mentionsTextFallback && (
              <p className="m-0 text-[11.5px] text-[#9baac1]">
                El chat de texto sigue disponible.
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
