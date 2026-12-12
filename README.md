# Wiel

**[Abrir la demo](https://agustindiazcano.github.io/dragonfly-iol/)** · [Simulador](https://agustindiazcano.github.io/dragonfly-iol/trading-system/) · [Conectar el MCP](https://agustindiazcano.github.io/dragonfly-iol/mcp/)

Wiel es una terminal de inversiones creada para la hackatón de InvertirOnline (IOL). Permite seguir activos de Argentina y Estados Unidos, consultar tu cartera y probar estrategias con dinero virtual. **Todas las operaciones son simuladas.**

## Qué podés hacer

- **Explorar el mercado.** Consultá cotizaciones, gráficos de velas, puntas e indicadores técnicos.
- **Preguntarle al asistente.** Usá texto o voz para entender un indicador o pedir una guía de IOL con pasos y enlaces oficiales.
- **Probar estrategias.** Compará resultados históricos con comisiones y configurá el stop loss. El bot local permite seguir rankings por volumen y configurar avisos por Telegram o ChatGPT Dots.

## Ver la cuenta IOL desde la terminal local

La demo pública se puede explorar sin cuenta. Identifica los datos de Data912 y los precios de ejemplo. **Para consultar tu saldo, posiciones y movimientos necesitás una cuenta de [InvertirOnline](https://www.invertironline.com/) y la terminal local.**

1. Seguí la [guía de instalación](docs/terminal-local.md) y abrí [Wiel en tu equipo](http://127.0.0.1:3000).
2. Pulsá **Vincular IOL**, iniciá sesión en IOL y elegí **Solo lectura**.
3. Volvé a Wiel y activá **Cartera IOL** en el chat. Probá «¿Cuál es mi saldo?» o «¿Cuánto ganamos hoy?». La variación diaria es una estimación sobre las posiciones actuales.

## Integración MCP

El **MCP oficial de IOL** proporciona datos de mercado y de tu cuenta autorizada. El **MCP público de Wiel** permite analizar activos y simular operaciones desde Claude, ChatGPT, Gemini o Antigravity sin acceder a tu cartera. Para controlar el bot simulado desde otro asistente, usá el [MCP local para Windows](backend/app/mcp_server/local_terminal.md) y confirmá los cambios en tu equipo.

## Tecnologías y estructura

Next.js, React y TypeScript para la interfaz. Python, FastAPI, PostgreSQL y FastMCP para los datos y las herramientas. Gemini en Vertex AI para texto y voz. GitHub Actions publica la web en GitHub Pages y la API en Google Cloud Run.

```text
.
├── frontend/src/       Interfaz, gráficos y chat
├── backend/
│   ├── app/            API, asistente, MCP y simulación
│   └── db/             Esquema de PostgreSQL
├── docs/               Guías de uso e integración
├── infra/terraform/    Infraestructura en Google Cloud
└── .github/workflows/  Despliegues automáticos
```


### Riesgo opcional en Trading System

En **Riesgo simulado**, los dos controles comienzan apagados. Solo afectan al libro virtual de Wiel y no envían órdenes al broker. El margen aislado 2× financia la mitad del nominal de nuevas compras de acciones y mantiene el tope por operación. No cobra intereses. Si la posición agota su margen, se liquida en el modelo sin afectar al resto del efectivo.

La compra de opciones es manual en cualquier modo. Se muestran calls y puts de GGAL en pesos de la cadena de IOL. Un lote de acciones representa 100 unidades según [BYMA](https://www.byma.com.ar/productos/productos-financieros/opciones). Se paga la oferta más la comisión y se valúa a la demanda. No se financian primas, no se venden opciones en descubierto y no se modela profundidad. Al vencimiento se simula una liquidación en efectivo por valor intrínseco con el último precio de GGAL de los cinco minutos previos. Si falta ese dato se espera una nueva consulta. Desactivar un control conserva las posiciones abiertas y su seguimiento.

Margen y primas comparten un máximo del 10% del capital inicial de cada moneda, ARS 1.000.000 y USD 1.000. Las pérdidas cerradas consumen presupuesto sin compensarse con ganancias y el costo de posiciones abiertas ocupa reserva. Si las pérdidas de prueba cerradas más las abiertas alcanzan ese 10%, o el PnL total de una moneda cae un 10% del capital inicial, se bloquean las compras del monitor en ambos mercados, incluidas las manuales y confirmadas. Las salidas siguen disponibles. El bloqueo se guarda en simulation.json y no se reinicia al reconfigurar el bot. Los límites se evalúan con precios observados y no garantizan el resultado de otras posiciones abiertas.

### Cortos en el simulador local

En Trading System, la opción **Solo cortos simulados** requiere que la cartera local esté vacía. La sesión dura 50 minutos por defecto y admite hasta diez posiciones por mercado. Utiliza velas de un minuto, volumen de las últimas 15 velas y puntajes ponderados de MACD/DEA, dirección, Bollinger, volumen relativo, impulso y RSI. La señal de mercado requiere al menos diez símbolos con datos, mayoría en baja y variación media negativa. El activo debe estar en el top 10 por volumen con tendencia bajista y superar el umbral. Los cupos sin señal quedan libres.

El bot explora estrategias elegibles y ajusta la prioridad por resultados del activo, estrategia y combinación. Cada diez cierres puede combinar pesos de estrategias si hay al menos tres con resultados. Si se habilita margen, el décimo cupo de Argentina usa hasta 2× y el de Estados Unidos hasta 3× dentro del presupuesto de riesgo. La cobertura usa precios observados, con stop y seguimiento del mínimo. Los resultados no incluyen costos de préstamo ni garantizan que el broker permita la operación. No se envían órdenes a IOL.
