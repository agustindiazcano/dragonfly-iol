export type TourId = 'app' | 'agent' | 'bot';

/** Un candidato para encontrar el elemento real: selector CSS y, opcionalmente, parte de su texto visible. */
export type Target = { css: string; text?: string };

export type Step = {
  /** Ruta donde viven los objetivos. Si la app está en otra, el recorrido navega primero. */
  route: string;
  /** Candidatos en orden de preferencia: gana el primero que exista y sea visible. */
  targets: Target[];
  /**
   * point: Wieli señala sin tocar (acciones con efecto, siempre en el subtítulo).
   * click: clic programático, SOLO navegación o vistas de solo lectura (ver SAFE_CLICK en TourProvider).
   * type: escribe un ejemplo en un campo sin enviarlo; se borra al terminar el paso.
   */
  action: 'point' | 'click' | 'type';
  /** Texto de ejemplo para action = 'type'. */
  typeText?: string;
  /** Ruta esperada después del clic (navegación). */
  after?: string;
  /** Subtítulo en texto negro; explica el paso y aclara que es simulación. */
  sub: string;
  /** Si el objetivo no existe, se narra igual con este subtítulo en vez de saltar el paso. */
  softSub?: string;
  /** Duración nominal del paso en milisegundos, a velocidad 1×. */
  ms: number;
};

export type Tour = { id: TourId; label: string; blurb: string; steps: Step[] };

const A = (css: string, text?: string): Target => ({ css, text });

export const TOURS: Tour[] = [
  {
    id: 'app',
    label: 'La app en 1 minuto',
    blurb: 'Mercado, Top 10 por volumen, detalle de un activo, régimen, daytrading y cartera.',
    steps: [
      { route: '/', targets: [A('[data-tour="nav-mercado"]')], action: 'click', ms: 5500,
        sub: 'Bienvenido a Wiel. Todo es simulación PAPER: no se envían órdenes reales y esto no es asesoramiento financiero.' },
      { route: '/', targets: [A('#watch')], action: 'point', ms: 4500,
        sub: 'En Seguimiento están las acciones, CEDEARs y ETF del mercado argentino y de EE. UU., con precio y variación.' },
      { route: '/', targets: [A('#watch .overflow-y-auto button', 'YPFD'), A('#watch .overflow-y-auto button')], action: 'click', ms: 4500,
        sub: 'Al tocar un activo, el gráfico y el agente pasan a trabajar con él. Elegimos uno de ejemplo.' },
      { route: '/', targets: [A('#center')], action: 'point', ms: 5000,
        sub: 'Velas de 5 minutos a 1 día; las cotizaciones se actualizan solas cada 30 segundos.' },
      { route: '/', targets: [A('[data-tour="nav-ts"]')], action: 'click', after: '/trading-system', ms: 5000,
        sub: 'En Trading System está el análisis profundo: el bot multiactivo, el ranking y el detalle técnico de cada activo.' },
      { route: '/trading-system', targets: [A('#monitor button', 'Top 10')], action: 'click', ms: 5500,
        softSub: 'Cuando corre el monitor local del bot, acá aparece el Top 10 por volumen del Merval y de EE. UU. con MACD, RSI, ADX y volumen relativo. Ahora no está conectado.',
        sub: 'El Top 10 por volumen del Merval y de EE. UU. trae MACD, RSI, ADX y volumen relativo, y la estrategia que le corresponde a cada activo.' },
      { route: '/trading-system', targets: [A('#monitor h2', 'Bot multiactivo'), A('#monitor')], action: 'point', ms: 5500,
        softSub: 'El régimen indica si el mercado está en tendencia o en baja. Los betas macro (tasas, S&P 500, Bitcoin) los consultás con el agente o por MCP.',
        sub: 'El régimen dice si el mercado está en tendencia o en baja. Los betas macro (tasas, S&P 500, Bitcoin) los consultás con el agente o por MCP.' },
      { route: '/trading-system', targets: [A('canvas.cursor-crosshair')], action: 'point', ms: 5500,
        sub: 'Detalle de un activo: velas con EMA, VWAP y Bandas de Bollinger, y debajo RSI, MACD y ATR.' },
      { route: '/trading-system', targets: [A('button[role="switch"]', 'Bollinger')], action: 'click', ms: 4500,
        sub: 'Cada indicador se enciende o se apaga con un interruptor. Solo cambia lo que ves en pantalla.' },
      { route: '/trading-system', targets: [A('#monitor summary', 'Estrategias, capital y salidas')], action: 'click', ms: 6000,
        softSub: 'Para daytrading el bot ofrece sesión rápida de 3 horas e intradiaria de 1 minuto, con stops y objetivo. Siempre simulado.',
        sub: 'Para daytrading hay sesión rápida de 3 horas e intradiaria de 1 minuto, con stops y objetivo. Siempre simulado.' },
      { route: '/trading-system', targets: [A('[data-tour="nav-cartera"]')], action: 'click', after: '/', ms: 5000,
        sub: 'Cartera, operaciones y alertas. Con IOL conectado en solo lectura aparecen tus datos reales; Wiel no mueve fondos.' },
      { route: '/', targets: [A('[data-tour="agent-btn"]')], action: 'point', ms: 4500,
        sub: 'Eso fue la app. Seguí con el recorrido del agente y el del bot. Recordá: PAPER, sin órdenes reales.' },
    ],
  },
  {
    id: 'agent',
    label: 'El agente en 1 minuto',
    blurb: 'Chat, ejemplo de consulta, voz, conexión de IOL en solo lectura y MCP.',
    steps: [
      { route: '/', targets: [A('[data-tour="agent-btn"]')], action: 'click', ms: 5000,
        sub: 'El agente de Wiel vive en este botón, siempre abajo a la derecha. Lo abrimos.' },
      { route: '/', targets: [A('[data-tour="agent-input"]')], action: 'type', typeText: 'Mostrame el Top 10 por volumen', ms: 6500,
        sub: 'Escribís como hablás. Ejemplo guionado de solo lectura: «Mostrame el Top 10 por volumen». El recorrido no envía nada.' },
      { route: '/', targets: [A('[data-tour="agent-send"]'), A('[data-tour="agent-input"]')], action: 'point', ms: 5000,
        sub: 'Con Enviar el agente consulta datos de mercado y responde. Acá no lo apretamos. No ejecuta operaciones sin tu confirmación, y es PAPER.' },
      { route: '/', targets: [A('aside[aria-label="Agente Wiel"] button', 'Betas y régimen'), A('aside[aria-label="Agente Wiel"] button', 'Top volumen')], action: 'point', ms: 5000,
        sub: 'Los atajos preguntan por indicadores, régimen y betas macro. Es información, no asesoramiento financiero.' },
      { route: '/', targets: [A('[data-tour="agent-guide"]')], action: 'click', ms: 4500,
        sub: 'El «?» abre la guía con ejemplos de todo lo que podés pedir.' },
      { route: '/', targets: [A('[data-tour="agent-voice"]'), A('aside[aria-label="Agente Wiel"] [aria-label="Controles de voz"]')], action: 'point', ms: 6000,
        sub: 'También por voz: «Hablar con Wiel» abre una conversación por micrófono que comparte contexto con el chat. El navegador te pide permiso.' },
      { route: '/', targets: [A('aside[aria-label="Agente Wiel"] label', 'Cartera IOL'), A('aside[aria-label="Agente Wiel"] [aria-label="Controles de voz"]')], action: 'point', ms: 6000,
        softSub: 'El agente lee tu cartera de IOL solo si vos lo autorizás, en modo lectura. No puede operar en IOL.',
        sub: 'El agente lee tu cartera de IOL solo si vos tildás esta casilla, y solo en lectura. No puede operar en IOL.' },
      { route: '/', targets: [A('[data-tour="agent-close"]')], action: 'click', ms: 3000,
        sub: 'Cerramos el agente.' },
      { route: '/', targets: [A('header button', 'IOL'), A('header [title*="InvertirOnline"]')], action: 'point', ms: 6000,
        sub: 'Para conectar IOL te autenticás en InvertirOnline con permiso de solo lectura. Acá solo lo señalamos: el recorrido no abre IOL.' },
      { route: '/', targets: [A('[data-tour="nav-mcp"]')], action: 'click', after: '/mcp', ms: 5000,
        sub: 'El MCP de Wiel conecta Claude, ChatGPT u otras herramientas a los datos y análisis de Wiel.' },
      { route: '/mcp', targets: [A('main h1'), A('h1')], action: 'point', ms: 6500,
        sub: 'En /mcp, una página pública, ves las herramientas disponibles y cómo conectarlas. Son de solo lectura: ninguna envía órdenes.' },
      { route: '/mcp', targets: [A('main h1'), A('h1')], action: 'point', ms: 4000,
        sub: 'Fin. Todo es PAPER y educativo: no es asesoramiento financiero.' },
    ],
  },
  {
    id: 'bot',
    label: 'El bot en 1 minuto',
    blurb: 'Plan de inversión, bot en PAPER, posiciones y P&L. El bot opera; el agente solo configura.',
    steps: [
      { route: '/', targets: [A('[data-tour="nav-ts"]')], action: 'click', after: '/trading-system', ms: 5500,
        sub: 'Vamos al bot. Opera solo en simulación PAPER, con capital virtual: sin órdenes reales y sin asesoramiento financiero.' },
      { route: '/trading-system', targets: [A('#bot-plan summary'), A('#monitor summary', 'Estrategias, capital y salidas')], action: 'click', ms: 6000,
        softSub: 'Primero se define el plan de inversión: capital, activos, estrategia, reparto y riesgo. Este panel aparece cuando el bot está disponible.',
        sub: 'Primero se define el plan de inversión: capital, activos, estrategia, reparto y riesgo.' },
      { route: '/trading-system', targets: [A('#bot-plan input[aria-label^="Símbolo"]'), A('#bot-plan [aria-label="Modo de capital"]'), A('#monitor details label')], action: 'point', ms: 5500,
        softSub: 'Elegís los activos y cuánto pesa cada uno en el plan.',
        sub: 'Elegís los activos y cuánto pesa cada uno en el plan.' },
      { route: '/trading-system', targets: [A('#bot-plan select[aria-label="Estrategia"]'), A('#monitor details select')], action: 'point', ms: 5500,
        softSub: 'Elegís la estrategia: tendencia, ruptura, reversión, impulso o volumen.',
        sub: 'Elegís la estrategia: tendencia, ruptura, reversión, impulso o volumen.' },
      { route: '/trading-system', targets: [A('#bot-plan select[aria-label="Método de reparto"]'), A('#bot-plan select[aria-label="Sizing"]')], action: 'point', ms: 5000,
        softSub: 'También definís cómo se reparte el capital entre los activos.',
        sub: 'Y cómo se reparte el capital entre esos activos.' },
      { route: '/trading-system', targets: [A('#bot-plan input[aria-label="Stop loss %"]'), A('#monitor details input[type="number"]')], action: 'point', ms: 5500,
        softSub: 'El riesgo fija posición máxima, stop loss y drawdown. El bot respeta esos límites.',
        sub: 'El riesgo fija posición máxima, stop loss y drawdown. El bot respeta esos límites.' },
      { route: '/trading-system', targets: [A('#bot-plan button', 'Encender bot'), A('#monitor button', 'Iniciar bot'), A('#monitor button', 'Pausar todo')], action: 'point', ms: 6500,
        softSub: 'Encender el bot pide confirmación y arranca en PAPER. El recorrido nunca lo enciende por vos.',
        sub: 'Encender el bot pide confirmación y arranca en PAPER. Acá solo lo señalamos: el recorrido nunca lo enciende por vos.' },
      { route: '/trading-system', targets: [A('#bot-plan button', 'Apagar bot'), A('#monitor button', 'Pausar todo'), A('#bot-plan button', 'Encender bot'), A('#monitor button', 'Iniciar bot')], action: 'point', ms: 5000,
        softSub: 'Lo apagás cuando quieras: se frenan las entradas y las posiciones abiertas siguen con sus stops.',
        sub: 'Lo apagás cuando quieras: se frenan las entradas y las posiciones abiertas siguen con sus stops.' },
      { route: '/trading-system', targets: [A('#bot-plan section[aria-label="Estado del bot"]'), A('#monitor')], action: 'point', ms: 6000,
        softSub: 'Con el bot disponible ves el estado, las posiciones abiertas y el P&L. Son resultados simulados, no dinero real.',
        sub: 'Acá ves el estado, las posiciones abiertas y el P&L. Son resultados simulados, no dinero real.' },
      { route: '/trading-system', targets: [A('[data-tour="agent-btn"]')], action: 'point', ms: 6500,
        sub: 'El bot opera; el agente no. El agente solo te ayuda a configurar el plan y consultar resultados. Esto no es asesoramiento financiero.' },
      { route: '/trading-system', targets: [A('[data-tour="agent-btn"]')], action: 'point', ms: 3500,
        sub: 'Fin del recorrido. Todo es PAPER.' },
    ],
  },
];

export const tourMs = (tour: Tour): number => tour.steps.reduce((sum, step) => sum + step.ms, 0);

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
