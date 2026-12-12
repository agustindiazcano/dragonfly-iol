'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  BarChart3,
  Check,
  Copy,
  Cpu,
  Globe,
  Layers,
  Plug,
  ShieldCheck,
  Sparkles,
  Terminal,
  TrendingUp,
} from 'lucide-react';

type ClientId = 'claude-code' | 'gemini-cli' | 'antigravity' | 'chatgpt' | 'claude-desktop';
type EnvMode = 'cloud' | 'local';

const CLOUD_MCP_URL =
  process.env.NEXT_PUBLIC_MCP_URL || 'https://wiel-api-yuhr7hkc7q-uc.a.run.app/mcp';
const LOCAL_MCP_URL = 'http://127.0.0.1:8000/mcp';

const CLIENTS: Array<{ id: ClientId; label: string; tag: string }> = [
  { id: 'claude-code', label: 'Claude Code', tag: '1 comando' },
  { id: 'gemini-cli', label: 'Gemini CLI', tag: '1 comando' },
  { id: 'antigravity', label: 'Antigravity', tag: 'JSON' },
  { id: 'chatgpt', label: 'ChatGPT', tag: 'URL' },
  { id: 'claude-desktop', label: 'Claude Desktop', tag: 'URL' },
];

const MCP_TOOLS = [
  {
    name: 'analyze_asset',
    title: 'Análisis técnico y régimen',
    badge: 'Lectura',
    description:
      'Calcula MACD, DEA, Bollinger (BBW), ADX/+DI/-DI, Choppiness, RVOL, ADR%, viabilidad por comisiones y score ponderado.',
    example: 'Analizá NVDA con Wiel y decime si conviene operar o si está lateral.',
    icon: BarChart3,
  },
  {
    name: 'get_macro_betas',
    title: 'Betas macro y calendario FOMC',
    badge: 'Macro',
    description:
      'Betas móviles de 60 días y R² contra tasas de EE. UU. (^TNX), S&P 500 (^GSPC) y Bitcoin (BTCUSDT), más alertas FOMC.',
    example: '¿Qué sensibilidad tiene GGAL a las tasas ^TNX y al S&P 500?',
    icon: Globe,
  },
  {
    name: 'get_top_volume',
    title: 'Ranking Top N por volumen',
    badge: 'Mercado',
    description:
      'Detecta los activos más líquidos del día en Merval, Bolsa USA y Crypto para enfocar el seguimiento.',
    example: 'Mostrame el Top 10 por volumen de USA y Merval hoy.',
    icon: TrendingUp,
  },
  {
    name: 'run_configurable_backtest',
    title: 'Backtest determinístico',
    badge: 'Simulación',
    description:
      'Simula estrategias barra a barra con costos ida/vuelta, stop loss, take profit y trailing stop. Devuelve Sharpe, drawdown y trades.',
    example: 'Corré un backtest de NVDA a 180 días con SL 3%, TP 6% y trailing 2.5%.',
    icon: Cpu,
  },
  {
    name: 'evaluate_strategy_dsl',
    title: 'Evaluador de reglas DSL',
    badge: 'DSL seguro',
    description:
      'Valida y evalúa estrategias declarativas JSON (CustomStrategyDSL) sobre indicadores reales sin ejecutar código arbitrario.',
    example: 'Evaluá una estrategia DSL en AAPL con cruce alcista de MACD y ADX > 22.',
    icon: Layers,
  },
  {
    name: 'simulate_deterministic_order',
    title: 'Simulador de orden y riesgo',
    badge: 'Dry-Run',
    description:
      'Calcula costos totales, precio de breakeven, niveles de SL/TP/trailing y viabilidad por ADR% (bloquea ejecución real).',
    example: 'Simulá una compra de 10 acciones de MELI con SL 3% y decime el breakeven.',
    icon: ShieldCheck,
  },
];

function CopyButton({
  text,
  label = 'Copiar',
  className = '',
}: {
  text: string;
  label?: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback ignored if clipboard is blocked
    }
  };

  return (
    <button
      type="button"
      onClick={() => {
        void handleCopy();
      }}
      className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] text-[12.5px] font-semibold transition cursor-pointer ${
        copied
          ? 'bg-[#42dfb1]/25 text-[#42dfb1] border border-[#42dfb1]/45'
          : 'bg-white/10 hover:bg-white/20 text-white border border-white/15'
      } ${className}`}
    >
      {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
      <span>{copied ? 'Copiado' : label}</span>
    </button>
  );
}

export function McpLanding() {
  const [envMode, setEnvMode] = useState<EnvMode>('cloud');
  const [activeClient, setActiveClient] = useState<ClientId>('claude-code');

  const mcpUrl = envMode === 'cloud' ? CLOUD_MCP_URL : LOCAL_MCP_URL;

  const snippet = useMemo(() => {
    switch (activeClient) {
      case 'claude-code':
        return {
          title: 'Ejecutá este comando en tu terminal',
          subtitle: 'Registra Wiel MCP por Streamable HTTP de forma permanente en Claude Code.',
          code: `claude mcp add --transport http wiel ${mcpUrl}`,
          steps: null as string[] | null,
        };
      case 'gemini-cli':
        return {
          title: 'Ejecutá este comando en tu terminal',
          subtitle: 'Agrega el servidor remoto de Wiel directamente a Gemini CLI.',
          code: `gemini mcp add --transport http wiel ${mcpUrl}`,
          steps: null as string[] | null,
        };
      case 'antigravity':
        return {
          title: 'Pegá esto en ~/.gemini/config/mcp_config.json',
          subtitle: 'También podés cargarlo desde Additional Options (...) → MCP Servers.',
          code: JSON.stringify(
            {
              mcpServers: {
                wiel: {
                  url: mcpUrl,
                },
              },
            },
            null,
            2
          ),
          steps: null as string[] | null,
        };
      case 'chatgpt':
        return {
          title: 'Conectá Wiel como Custom Connector en ChatGPT',
          subtitle: 'No necesitás instalar nada local: pegá la URL remota de Streamable HTTP.',
          code: mcpUrl,
          steps: [
            'Abrí ChatGPT → Settings → Apps & Connectors (habilitá Developer Mode si aparece).',
            'Elegí Create / Add MCP Connector y nombralo "Wiel Quant".',
            'Pegá la URL del servidor MCP de arriba, guardá y empezá a consultar.',
          ],
        };
      case 'claude-desktop':
        return {
          title: 'Agregá Wiel en Claude Desktop',
          subtitle: 'Compatible con Remote MCP (Streamable HTTP) sin editar archivos locales.',
          code: mcpUrl,
          steps: [
            'Abrí Claude Desktop → Settings → Connectors.',
            'Hacé clic en "Add custom connector" y poné el nombre "Wiel".',
            'Pegá la URL del servidor MCP de arriba y guardá.',
          ],
        };
    }
  }, [activeClient, mcpUrl]);

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Bar */}
      <header className="macos-glass-bar sticky top-0 z-20 flex flex-wrap items-center gap-3 px-[4%] py-3">
        <Link href="/" className="flex items-center gap-2 text-left">
          <strong className="text-[20px] tracking-[-0.03em] font-bold text-white/95">
            <em className="not-italic text-[#5AC8FA]">◢◤</em> Wield
          </strong>
          <small className="text-[11px] font-medium tracking-wide text-[#b8a0ff] uppercase bg-[#b8a0ff]/15 border border-[#b8a0ff]/30 px-2 py-0.5 rounded-full">
            MCP Hub
          </small>
        </Link>

        <div className="flex-1" />

        <div className="flex items-center gap-2">
          <div className="inline-flex items-center bg-white/[0.06] border border-white/10 p-1 rounded-[9px] text-[12px]">
            <button
              type="button"
              onClick={() => setEnvMode('cloud')}
              className={`px-2.5 py-1 rounded-[6px] transition cursor-pointer ${
                envMode === 'cloud'
                  ? 'bg-[#5AC8FA]/25 text-[#8ee0ff] font-semibold'
                  : 'text-white/65 hover:text-white'
              }`}
            >
              Cloud Run
            </button>
            <button
              type="button"
              onClick={() => setEnvMode('local')}
              className={`px-2.5 py-1 rounded-[6px] transition cursor-pointer ${
                envMode === 'local'
                  ? 'bg-[#5AC8FA]/25 text-[#8ee0ff] font-semibold'
                  : 'text-white/65 hover:text-white'
              }`}
            >
              Local
            </button>
          </div>

          <Link
            href="/"
            className="macos-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-[13px] text-white/90"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Ir a la Terminal</span>
          </Link>
        </div>
      </header>

      <main className="flex-1 w-full max-w-[1120px] mx-auto px-4 sm:px-6 py-8 sm:py-12 space-y-10">
        {/* Hero */}
        <section className="macos-glass p-6 sm:p-9 space-y-6 border-[#b8a0ff]/25">
          <div className="inline-flex flex-wrap items-center gap-2 text-[12px] text-[#c2afff] bg-[#b8a0ff]/12 border border-[#b8a0ff]/30 px-3 py-1 rounded-full">
            <Plug className="w-3.5 h-3.5" />
            <span>Streamable HTTP · MCP 2025-11-25</span>
            <span className="text-white/30">•</span>
            <span className="text-[#42dfb1]">Solo lectura & Dry-Run</span>
          </div>

          <div className="space-y-3 max-w-3xl">
            <h1 className="text-[28px] sm:text-[40px] leading-[1.12] font-bold tracking-[-0.03em] text-white m-0">
              Conectá el motor quant de Wiel a tu IA en{' '}
              <span className="text-transparent bg-clip-text bg-gradient-to-r from-[#5AC8FA] via-[#b8a0ff] to-[#42dfb1]">
                1 solo comando
              </span>
            </h1>
            <p className="text-[15px] sm:text-[16.5px] leading-relaxed text-[#b7c5dc] m-0">
              Enchufá indicadores técnicos reales, detección de mercado lateral, betas macro,
              ranking de volumen y backtests determinísticos directo en{' '}
              <strong className="text-white">Claude, ChatGPT, Gemini y Antigravity</strong>.
            </p>
          </div>

          {/* Direct URL bar */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 macos-inset p-2.5 sm:pl-4">
            <div className="flex items-center gap-2.5 flex-1 min-w-0">
              <span className="w-2.5 h-2.5 rounded-full bg-[#42dfb1] shrink-0 shadow-[0_0_10px_#42dfb1]" />
              <code className="text-[13px] sm:text-[14px] text-[#eef3fc] truncate font-mono">
                {mcpUrl}
              </code>
            </div>
            <CopyButton
              text={mcpUrl}
              label="Copiar URL MCP"
              className="!bg-[#b8a0ff] !text-[#140d31] !border-transparent hover:brightness-105 shrink-0 justify-center"
            />
          </div>
        </section>

        {/* 1-Click Setup by Client */}
        <section className="macos-glass p-6 space-y-2">
          <h2 className="text-lg font-semibold">Control local del simulador</h2>
          <p>Para consultar tu cuenta IOL en modo lectura o gestionar el bot simulado, iniciá el backend local en 127.0.0.1:8000. Configurá un servidor stdio en tu cliente MCP con directorio de trabajo backend.</p>
          <code>python -m app.mcp_server.local_terminal</code>
          <p>Revisá los pedidos en tu equipo antes de aceptarlos. El servidor HTTP público solo ofrece análisis y simulaciones aisladas.</p>
        </section>
        <section className="macos-glass p-6 sm:p-7 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Terminal className="w-4 h-4 text-[#5AC8FA]" />
              <h2 className="text-[18px] font-semibold text-white m-0">
                Elegí tu cliente y conectate
              </h2>
            </div>

            <div className="flex flex-wrap gap-1.5 bg-white/[0.05] border border-white/10 p-1 rounded-[10px]">
              {CLIENTS.map((client) => {
                const active = activeClient === client.id;
                return (
                  <button
                    key={client.id}
                    type="button"
                    onClick={() => setActiveClient(client.id)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] text-[13px] transition cursor-pointer ${
                      active
                        ? 'bg-[#b8a0ff]/25 text-white font-semibold border border-[#b8a0ff]/40'
                        : 'text-[#afbdd1] hover:text-white hover:bg-white/10 border border-transparent'
                    }`}
                  >
                    <span>{client.label}</span>
                    <span className="text-[10.5px] opacity-70 hidden sm:inline">
                      {client.tag}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-3">
            <div>
              <h3 className="text-[15px] font-semibold text-white/95 m-0">{snippet.title}</h3>
              <p className="text-[13px] text-[#9baac1] mt-1 mb-0">{snippet.subtitle}</p>
            </div>

            <div className="relative macos-inset p-4 pr-28 overflow-x-auto">
              <pre className="m-0 text-[13px] leading-relaxed font-mono text-[#d8e6ff] whitespace-pre-wrap break-all">
                {snippet.code}
              </pre>
              <div className="absolute right-3 top-3">
                <CopyButton text={snippet.code} />
              </div>
            </div>

            {snippet.steps && (
              <ol className="grid grid-cols-1 sm:grid-cols-3 gap-3 list-none p-0 m-0 pt-1">
                {snippet.steps.map((step, idx) => (
                  <li
                    key={step}
                    className="rounded-[12px] bg-white/[0.04] border border-white/10 p-3.5 text-[13px] text-[#c7d4e8] leading-relaxed"
                  >
                    <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-[#b8a0ff]/25 text-[#c2afff] text-[11px] font-bold mr-2">
                      {idx + 1}
                    </span>
                    {step}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </section>

        {/* Available Tools */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-[#b8a0ff]" />
              <h2 className="text-[18px] font-semibold text-white m-0">
                Herramientas incluidas (7 tools determinísticas)
              </h2>
            </div>
            <span className="text-[12.5px] text-[#9baac1]">
              Datos reales: PostgreSQL · Yahoo Finance · Binance Spot
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {MCP_TOOLS.map((tool) => {
              const Icon = tool.icon;
              return (
                <article
                  key={tool.name}
                  className="macos-glass p-5 flex flex-col justify-between gap-4 hover:border-white/25 transition"
                >
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="inline-flex items-center gap-2">
                        <span className="p-1.5 rounded-[8px] bg-[#b8a0ff]/15 text-[#c2afff] border border-[#b8a0ff]/25">
                          <Icon className="w-4 h-4" />
                        </span>
                        <code className="text-[12.5px] font-mono text-[#8ee0ff]">{tool.name}</code>
                      </div>
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-white/[0.08] text-[#c7d4e8]">
                        {tool.badge}
                      </span>
                    </div>

                    <h3 className="text-[15px] font-semibold text-white m-0">{tool.title}</h3>
                    <p className="text-[13px] leading-relaxed text-[#9baac1] m-0">
                      {tool.description}
                    </p>
                  </div>

                  <div className="pt-3 border-t border-white/10 flex items-center justify-between gap-2">
                    <span className="text-[12px] text-[#c7d4e8] italic truncate" title={tool.example}>
                      “{tool.example}”
                    </span>
                    <CopyButton text={tool.example} label="Prompt" className="shrink-0 !py-1 !px-2.5 !text-[11.5px]" />
                  </div>
                </article>
              );
            })}
          </div>
        </section>

        {/* Security Note */}
        <section className="macos-glass p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-[#42dfb1]/25">
          <div className="flex items-start gap-3">
            <ShieldCheck className="w-5 h-5 text-[#42dfb1] shrink-0 mt-0.5" />
            <div className="space-y-1">
              <h3 className="text-[14.5px] font-semibold text-white m-0">
                Seguro por diseño · Sin ejecución de órdenes reales
              </h3>
              <p className="text-[13px] text-[#9baac1] m-0">
                Todas las herramientas del MCP público de Wiel son determinísticas, de solo lectura
                o simulación (<code className="text-[#42dfb1]">dry_run=True</code> obligatorio).
                Nunca inventan precios ni operan tu cuenta de InvertirOnline sin tu autorización.
              </p>
            </div>
          </div>
          <Link
            href="/"
            className="bg-[#42dfb1] text-[#081822] font-bold text-[13px] px-4 py-2 rounded-[9px] hover:brightness-105 transition shrink-0"
          >
            Abrir Terminal
          </Link>
        </section>
      </main>
    </div>
  );
}
