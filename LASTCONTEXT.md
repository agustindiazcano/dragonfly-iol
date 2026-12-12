# LASTCONTEXT

Resumen de lo último que se hizo. Se reescribe al terminar cada tarea.

## Última tarea
Implementación de **minimización real estilo macOS Dock** en `frontend/`:
- `TerminalContext.tsx`: estado `minimizedPanels` con `minimizePanel`, `restorePanel` e `isPanelMinimized`.
- `Providers.tsx`: `MinimizedDock` flotante en la parte inferior central (Liquid Glass) que aparece cuando hay paneles minimizados y permite restaurarlos con un clic.
- Todos los paneles (`Watchlist`, `ChartPanel`, `OrderTicket`, `OrderBook`, `PortfolioLedger`, `TradingSystemView` Velas y Trading Bot) salen físicamente de la grilla al minimizarse para no dejar cajas estiradas vacías.

## Decisiones
- `npx tsc --noEmit` verificado con código de salida `0`.
- `npm run dev` sigue corriendo en `http://localhost:3000`.

## Próximos pasos
Ver `PENDING.md`: inicializar `backend/` con FastAPI e integrar el MCP de InvertirOnline.
