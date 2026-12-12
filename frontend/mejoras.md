# Catálogo Extenso de Mejoras Visuales UI/UX · Wield Frontend

> **Objetivo:** Elevar el diseño de **Wield** (`frontend/`) hacia una estética **macOS Sequoia / Dark Fintech institucional**, elegante, no genérica y **100% ligera de correr** (CSS + React/Tailwind puro, sin dependencias WebGL/Three.js pesadas).  
> **Estado:** Documento de propuesta y diseño. Pendiente de confirmación antes de aplicar cambios en código.

---

## 1. Fuentes Reales Investigadas y Verificadas

| Plataforma | URLs Verificadas | Qué aportan a Wield |
|---|---|---|
| **Figma Community · Apple macOS 27 UI Kit** | `https://www.figma.com/community/file/1651309434229735362/macos-27` | Liquid Glass (`blur(24px–28px) saturate(185%)`), biseles especulares `inset 0 1px 0`, bordes `0.5px`, `SF Pro` + `tabular-nums`, radios concéntricos. |
| **Figma Community · FrontDEX Trading Kit** | `https://www.figma.com/community/file/1081520624421222872` | Superficies oscuras `#0B0E14` / `#12161C`, jerarquía de order book, profundidad de puntas y paneles modulares de trading. |
| **React Bits** | `https://reactbits.dev/components/spotlight-card`<br>`https://reactbits.dev/animations/star-border`<br>`https://reactbits.dev/animations/glare-hover`<br>`https://reactbits.dev/animations/magnet`<br>`https://reactbits.dev/components/dock`<br>`https://reactbits.dev/text-animations/count-up`<br>`https://reactbits.dev/text-animations/shiny-text` | `SpotlightCard` (CSS vars sin re-renders), `StarBorder` (borde luminoso por CSS), `GlareHover`, `Magnet` en botones flotantes, `Dock` con escala por proximidad, `CountUp` y `ShinyText`. |
| **Magic UI** | `https://magicui.design/docs/components/shimmer-button`<br>`https://magicui.design/docs/components/border-beam`<br>`https://magicui.design/docs/components/number-ticker`<br>`https://magicui.design/docs/components/bento-grid`<br>`https://magicui.design/docs/components/marquee`<br>`https://magicui.design/docs/components/dot-pattern`<br>`https://magicui.design/docs/components/animated-list` | `ShimmerButton` (destello diagonal en CTAs), `BorderBeam` (trazo luminoso en tarjeta focal), `NumberTicker`, `BentoGrid`, `Marquee` con máscara lateral, `DotPattern` SVG y `AnimatedList`. |
| **Aceternity UI** | `https://ui.aceternity.com/components/moving-border`<br>`https://ui.aceternity.com/components/hover-border-gradient`<br>`https://ui.aceternity.com/components/floating-dock`<br>`https://ui.aceternity.com/components/spotlight`<br>`https://ui.aceternity.com/components/glowing-effect` | `HoverBorderGradient` (anillo degradado en hover para botones píldora), `MovingBorder`, `GlowingEffect` por proximidad y `Spotlight` SVG. |
| **Uiverse** | `https://uiverse.io/buttons`<br>`https://uiverse.io/toggle-switches`<br>`https://uiverse.io/elijahgummer/`<br>`https://uiverse.io/adamgiebl/`<br>`https://uiverse.io/Pradeepsaranbishnoi/` | *Shimmer Glassmorphism Glow Button* (sheen inclinado `-13deg` al hacer hover), *Dark Glassmorphism Pill CTA*, *Segmented Toggle* con cápsula activa y *Glassmorphism Micro-Badges*. |
| **Tremor** | `https://www.tremor.so/docs/ui/card`<br>`https://www.tremor.so/docs/ui/badge`<br>`https://www.tremor.so/docs/ui/button`<br>`https://www.tremor.so/docs/ui/table`<br>`https://www.tremor.so/docs/visualizations/spark-chart`<br>`https://blocks.tremor.so/blocks/kpi-cards` | Patrón de badges semánticos con ring (`dark:bg-emerald-400/10 dark:text-emerald-400 dark:ring-emerald-400/20`), `SparkAreaChart` sin ejes, KPI cards y tablas financieras `tabular-nums`. |
| **shadcn/ui** | `https://ui.shadcn.com/docs/components/button`<br>`https://ui.shadcn.com/docs/components/badge`<br>`https://ui.shadcn.com/docs/components/data-table`<br>`https://ui.shadcn.com/blocks` | Variantes de botón (`default`, `secondary`, `outline`, `ghost`, `destructive`), `TableHead` limpio y tokens `.dark` consistentes. |

---

## 2. Rediseño Completo del Sistema de Botones (Prioridad Alta)

Actualmente muchos botones comparten estilos planos similares. Se propone una **jerarquía de 6 familias de botones** elegantes y diferenciadas:

1. **Botón Primario de Ejecución (`ShimmerBuyButton` / `ShimmerSellButton`)** — *Basado en Magic UI `ShimmerButton` + Uiverse `elijahgummer`*:
   - **Dónde:** `OrderTicket.tsx` (*Comprar / Vender*) y `TradingSystemView.tsx` (*Activar Bot / Ejecutar*).
   - **Mejora:** Gradiente vertical sutil + borde interno especular `inset 0 1px 0 rgba(255,255,255,0.35)` + haz de luz diagonal (`skew(-13deg)`) que barre suavemente al hacer hover + estado de carga (`loading` spinner inline) y feedback táctil `active:scale-[0.98]`.
2. **Botón Cápsula con Borde Gradiente (`HoverBorderGradientButton`)** — *Basado en Aceternity UI `HoverBorderGradient` + Uiverse Pill CTA*:
   - **Dónde:** `Header.tsx` (*Trading System* y *Agente*), `BentoSummary.tsx` (*Abrir Trading System*).
   - **Mejora:** Fondo oscuro translúcido `rgba(255,255,255,0.05)` con `backdrop-blur-md`, borde que ilumina un gradiente cian/violeta en hover y micro-elevación `-translate-y-px`.
3. **Botones de Herramientas Rápidas (`MagnetToolButton`)** — *Basado en React Bits `Magnet` + shadcn `ghost/outline`*:
   - **Dónde:** Barra de 8 herramientas de `ChartPanel.tsx` (*Comparar*, *Alerta*, *Calcular*, *Agente*, *Órdenes*, *Historial*, *Cartera*, *Fondos*).
   - **Mejora:** Tarjetas-botón compactas con icono dentro de un recuadro `28x28px` tintado (`bg-sky-400/10 text-sky-400`), etiqueta nítida y micro-atracción al cursor sin re-renders.
4. **Segmented Controls Deslizantes (`GlassSegmentedControl`)** — *Basado en Uiverse Dark Segmented Toggle + macOS HIG*:
   - **Dónde:** `Header.tsx` (navegación), `Watchlist.tsx` (*Todos / Merval / Bolsa USA / ETF / Opciones*), `ChartPanel.tsx` (`5m` a `1D`), `OrderTicket.tsx` (*Comprar / Vender* y `25%–100%`), `PortfolioLedger.tsx`.
   - **Mejora:** Pista empotrada `bg-black/40 border-white/[0.08] p-[3px]` con pastilla activa elevada (`bg-white/[0.14] shadow-[0_2px_8px_rgba(0,0,0,0.35),inset_0_1px_0_rgba(255,255,255,0.22)]`).
5. **Botones Semáforo y de Ventana (`TrafficLightMinimize` / `IconActionButton`)** — *Basado en Figma macOS 27*:
   - **Dónde:** Todos los encabezados de panel y subgráficos.
   - **Mejora:** Reemplazar texto largo (`Minimizar`) por un botón compacto estilo macOS (`22x22px` o cápsula discreta con icono `-` / `⤢` que se revela al hover) para limpiar ruido visual en los headers.
6. **Botón Flotante Agente IA (`BorderBeamAgentPill`)** — *Basado en Magic UI `BorderBeam` + React Bits `ShinyText`*:
   - **Dónde:** Esquina inferior derecha (`Providers.tsx`) y `TradingSystemView.tsx`.
   - **Mejora:** Píldora flotante con haz rotatorio sutil en el borde, punto de pulso violeta y texto con brillo metálico `ShinyText` en hover.

---

## 3. Lista Extensa de Mejoras Visuales por Sector

### A. Atmósfera, Fondo y Textura Global (`globals.css` + `Providers.tsx`)
1. **DotPattern con máscara radial** (*Magic UI `DotPattern`*): Añadir una grilla de micro-puntos SVG (`opacity: 0.14`, desvanecida con `mask-image: radial-gradient(ellipse at center, black 35%, transparent 80%)`) sobre el fondo oscuro para dar precisión técnica tipo terminal institucional sin recargar la GPU.
2. **Noise Overlay anti-banding**: Mantener textura SVG fractal (`opacity: 0.025`) para evitar bandas de color en monitores OLED.
3. **Máscara de desvanecimiento en `TickerTape.tsx`** (*Magic UI `Marquee`*): Aplicar `mask-image: linear-gradient(to right, transparent, black 6%, black 94%, transparent)` para que las acciones aparezcan y desaparezcan suavemente en los bordes izquierdo y derecho.
4. **Respeto estricto a `prefers-reduced-motion` y `prefers-reduced-transparency`**: Desactivar animaciones de marquee, shimmer y aurora si el usuario prefiere movimiento reducido.

### B. Barra Superior (`Header.tsx`)
5. **Menu Bar más compacta y limpia**: Reducir altura vertical, agrupar navegación en un `GlassSegmentedControl` único, convertir `MEP $ ...` en un micro-badge *Tremor* (`bg-white/[0.04] border-white/10`) y usar `HoverBorderGradientButton` para *Trading System* y *Agente*.
6. **Indicador de fuentes en vivo con popover discreto**: Al pasar el cursor por `En vivo`, mostrar qué fuentes están respondiendo (`Data912`, `Yahoo`, `IOL`, `Finnhub WS`) con puntos de estado verde/gris.

### C. Bento Hero Strip (`BentoSummary.tsx`)
7. **Micro-sparklines SVG en las tarjetas KPI** (*Tremor `SparkAreaChart`*): Agregar un área suave degradada bajo el minigráfico de *Patrimonio Total* y *Mayor Suba 24 h*.
8. **Badges semánticos con Ring** (*Tremor `Badge`*): Reemplazar porcentajes sueltos por cápsulas `bg-emerald-400/10 text-emerald-400 ring-1 ring-emerald-400/20` (subas) y `bg-rose-400/10 text-rose-400 ring-1 ring-rose-400/20` (bajas).
9. **Efecto `GlareHover` sutil en la tarjeta de Patrimonio** (*React Bits*): Reflejo diagonal suave al mover el mouse sobre la tarjeta principal.

### D. Lista de Seguimiento (`Watchlist.tsx`)
10. **Filas con indicador lateral activo**: En lugar de pintar todo el fondo fuerte, usar barra vertical azul/cian de `3px` a la izquierda del activo seleccionado + fondo sutil `bg-white/[0.08]`.
11. **Sparklines con área degradada (`<linearGradient>`)**: Agregar relleno degradado suave debajo de cada sparkline SVG (`emerald` si sube, `rose` si baja) estilo Apple Stocks.
12. **Buscador estilo Spotlight (`⌘F` / lupa)**: Input con icono `Search` a la izquierda y botón `×` limpio para limpiar búsqueda.

### E. Gráfico Principal (`ChartPanel.tsx`) y `TradingSystemView.tsx`
13. **Leyenda flotante estilo TradingView / Binance dentro del canvas**: En lugar de texto plano encima del canvas, mostrar chips translúcidos (`bg-black/40 border-white/10 rounded-md px-2 py-0.5`) con `O`, `H`, `L`, `C` coloreados dinámicamente según si la vela es alcista o bajista.
14. **Botones de temporalidad y zoom en barra unificada**: Agrupar `5m · 15m · 1h · 4h · 1D` y `+ / - / Reset` en píldoras macOS contiguas con separador `1px`.
15. **Cuadros de indicadores con barra de progreso visual**:
    - En la tarjeta **RSI (14)**: agregar una barra horizontal de `0 a 100` con zonas marcadas (`0–30` verde, `30–70` neutro, `70–100` rojo) y marcador móvil de la posición actual.
    - En la tarjeta **Bollinger %B**: barra visual mostrando dónde está el precio entre Banda Inferior (`0%`) y Banda Superior (`100%`).
    - En **Señal del Sistema**: medidor visual de score (`-100` a `+100`) y badge `Tremor` de veredicto.
16. **AnimatedList en el Registro del Bot** (*Magic UI `AnimatedList`*): Transición suave de entrada (`translateY(-6px) -> 0`, `opacity 0 -> 1`) cuando llega una nueva señal del bot.

### F. Ticket de Orden (`OrderTicket.tsx`) y Libro (`OrderBook.tsx`)
17. **Selector Buy / Sell con color semántico activo**: Al elegir *Comprar*, la pastilla activa toma tinte esmeralda (`bg-emerald-500/20 text-emerald-300 border-emerald-400/35`); al elegir *Vender*, tinte rosa (`bg-rose-500/20 text-rose-300 border-rose-400/35`).
18. **Quick-fill pills integradas**: Botones `25%`, `50%`, `75%`, `100%` con estilo minimalista mono (`font-mono text-[11px]`) pegados debajo del input de Cantidad.
19. **OrderBook estilo FrontDEX**: Separador central mostrando el **Spread** exacto (`Ask - Bid` en valor y `%`) entre las 3 puntas vendedoras y las 3 puntas compradoras, con barras de profundidad de bordes redondeados a la izquierda.

### G. Tablas de Cartera (`PortfolioLedger.tsx`) y Modales (`Modals.tsx` / `AgentDrawer.tsx`)
20. **Tabla estilo `shadcn/ui` + `Tremor`**: Quitar líneas verticales, usar `font-mono tabular-nums` en montos, badges con ring en columna `24 h`, botón `Eliminar` tipo `ghost destructive` (`hover:bg-rose-500/15 hover:text-rose-400`) y empty-state elegante con icono SVG y texto guía.
21. **AgentDrawer estilo macOS Sheet**: Cabecera con avatar luminoso del Agente, chips de sugerencias con estilo `Glassmorphism Pill` (`hover:border-violet-400/40`) y burbujas de chat con mejor contraste tipográfico.

---

## 4. Plan de Ejecución Sugerido (Fácil de Correr, Cero Bloat)

1. **Fase A (Sistema de Botones y Primitivas CSS)**: Definir las 6 familias de botones (`ShimmerButton`, `HoverBorderGradient`, `GlassSegmented`, `MagnetButton`, `IconPill`) y `DotPattern` + `SparkArea` en CSS/componentes reutilizables.
2. **Fase B (Header, TickerTape, BentoSummary y Watchlist)**: Aplicar nuevos botones, máscara lateral del marquee, badges *Tremor* y sparklines con relleno degradado.
3. **Fase C (OrderTicket, OrderBook, ChartPanel y PortfolioLedger)**: Aplicar Buy/Sell semántico, barra de Spread en OrderBook, botones de herramientas mejorados y tabla limpia.
4. **Fase D (TradingSystemView)**: Agregar barras visuales en cuadros de RSI / %B / Score, botones Shimmer en el Bot y animación de log.

> **Impacto en rendimiento:** 0 dependencias nuevas pesadas, 0 WebGL, 100% compatible con `npm run dev` y `npm run build` actuales.
