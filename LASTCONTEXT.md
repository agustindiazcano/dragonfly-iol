# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Se agregó **Cuenta IOL** a la terminal de Balta. Muestra posiciones, efectivo disponible T0 y valor total para Argentina y Estados Unidos, con actualización manual.

## Decisiones
- FastAPI consulta `get_portfolio` en el MCP oficial de IOL. Next.js presenta los datos mediante una ruta local del servidor.
- El botón Vincular IOL inicia OAuth desde la terminal local. Elegir Solo lectura en IOL. Los tokens se guardan en el backend local.
- Se verificaron TypeScript, la redirección OAuth y los modelos con respuestas reales de ambas carteras obtenidas desde Codex.
- La cuenta IOL se muestra en una pestaña separada de las posiciones de simulación.

## Próximos pasos
Completar el consentimiento OAuth y verificar la consulta de cartera con la cuenta de demo. Continuar con las tareas pendientes en `PENDING.md`.
