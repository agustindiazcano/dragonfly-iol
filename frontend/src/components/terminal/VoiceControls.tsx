'use client';

import React, { useId } from 'react';
import {
  AlertCircle,
  Hand,
  Mic,
  MicOff,
  PhoneOff,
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

  const hasError = Boolean(error) || state === 'error';
  const errorText = error?.trim() || 'No se pudo conectar la sesión de voz.';
  const mentionsTextFallback = errorText.toLowerCase().includes('chat de texto');

  return (
    <section
      aria-label="Controles de voz"
      className="space-y-1.5"
    >
      <div className="flex items-center gap-2">
        <span
          role="status"
          className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-full border text-xs whitespace-nowrap ${badge.pillClass}`}
        >
          <span className={`size-1.5 rounded-full ${badge.dotClass}`} />
          {badge.label}
        </span>
        {showStartButton ? (
          <>
            <label htmlFor={voiceSelectId} className="sr-only">Voz</label>
            <select
              id={voiceSelectId}
              value={selectedVoice}
              onChange={(e) => onSelectVoice(e.target.value as VoiceOption)}
              className="macos-inset flex-1 min-w-0 h-9 px-2 text-xs text-white/90 cursor-pointer"
            >
              {availableVoices.map((voice) => (
                <option key={voice} value={voice} className="bg-[#0e1322] text-white">{voice}</option>
              ))}
            </select>
            <button type="button" disabled={startDisabled} onClick={onStart}
              aria-label="Hablar con Wiel"
              className="flex items-center gap-1.5 h-9 px-3 rounded-[10px] bg-[#b8a0ff] text-[#140d31] font-semibold text-[13px] hover:brightness-105 disabled:opacity-50 cursor-pointer">
              <Mic className="size-4" /> Hablar
            </button>
          </>
        ) : (
          <>
            <div aria-hidden="true" className="flex flex-1 justify-center items-center gap-0.5 overflow-hidden">
              {BAR_WEIGHTS.map((weight, index) => (
                <span key={index}
                  className={`w-[3px] shrink-0 rounded-full transition-[height] ${state === 'speaking' ? 'bg-[#b8a0ff]' : 'bg-[#42dfb1]'}`}
                  style={{height: 3 + weight * activeLevel * 21}} />
              ))}
            </div>
            <button type="button" onClick={onToggleMute} disabled={state === 'connecting'}
              aria-pressed={isMuted} title={isMuted ? 'Activar micrófono' : 'Silenciar'}
              aria-label={isMuted ? 'Activar micrófono' : 'Silenciar'}
              className="macos-btn grid place-items-center size-9 shrink-0 cursor-pointer disabled:opacity-50">
              {isMuted ? <Mic className="size-4" /> : <MicOff className="size-4" />}
            </button>
            {state === 'speaking' && (
              <button type="button" onClick={onInterrupt} aria-label="Interrumpir" title="Interrumpir"
                className="macos-btn grid place-items-center size-9 shrink-0 cursor-pointer">
                <Hand className="size-4 text-[#c2afff]" />
              </button>
            )}
            <button type="button" onClick={onStop} aria-label="Finalizar" title="Finalizar"
              className="inline-flex items-center gap-1.5 px-2 h-9 shrink-0 rounded-lg bg-rose-400/15 text-rose-200 text-xs cursor-pointer">
              <PhoneOff className="size-4" /><span className="hidden min-[360px]:inline">Finalizar</span>
            </button>
          </>
        )}
      </div>

      {hasError && (
        <div
          role="alert"
          className="max-h-16 overflow-y-auto flex items-start gap-2 rounded-[9px] border border-[#ff768c]/35 bg-[#ff768c]/10 px-2.5 py-2 text-[12px] leading-[1.4] text-[#ffd5dc]"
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
