'use client';

import React from 'react';

const PAGES = !!process.env.NEXT_PUBLIC_BASE_PATH;

type Item = { title: string; body: string; examples?: string[] };

const items: Item[] = [
  {
    title: 'Mercado',
    body: 'Preguntá por cotizaciones, indicadores técnicos, régimen, betas o el ranking de volumen. Elegí un activo en la lista y el agente lo toma como referencia.',
    examples: ['Analizá GGAL con indicadores técnicos', 'Mostrame el ranking Top 10 por volumen'],
  },
  {
    title: 'Ayuda de InvertirOnline',
    body: 'Si tenés una duda sobre IOL, el agente busca en las guías oficiales y te devuelve los pasos y el enlace.',
    examples: ['¿Cómo transfiero fondos a mi cuenta de IOL?'],
  },
  ...(PAGES ? [] : [{
    title: 'Tu cuenta IOL (solo en la terminal local)',
    body: 'Conectá tu cuenta desde el panel de cuenta y tildá «Cartera IOL» arriba para dar permiso de solo lectura en esta sesión. En la terminal local escribí «abrí 20 operaciones» para preparar compras y elegir una para validar y confirmar en IOL.',
    examples: ['¿Cuál es mi saldo?', '¿Cuánto ganamos o perdimos?'],
  }]),
  {
    title: 'Simulador con confirmación',
    body: 'Se aplica al activo que tenés seleccionado y con la cantidad del laboratorio. El agente te propone la acción y tenés 60 segundos para confirmarla o cancelarla con los botones. Nada se opera con dinero real.',
    examples: ['Comprá GGAL', 'Cerrá GGAL', 'Poné stop loss al 3%', 'Sacá el stop loss', 'Usá la estrategia MACD'],
  },
  ...(PAGES ? [] : [{
    title: 'Bot local',
    body: 'Controlá el bot desde el chat. «Vender todo» solo cierra las posiciones simuladas del monitor.',
    examples: ['Apagá el bot', 'Vendé todo'],
  }]),
  {
    title: 'Voz',
    body: 'Tocá «Hablar» para conversar por micrófono. Texto y voz comparten el mismo contexto de la conversación. Si escribís, la voz se corta.',
  },
  {
    title: 'Chats e historial',
    body: '«Nuevo chat» abre una conversación limpia e «Historial» te deja volver a las anteriores. Se guardan en tu cuenta y no incluyen consultas privadas de cartera.',
  },
  {
    title: 'Conectar otro asistente',
    body: 'Wiel también expone un MCP para usarlo desde otras herramientas de IA. Preguntá «¿Cómo uso el MCP de Wiel?» y te explica los pasos.',
  },
];

export function AgentGuide({ onClose }: { onClose?: () => void }) {
  return (
    <section aria-label="Cómo usar Wiel" className="rounded-xl border border-[#b8a0ff]/25 bg-[#b8a0ff]/[0.07] p-3 text-[13px] text-[#d5deec]">
      <div className="flex items-start justify-between gap-2">
        <h4 className="m-0 text-[14px] font-semibold text-[#c2afff]">Cómo usar el agente</h4>
        {onClose && (
          <button type="button" onClick={onClose} className="text-[12px] text-[#afbdd1] hover:text-white cursor-pointer">
            Ocultar
          </button>
        )}
      </div>
      <p className="mt-1 text-[#afbdd1]">Escribí como hablás. Probá con alguno de estos ejemplos:</p>
      <ul className="m-0 mt-2 list-none space-y-2.5 p-0">
        {items.map((item) => (
          <li key={item.title}>
            <p className="m-0 font-semibold text-white/90">{item.title}</p>
            <p className="m-0 text-[#afbdd1]">{item.body}</p>
            {item.examples && (
              <p className="m-0 mt-0.5 text-[12px] text-[#c2afff]">
                {item.examples.map((example) => `«${example}»`).join(' · ')}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
