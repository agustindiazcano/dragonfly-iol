# Planificación de Wiel

## 1. Visión
App de inversiones con un **sistema de trading autónomo en el backend**. El backend consume datos de mercado (Argentina y USA), decide y ejecuta órdenes vía **InvertirOnline (IOL)**, tanto por su **MCP** como por su **API REST**. El frontend (Next.js) muestra portfolio, señales, órdenes y estado del bot.

## 2. Arquitectura

```
Frontend (Next.js + TS)
        │ REST / SSE
Backend (FastAPI)
 ├─ API HTTP (portfolio, órdenes, estado del bot)
 ├─ Motor de trading autónomo (worker)
 │    ├─ Ingesta de datos de mercado (AR + USA)
 │    ├─ Estrategias → señales
 │    ├─ Gestión de riesgo (límites, stop, tamaño de posición)
 │    └─ Ejecución de órdenes
 ├─ Cliente IOL (MCP + API REST)
 └─ Proveedores de datos (BYMA, Alpaca, ...)
Infra: Google Cloud (Cloud Run / Secret Manager) con Terraform, CI/CD en GitHub Actions
```

## 3. Integración con InvertirOnline

| Vía | Uso | Notas |
|---|---|---|
| MCP de IOL | Consultas y operaciones desde el agente | Fuente principal acordada |
| [API REST v2 de IOL](https://api-sandbox.invertironline.com/) | Cotizaciones, series históricas, estado de cuenta, órdenes | Documentación marcada como **BETA**: los endpoints pueden cambiar. Tiene sandbox |
| WebSocket de IOL | Streaming de puntas / market data | ⚠️ **No hay documentación oficial pública.** Un proyecto de terceros ([arbitraje_screener](https://github.com/mique01/arbitraje_screener)) menciona `wss://stream-marketdata.invertironline.com` (hasta 25 tickers por conexión, heartbeat de 15 s) y existe el cliente no oficial [pyIol2](https://github.com/ezeprimo/pyIol2). **Hay que confirmarlo con IOL antes de depender de esto.** |

**¿Hay websocket?** Aparentemente sí, pero no está documentado oficialmente. Plan: arrancar con polling REST y tratar el websocket como mejora una vez confirmado con soporte de IOL.

## 4. Datos financieros: recomendación

### Argentina (BYMA)

| Opción | Tipo | Ventajas | Contras | Recomendación |
|---|---|---|---|---|
| IOL (REST / WS) | Broker | Ya la usamos para operar; precios consistentes con las órdenes | WS sin documentar | 🟢 **Fuente principal** |
| [BYMA Open Data](https://github.com/franco-lamas/PyOBD) (no oficial) | Gratis, sin clave | Acciones, CEDEARs, bonos, índices, históricos | Diferido (~15 min), sin documentación oficial, puede cambiar | 🟡 Respaldo / históricos |
| [APIs oficiales de BYMA](https://www.byma.com.ar/en/byma-apis) | Oficial | Datos oficiales | Varias requieren homologación o ser agente miembro | ⚪ Evaluar más adelante |

### USA

| Opción | Tiempo real | Costo aprox. | Recomendación |
|---|---|---|---|
| **Alpaca** | Gratis: solo IEX, 30 símbolos por WebSocket. Pago (~$99/mes): SIP completo | $0 – $99/mes | 🟢 **Recomendado**: tiene datos + paper trading gratis para probar el bot |
| Finnhub | WebSocket gratis (uso personal) | $0 en free tier | 🟡 Alternativa; revisar licencia comercial |
| Massive (ex Polygon.io) | Real time desde plan Advanced | ~$199/mes | ⚪ Si se necesita profundidad de mercado |

Fuente de precios: comparativas de terceros ([geekflare](https://geekflare.com/guides/best-stock-market-api/), [apiscout](https://apiscout.dev/guides/best-stock-market-financial-apis-2026)). **Verificar precios y límites en cada proveedor antes de contratar.**

### Pendiente de investigar
Primary/Matriz y Matba Rofex (derivados y futuros) no se pudieron verificar en esta búsqueda.

## 5. Sistema de trading autónomo

| Componente | Responsabilidad |
|---|---|
| Ingesta | Normaliza datos de IOL, BYMA y Alpaca a un formato común |
| Estrategias | Generan señales de compra/venta |
| Riesgo | Límite por posición, pérdida máxima diaria, stop loss, kill switch |
| Ejecución | Envía órdenes a IOL, controla estados y reintentos |
| Auditoría | Registro de cada decisión y orden |

**Reglas de seguridad (sin tests, por lo tanto críticas):**
- Arrancar en **modo simulación / paper trading** (sandbox de IOL y paper de Alpaca).
- Kill switch manual y límites duros de monto por orden y por día.
- Pasar a dinero real solo con aprobación explícita.
- Credenciales solo en Secret Manager / GitHub Secrets.

## 6. Infraestructura
- Google Cloud con Terraform en `infra/`.
- El motor autónomo corre como proceso continuo (worker), no como request HTTP.
- GitHub Actions para build y deploy.
- Sin tests, por decisión del equipo.

## 7. Fases

| Fase | Objetivo | Prioridad |
|---|---|---|
| 1 | Esqueleto de front y back | 🔴 |
| 2 | Cliente IOL (REST + MCP) en sandbox | 🟡 |
| 3 | Ingesta de datos AR y USA | 🟡 |
| 4 | Motor de trading en simulación + gestión de riesgo | 🟢 |
| 5 | Terraform + GitHub Actions + deploy | 🟢 |
| 6 | Operación con dinero real (con aprobación) | ⚪ |
