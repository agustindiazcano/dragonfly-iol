# LASTCONTEXT

## Documentación del sitio

El README enlaza la demo, el simulador y el MCP. La instalación, el bot y la configuración de clientes están en [la guía técnica](docs/terminal-local.md). La cuenta IOL requiere autorización local de solo lectura. Se conserva el seguimiento de la verificación de la cuenta y las alertas.

## Chat de texto, biblioteca y simulación

Gemini 3.5 Flash responde y Flash Lite valida la entrada antes de crear historial. Las guías de IOL y la landing MCP tienen enlaces fijos. Los importes de saldo T0 y la variación estimada de las tenencias actuales se calculan en el navegador local con autorización. La voz usa Gemini Live y valida transcripciones para herramientas e historial, sin filtrar previamente el audio.

En el chat se confirma cada cambio del simulador por activo durante 60 segundos. El monitor del bot local es independiente. «Apagar bot» pausa entradas y stops y cancela propuestas. «Vender todo» cierra las posiciones simuladas de ese monitor al último precio disponible, aunque esté desactualizado. No modifica órdenes IOL. El MCP HTTP público sigue sin acceso privado. Consultar backend/app/mcp_server/local_terminal.md para control local.

Verificar el despliegue de Pages y Cloud Run, la cuenta local autorizada y los canales de alertas. Sin órdenes reales, cambios de permisos ni suites nuevas.
