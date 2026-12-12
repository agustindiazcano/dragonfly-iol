export type TourId = 'app' | 'agent' | 'bot';

export type Step = { target: string; title: string; text: string };
export type Tour = { id: TourId; label: string; blurb: string; steps: Step[] };

export const TOURS: Tour[] = [
  {
    id: 'app',
    label: 'La app en 1 minuto',
    blurb: 'Cuenta, mercado, conexión con IOL y el agente.',
    steps: [
      { target: 'account', title: 'Tu cuenta', text: 'Te registrás con email y contraseña. Tu bot, tus estrategias y tus chats se guardan en tu cuenta y los recuperás en cualquier equipo.' },
      { target: 'watch-YPFD', title: 'Elegí un activo', text: 'En Seguimiento están acciones, CEDEARs, ETF y opciones. Al tocar uno, el gráfico y el agente pasan a trabajar con ese activo.' },
      { target: 'chart', title: 'Gráfico e indicadores', text: 'Velas de 5 minutos a 1 día con MACD, Bandas de Bollinger y volumen. Las cotizaciones se actualizan cada 30 segundos.' },
      { target: 'connect', title: 'Conectar IOL', text: 'Un clic te lleva a autenticarte en InvertirOnline. Wiel guarda la conexión cifrada en tu cuenta. No hace falta verificar el email.' },
      { target: 'balance', title: 'Tu cuenta real', text: 'Con IOL conectado ves saldo, posiciones y operaciones. Wiel pide permiso de solo lectura.' },
      { target: 'agent-btn', title: 'Abrí el agente', text: 'El botón flotante queda siempre abajo a la derecha. Desde ahí hablás o escribís con Wiel.' },
      { target: 'tour-btn', title: 'Volvé cuando quieras', text: 'El botón «Recorrido» del menú te trae de nuevo a esta guía.' },
    ],
  },
  {
    id: 'agent',
    label: 'Cómo usar el agente',
    blurb: 'Preguntas, saldo, operaciones simuladas y voz.',
    steps: [
      { target: 'guide-btn', title: 'Guía dentro del chat', text: 'El botón «?» muestra ejemplos de todo lo que podés pedir. En un chat nuevo aparece solo.' },
      { target: 'input', title: 'Preguntá por tu saldo', text: 'Escribí como hablás. El agente consulta tu cuenta de IOL y no inventa datos.' },
      { target: 'send', title: 'Respuesta con tus datos', text: 'Te muestra el saldo disponible hoy (T0) en pesos y dólares.' },
      { target: 'input', title: '¿Tengo operaciones abiertas?', text: 'Si no hay posiciones, te lo dice claramente en vez de dejarte con una tabla vacía.' },
      { target: 'send', title: 'Responde sobre tu cartera', text: 'Lo mismo sirve para tenencias, variación diaria y stops.' },
      { target: 'input', title: 'Pedí una operación', text: 'Por ejemplo «Comprá GGAL». Se aplica al activo seleccionado y con la cantidad del laboratorio.' },
      { target: 'send', title: 'Propuesta con confirmación', text: 'El agente no ejecuta solo: te propone la acción y tenés 60 segundos para decidir.' },
      { target: 'confirm', title: 'Confirmás vos', text: 'Con «Confirmar» se aplica la simulación. «Cancelar» la descarta. Nada se envía a IOL.' },
      { target: 'mic', title: 'También por voz', text: '«Hablar con Wiel» abre una conversación por micrófono que comparte el contexto del chat de texto.' },
      { target: 'history', title: 'Chats e historial', text: '«Nuevo chat» abre una conversación limpia e «Historial» te deja volver a las anteriores.' },
    ],
  },
  {
    id: 'bot',
    label: 'Cómo usar el bot',
    blurb: 'Operaciones, repartir capital, stops y límites.',
    steps: [
      { target: 'mode', title: 'Elegí el modo', text: 'Manual: confirmás cada operación. Agente: el bot propone y vos aprobás. Automático: opera solo dentro de tus límites.' },
      { target: 'slots', title: 'Repartí el capital', text: 'Hasta 20 operaciones a la vez. Definís cuánto destinar por operación en pesos y en dólares.' },
      { target: 'stops', title: 'Stops y objetivo', text: 'Stop loss, objetivo de ganancia y trailing protegen cada operación. Podés cambiarlos desde el chat.' },
      { target: 'start', title: 'Iniciar el bot', text: 'El bot analiza el universo, elige estrategias genéricas por activo y abre las operaciones simuladas.' },
      { target: 'positions', title: 'Operaciones abiertas', text: 'Ves cada posición con su estrategia, precio de entrada y resultado. Si no hay ninguna, el panel lo dice.' },
      { target: 'pause', title: 'Apagar el bot', text: '«Apagá el bot» pausa las entradas y cancela las propuestas pendientes. Las posiciones abiertas siguen con sus stops.' },
      { target: 'sellall', title: 'Vender todo', text: '«Vendé todo» cierra todas las posiciones simuladas del bot al último precio disponible. Pide confirmación.' },
      { target: 'limits', title: 'Límites', text: 'Todo es simulado, sin órdenes reales a IOL. Máximo 20 operaciones y 10 por mercado. Apalancamiento y opciones vienen apagados.' },
    ],
  },
];

export type AppUi = { selected: string; popover: boolean; connected: boolean; agentOpen: boolean };
export type Msg = { role: 'user' | 'assistant'; text: string };
export type AgentUi = {
  guide: boolean; input: string; messages: Msg[];
  proposal: 'none' | 'pending' | 'done'; mic: boolean; history: boolean;
};
export type BotUi = {
  mode: 'manual' | 'agent' | 'auto'; slots: number; stops: boolean; running: boolean;
  positions: { symbol: string; strategy: string; pnl: string }[]; message: string; limits: boolean;
};

const POSITIONS = [
  { symbol: 'GGAL', strategy: 'Tendencia', pnl: '+1,2 %' },
  { symbol: 'YPFD', strategy: 'Ruptura', pnl: '+0,4 %' },
  { symbol: 'NVDA', strategy: 'Impulso', pnl: '−0,3 %' },
  { symbol: 'MELI', strategy: 'Reversión', pnl: '+2,1 %' },
  { symbol: 'AAPL', strategy: 'Volumen', pnl: '+0,1 %' },
];

/** El estado de la pantalla de ejemplo depende solo del paso: así se puede saltar a cualquiera. */
export function appUi(i: number): AppUi {
  return { selected: i >= 1 ? 'YPFD' : 'GGAL', popover: i === 3, connected: i >= 4, agentOpen: i >= 5 };
}

export function agentUi(i: number): AgentUi {
  const messages: Msg[] = [];
  if (i >= 2) messages.push({ role: 'user', text: '¿Cuál es mi saldo?' }, { role: 'assistant', text: 'Saldo disponible hoy (T0)\nArgentina · ARS 1.250.000,00 · USD 480,00' });
  if (i >= 4) messages.push({ role: 'user', text: '¿Tengo operaciones abiertas?' }, { role: 'assistant', text: 'No tenés operaciones abiertas.' });
  if (i >= 6) messages.push({ role: 'user', text: 'Comprá GGAL' });
  const input = i === 1 ? '¿Cuál es mi saldo?' : i === 3 ? '¿Tengo operaciones abiertas?' : i === 5 ? 'Comprá GGAL' : '';
  return {
    guide: i === 0, input, messages,
    proposal: i === 6 ? 'pending' : i >= 7 ? 'done' : 'none', mic: i === 8, history: i >= 9,
  };
}

export function botUi(i: number): BotUi {
  const running = i >= 3 && i < 5;
  const started = i >= 3 && i < 6;
  return {
    mode: i >= 0 ? 'agent' : 'manual',
    slots: i >= 1 ? 20 : 5,
    stops: i >= 2,
    running,
    positions: started ? POSITIONS : [],
    message: i === 6 ? 'Posiciones simuladas cerradas: 5. Bot pausado.' : i === 5 ? 'Bot pausado. Entradas y propuestas canceladas.' : '',
    limits: i === 7,
  };
}

export const FEATURES = [
  ['Mercado en vivo', 'Cotizaciones, velas, indicadores, ranking por volumen, betas y régimen.'],
  ['Cuenta de IOL', 'Conectás con un clic y ves saldo, cartera, operaciones y stops de solo lectura.'],
  ['Agente de texto y voz', 'Responde con tus datos reales, cita la documentación oficial de IOL y comparte contexto entre texto y voz.'],
  ['Simulador con confirmación', 'Comprar, cerrar, poner o sacar stop loss y cambiar estrategia, siempre con botón de confirmar.'],
  ['Bot de operaciones', 'Hasta 20 posiciones con estrategias genéricas, stops, trailing y alertas por Telegram.'],
  ['Cuenta y sincronización', 'Tu bot, estrategias y chats se guardan en tu cuenta. Recuperación de contraseña por email.'],
  ['MCP de Wiel', 'Conectá Claude, ChatGPT, Gemini u otras herramientas a los datos y análisis de Wiel.'],
] as const;

export const LIMITS = [
  ['Solo simulación', 'Wiel no envía órdenes reales a IOL. Las operaciones del chat y del bot son simuladas.'],
  ['Confirmación humana', 'Cada cambio del simulador pide confirmar en pantalla durante 60 segundos.'],
  ['Cupos del bot', 'Hasta 20 operaciones simultáneas y 10 por mercado, con capital virtual definido.'],
  ['Riesgo apagado', 'Apalancamiento 2× y opciones de GGAL se habilitan aparte y vienen desactivados.'],
  ['Cuenta IOL de lectura', 'La conexión usa el permiso que elegís en IOL. Wiel consulta, no mueve fondos.'],
  ['Bot local', 'El monitor del bot y las alertas corren en la terminal local. El sitio público usa el laboratorio por activo.'],
  ['Uso del chat', 'Hasta 20 mensajes por minuto y 40 turnos por sesión.'],
] as const;
