'use client';

import React from 'react';
import { AlertCircle, AudioLines, MessageSquare } from 'lucide-react';

export interface ChatBubbleProps {
  role: 'user' | 'assistant';
  content: string;
  modality?: 'text' | 'voice';
  toolsUsed?: string[];
  isStreaming?: boolean;
  isError?: boolean;
}

const TOOL_LABELS: Record<string, string> = {
  get_quotes: 'Cotizaciones',
  get_technical_indicators: 'Indicadores',
  get_volume_ranking: 'Volumen',
  get_betas_and_regime: 'Betas y régimen',
  get_backtest_results: 'Backtest',
  search_help: 'Guía verificada',
  get_portfolio_composition: 'Cartera IOL',
};

function formatToolLabel(toolName: string): string {
  return TOOL_LABELS[toolName] ?? toolName;
}

export function ChatMessageBubble({
  role,
  content,
  modality,
  toolsUsed,
  isStreaming = false,
  isError = false,
}: ChatBubbleProps) {
  const isUser = role === 'user';
  const uniqueTools = toolsUsed && toolsUsed.length > 0 ? Array.from(new Set(toolsUsed)) : [];

  const surfaceClass = isError
    ? `bg-[#ff768c]/12 border-[#ff768c]/35 text-[#ffdce2] ${isUser ? 'ml-[28px]' : ''}`
    : isUser
      ? 'bg-[#b8a0ff]/25 border-[#b8a0ff]/35 ml-[28px] text-white/95'
      : 'bg-white/[0.06] border-white/10 text-white/92';

  const hasHeaderMeta = Boolean(modality) || isError;

  return (
    <div
      className={`border rounded-[12px] p-[13px] leading-[1.55] text-[13px] transition ${surfaceClass}`}
    >
      {hasHeaderMeta && (
        <div className="flex items-center justify-between gap-2 mb-1.5">
          <span className="text-[11px] font-medium text-[#9baac1]">
            {isUser ? 'Vos' : 'Wiel'}
          </span>

          <div className="flex items-center gap-1.5">
            {isError && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border border-[#ff768c]/35 bg-[#ff768c]/15 text-[10.5px] font-medium text-[#ffd5dc]">
                <AlertCircle className="w-2.5 h-2.5" />
                <span>Error</span>
              </span>
            )}

            {modality === 'voice' && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border border-[#b8a0ff]/30 bg-[#b8a0ff]/12 text-[10.5px] font-medium text-[#c2afff]">
                <AudioLines className="w-2.5 h-2.5" />
                <span>Voz</span>
              </span>
            )}

            {modality === 'text' && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border border-white/10 bg-white/[0.05] text-[10.5px] font-medium text-[#9baac1]">
                <MessageSquare className="w-2.5 h-2.5" />
                <span>Texto</span>
              </span>
            )}
          </div>
        </div>
      )}

      <p className="m-0 whitespace-pre-line break-words">
        {role === 'assistant' ? content.split(/(https:\/\/(?:iol\.invertironline\.com\/User\/Articulo\?articleId=\d+(?:&search=True)?|agustindiazcano\.github\.io\/dragonfly-iol\/mcp\/|mcp\.invertironline\.com(?=\s|$)))/g)
          .map((part, i) => i % 2 ? <a key={i} className="underline break-all" href={part} target="_blank" rel="noopener noreferrer">{part}</a> : part) : content}
        {isStreaming && (
          <span
            aria-label="Escribiendo"
            className="inline-block w-[6px] h-[14px] align-middle ml-1 rounded-[2px] bg-[#b8a0ff] animate-pulse"
          />
        )}
      </p>

      {uniqueTools.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2 pt-2 border-t border-white/10">
          {uniqueTools.map((tool) => (
            <span
              key={tool}
              className="inline-flex items-center px-2 py-0.5 rounded-full border border-white/10 bg-white/[0.06] text-[10.5px] font-medium text-[#9baac1]"
            >
              {formatToolLabel(tool)}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
