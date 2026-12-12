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
