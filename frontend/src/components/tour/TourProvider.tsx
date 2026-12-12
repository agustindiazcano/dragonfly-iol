'use client';

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { TourOverlay } from './TourOverlay';
import { TOURS, tourMs, type Step, type Target, type TourId } from './tours';

/** Cuánto del paso se considera «vuelo» de Wieli: el reloj de lectura arranca con este adelanto. */
const FLIGHT_NOMINAL_MS = 900;
const FIND_TIMEOUT_MS = 4000;
const MAX_CONSECUTIVE_SKIPS = 3;
const DEMO_KEY = 'wiel.tour.demo';

/**
 * Seguridad: el recorrido SOLO aprieta navegación y vistas de solo lectura. Estas palabras en el
 * texto visible, el aria-label o el title bloquean el clic (Wieli igual señala el botón).
 */
const DENY_CLICK = /vend|cerrar todo|cerrar posic|encend|iniciar bot|pausar|apagar|compr|confirm|enviar|simular|borrar|elimin|desconect|conectar|guardar|vincular|autoriz|cancelar|salir|sesi[oó]n|aplicar|habilitar|activar|restaurar|nuevo chat|hablar|detener|reanudar|renovar|probar/i;
const CLICKABLE = 'a[href], button, summary, [role="switch"], [role="tab"]';

export type TourSpeed = 1 | 1.25 | 1.5;

type TourContextValue = {
  active: boolean;
  start: (id: TourId) => void;
  stop: () => void;
  /** Modo demostración: la terminal real sin cuenta, rotulada DEMO / PAPER. */
  demo: boolean;
  setDemo: (on: boolean) => void;
};

const TourContext = createContext<TourContextValue | null>(null);

export function useTour(): TourContextValue {
  const ctx = useContext(TourContext);
  if (!ctx) throw new Error('useTour debe usarse dentro de TourProvider');
  return ctx;
}

const normalize = (path: string) => (path.length > 1 ? path.replace(/\/$/, '') : path) || '/';
const prefersReducedMotion = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function visible(el: Element): boolean {
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return false;
  const style = getComputedStyle(el);
  return style.visibility !== 'hidden' && style.display !== 'none';
}

/** Primer candidato (en orden) que exista, sea visible y contenga el texto pedido. */
function findTarget(targets: Target[]): HTMLElement | null {
  for (const t of targets) {
    const needle = t.text?.toLowerCase();
    for (const el of Array.from(document.querySelectorAll<HTMLElement>(t.css))) {
      if (needle && !(el.textContent ?? '').toLowerCase().includes(needle)) continue;
      if (visible(el)) return el;
    }
  }
  return null;
}

/** Punto donde Wieli apoya la mano: el centro, o la esquina superior izquierda en elementos grandes. */
function pointOf(rect: DOMRect): { x: number; y: number } {
  return { x: rect.left + Math.min(rect.width / 2, 90), y: rect.top + Math.min(rect.height / 2, 30) };
}

function canClick(el: HTMLElement): boolean {
  if (!el.matches(CLICKABLE)) return false;
  if (el instanceof HTMLButtonElement && (el.disabled || el.type === 'submit')) return false;
  if (el.getAttribute('aria-disabled') === 'true') return false;
  // El title no cuenta: es una ayuda larga («Hablar con el Agente IA») y no describe la acción del botón.
  const label = `${el.textContent ?? ''} ${el.getAttribute('aria-label') ?? ''}`;
  if (DENY_CLICK.test(label)) return false;
  if (el instanceof HTMLAnchorElement) {
    const href = el.getAttribute('href') ?? '';
    if (!href.startsWith('/') && !href.startsWith('#')) return false;
  }
  return true;
}

export function TourProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState<{ tourId: TourId; index: number } | null>(null);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState<TourSpeed>(1);
  const [finished, setFinished] = useState(false);
  const [sub, setSub] = useState('');
  const [notice, setNotice] = useState('');
  const [clock, setClock] = useState(0);
  const [pressKey, setPressKey] = useState(0);
  const [pressing, setPressing] = useState(false);
  const [nonce, setNonce] = useState(0);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [demo, setDemoState] = useState(false);

  const pathRef = useRef('/');
  const runRef = useRef(0);
  const playingRef = useRef(true);
  const speedRef = useRef<TourSpeed>(1);
  const armedRef = useRef(false);
  const clockRef = useRef(0);
  const skipsRef = useRef(0);
  const targetEl = useRef<HTMLElement | null>(null);
  const targetsRef = useRef<Target[]>([]);
  const cleanups = useRef<Array<() => void>>([]);
  const drawerWasOpen = useRef(false);
  const forceRef = useRef(false);
  const wieliRef = useRef<HTMLDivElement | null>(null);
  const ringRef = useRef<HTMLDivElement | null>(null);
  const sessionRef = useRef(session);
  sessionRef.current = session;
  pathRef.current = normalize(pathname);
  playingRef.current = playing;
  speedRef.current = speed;

  const tour = session ? TOURS.find((t) => t.id === session.tourId) ?? null : null;
  const step: Step | null = tour && session ? tour.steps[session.index] ?? null : null;

  useEffect(() => {
    try { setDemoState(sessionStorage.getItem(DEMO_KEY) === '1'); } catch { /* sin storage */ }
  }, []);

  const setDemo = useCallback((on: boolean) => {
    setDemoState(on);
    try { if (on) sessionStorage.setItem(DEMO_KEY, '1'); else sessionStorage.removeItem(DEMO_KEY); } catch { /* sin storage */ }
  }, []);

  const runCleanups = useCallback(() => {
    const list = cleanups.current;
    cleanups.current = [];
    list.forEach((fn) => { try { fn(); } catch { /* el elemento ya no existe */ } });
  }, []);

  const stop = useCallback(() => {
    runRef.current += 1;
    runCleanups();
    targetEl.current = null;
    armedRef.current = false;
    if (!drawerWasOpen.current) document.querySelector<HTMLElement>('[data-tour="agent-close"]')?.click();
    setSession(null);
    setFinished(false);
    setNotice('');
    setPressing(false);
  }, [runCleanups]);

  const start = useCallback((id: TourId) => {
    if (!sessionRef.current) drawerWasOpen.current = !!document.querySelector('aside[aria-label="Agente Wiel"]');
    runRef.current += 1;
    runCleanups();
    skipsRef.current = 0;
    clockRef.current = 0;
    armedRef.current = false;
    forceRef.current = true;
    setClock(0);
    setFinished(false);
    setNotice('');
    setPlaying(true);
    setSession({ tourId: id, index: 0 });
    setNonce((n) => n + 1);
  }, [runCleanups]);

  const goTo = useCallback((index: number) => {
    const current = sessionRef.current;
    if (!current) return;
    const total = TOURS.find((t) => t.id === current.tourId)?.steps.length ?? 0;
    const next = Math.max(0, Math.min(total - 1, index));
    runCleanups();
    clockRef.current = 0;
    armedRef.current = false;
    forceRef.current = true;
    setClock(0);
    setFinished(false);
    setNotice('');
    setSession({ tourId: current.tourId, index: next });
    setNonce((n) => n + 1);
  }, [runCleanups]);

  const togglePlay = useCallback(() => {
    const current = sessionRef.current;
    if (!current) return;
    if (finished) { start(current.tourId); return; }
    if (playingRef.current) { setPlaying(false); return; }
    // Al reanudar se repite el paso actual: la app pudo cambiar mientras estaba en pausa.
    setNotice('');
    setPlaying(true);
    goTo(current.index);
  }, [finished, goTo, start]);

  // Ejecución de un paso: navegar, localizar el elemento real, volar hasta él y actuar.
  useEffect(() => {
    if (!session || !tour || !step) return;
    const id = ++runRef.current;
    const alive = () => runRef.current === id;
    const reduced = prefersReducedMotion();
    const wait = async (ms: number) => { await sleep(reduced ? Math.min(ms, 60) : ms / speedRef.current); };

    const waitUntil = async (test: () => boolean, timeout: number): Promise<boolean> => {
      const limit = Date.now() + timeout;
      while (alive() && Date.now() < limit) {
        if (test()) return true;
        await sleep(100);
      }
      return alive() && test();
    };

    (async () => {
      setSub(step.sub);
      setNotice('');
      targetEl.current = null;
      targetsRef.current = step.targets;

      if (pathRef.current !== step.route) {
        router.push(step.route);
        if (!(await waitUntil(() => pathRef.current === step.route, 8000)) || !alive()) return;
        await sleep(350);
      }

      let el = await (async () => {
        let found: HTMLElement | null = null;
        await waitUntil(() => { found = findTarget(step.targets); return !!found; }, FIND_TIMEOUT_MS);
        return found as HTMLElement | null;
      })();
      if (!alive()) return;

      if (!el) {
        if (step.softSub) {
          setSub(step.softSub);
          armedRef.current = true;
          clockRef.current = FLIGHT_NOMINAL_MS;
          return;
        }
        skipsRef.current += 1;
        if (skipsRef.current >= MAX_CONSECUTIVE_SKIPS) {
          setPlaying(false);
          setSub('No encuentro esta parte de la app. Iniciá sesión o usá el modo demostración desde /recorrido y probá de nuevo.');
          setNotice('Recorrido detenido');
          return;
        }
        // Paso saltado: el elemento no apareció a tiempo.
        const last = tour.steps.length - 1;
        if (session.index < last) goTo(session.index + 1); else { setFinished(true); setPlaying(false); }
        return;
      }
      skipsRef.current = 0;

      // Llevar el elemento a la vista y esperar a que termine el desplazamiento.
      targetEl.current = el;
      el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: reduced ? 'auto' : 'smooth' });
      let lastTop = -1;
      for (let i = 0; i < 14 && alive(); i += 1) {
        await sleep(90);
        const top = el.getBoundingClientRect().top;
        if (Math.abs(top - lastTop) < 0.5) break;
        lastTop = top;
      }
      if (!alive()) return;

      // Esperar a que Wieli llegue (la animación la hace el bucle de cuadros).
      await waitUntil(() => {
        const w = wieliRef.current;
        if (!w || !el) return true;
        const r = el.getBoundingClientRect();
        const p = pointOf(r);
        const cx = Number(w.dataset.x ?? '0');
        const cy = Number(w.dataset.y ?? '0');
        return Math.hypot(p.x - cx, p.y - cy) < 6;
      }, 2200);
      if (!alive()) return;
      await wait(250);
      if (!alive()) return;
      // Si la persona pausó durante el vuelo, no se actúa hasta que reanude (salvo salto manual).
      while (alive() && !playingRef.current && !forceRef.current) await sleep(100);
      if (!alive()) return;
      forceRef.current = false;

      el = findTarget(step.targets) ?? el;
      targetEl.current = el;
      armedRef.current = true;
      clockRef.current = FLIGHT_NOMINAL_MS;

      if (step.action === 'click') {
        if (canClick(el)) {
          setPressKey((k) => k + 1);
          setPressing(true);
          await wait(260);
          if (!alive()) return;
          el.click();
          setPressing(false);
          if (step.after) {
            const dest = step.after;
            const arrived = await waitUntil(() => pathRef.current === dest, 5000);
            if (!arrived && alive()) router.push(dest);
          }
        } else {
          setNotice('Solo señalamos este botón: el recorrido no lo aprieta.');
        }
      } else if (step.action === 'type' && el instanceof HTMLInputElement && step.typeText) {
        const input = el;
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
        const write = (text: string) => { setter?.call(input, text); input.dispatchEvent(new Event('input', { bubbles: true })); };
        cleanups.current.push(() => write(''));
        input.focus({ preventScroll: true });
        await wait(300);
        for (let i = 1; i <= step.typeText.length && alive(); i += 1) {
          write(step.typeText.slice(0, i));
          await sleep(reduced ? 0 : 55 / speedRef.current);
        }
        setNotice('Ejemplo escrito a modo de demostración: no se envía.');
      }
    })();

    return () => { runRef.current += 1; };
    // goTo y router son estables; el paso se vuelve a ejecutar solo al cambiar índice, recorrido o nonce.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.tourId, session?.index, nonce]);

  // Reloj de lectura: avanza el paso solo mientras se reproduce y Wieli ya llegó.
  useEffect(() => {
    if (!session || !tour || !step) return;
    const timer = setInterval(() => {
      if (!playingRef.current || !armedRef.current || sessionRef.current?.tourId !== session.tourId) return;
      clockRef.current += 100 * speedRef.current;
      setClock(clockRef.current);
      if (clockRef.current >= step.ms) {
        armedRef.current = false;
        if (session.index < tour.steps.length - 1) goTo(session.index + 1);
        else { setFinished(true); setPlaying(false); }
      }
    }, 100);
    return () => clearInterval(timer);
  }, [session, tour, step, goTo]);

  // Wieli y el aro de resalto siguen al elemento real (scroll, resize y re-render incluidos).
  useEffect(() => {
    if (!session) return;
    let raf = 0;
    let last = performance.now();
    let refind = 0;
    const reduced = prefersReducedMotion();
    const pos = { x: window.innerWidth - 120, y: window.innerHeight - 120, init: false };
    const frame = (now: number) => {
      const dt = Math.min(64, now - last);
      last = now;
      let el = targetEl.current;
      if (el && !el.isConnected && now - refind > 400) { refind = now; el = findTarget(targetsRef.current); targetEl.current = el; }
      const w = wieliRef.current;
      const ring = ringRef.current;
      const drawer = !!document.querySelector('aside[aria-label="Agente Wiel"]');
      if (drawer !== drawerOpenRef.current) { drawerOpenRef.current = drawer; setDrawerOpen(drawer); }
      if (el && el.isConnected && w) {
        const r = el.getBoundingClientRect();
        const p = pointOf(r);
        const k = reduced || !pos.init ? 1 : 1 - Math.exp(-dt / 190);
        pos.x += (p.x - pos.x) * k;
        pos.y += (p.y - pos.y) * k;
        pos.init = true;
        const moving = Math.hypot(p.x - pos.x, p.y - pos.y) > 8;
        w.style.transform = `translate(${pos.x.toFixed(1)}px, ${pos.y.toFixed(1)}px)`;
        w.dataset.x = String(pos.x);
        w.dataset.y = String(pos.y);
        w.dataset.moving = moving ? '1' : '0';
        w.style.opacity = '1';
        if (ring) {
          ring.style.opacity = '1';
          ring.style.transform = `translate(${r.left - 5}px, ${r.top - 5}px)`;
          ring.style.width = `${r.width + 10}px`;
          ring.style.height = `${r.height + 10}px`;
        }
      } else {
        if (ring) ring.style.opacity = '0';
        if (w) {
          // Sin objetivo (paso narrado sin elemento): Wieli espera abajo a la izquierda del centro.
          const px = window.innerWidth / 2 - 220;
          const py = window.innerHeight - 190;
          pos.x += (px - pos.x) * (reduced ? 1 : 0.08);
          pos.y += (py - pos.y) * (reduced ? 1 : 0.08);
          pos.init = true;
          w.style.transform = `translate(${pos.x.toFixed(1)}px, ${pos.y.toFixed(1)}px)`;
          w.dataset.x = String(pos.x);
          w.dataset.y = String(pos.y);
          w.dataset.moving = '0';
          w.style.opacity = '1';
        }
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [session]);
  const drawerOpenRef = useRef(false);

  // La persona toma el control: cualquier clic o tecla real pausa el recorrido sin dejar nada colgado.
  useEffect(() => {
    if (!session) return;
    const inOverlay = (target: EventTarget | null) => target instanceof Element && !!target.closest('[data-tour-ui]');
    const onPointer = (e: PointerEvent) => {
      if (!e.isTrusted || inOverlay(e.target)) return;
      if (playingRef.current) { setPlaying(false); setNotice('Recorrido en pausa: tomaste el control. Tocá ▶ para retomar.'); }
    };
    const onKey = (e: KeyboardEvent) => {
      if (!e.isTrusted) return;
      const typing = e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
      if (e.key === 'Escape') { stop(); return; }
      if (inOverlay(e.target) && e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      if (!typing && e.key === 'ArrowRight') { e.preventDefault(); setPlaying(false); goTo((sessionRef.current?.index ?? 0) + 1); return; }
      if (!typing && e.key === 'ArrowLeft') { e.preventDefault(); setPlaying(false); goTo((sessionRef.current?.index ?? 0) - 1); return; }
      if (!['Shift', 'Control', 'Alt', 'Meta', 'Tab'].includes(e.key) && playingRef.current) {
        setPlaying(false);
        setNotice('Recorrido en pausa: tomaste el control. Tocá ▶ para retomar.');
      }
    };
    document.addEventListener('pointerdown', onPointer, true);
    document.addEventListener('keydown', onKey, true);
    return () => {
      document.removeEventListener('pointerdown', onPointer, true);
      document.removeEventListener('keydown', onKey, true);
    };
  }, [session, stop, goTo]);

  // Al desmontar (cierre de pestaña o recarga) no queda nada pendiente.
  useEffect(() => () => { runRef.current += 1; }, []);

  const value = useMemo<TourContextValue>(() => ({ active: !!session, start, stop, demo, setDemo }), [session, start, stop, demo, setDemo]);

  const total = tour ? tourMs(tour) : 0;
  const before = tour && session ? tour.steps.slice(0, session.index).reduce((sum, s) => sum + s.ms, 0) : 0;
  const elapsed = finished ? total : Math.min(total, before + Math.min(clock, step?.ms ?? 0));

  return (
    <TourContext.Provider value={value}>
      {children}
      {session && tour && step && (
        <TourOverlay
          tour={tour}
          index={session.index}
          sub={sub}
          notice={notice}
          playing={playing}
          finished={finished}
          speed={speed}
          elapsedMs={elapsed}
          totalMs={total}
          pressing={pressing}
          pressKey={pressKey}
          drawerOpen={drawerOpen}
          wieliRef={wieliRef}
          ringRef={ringRef}
          onTogglePlay={togglePlay}
          onPrev={() => { setPlaying(false); goTo(session.index - 1); }}
          onNext={() => { setPlaying(false); goTo(session.index + 1); }}
          onStop={stop}
          onSpeed={setSpeed}
          onChoose={start}
        />
      )}
      {demo && <DemoBadge />}
    </TourContext.Provider>
  );
}

function DemoBadge() {
  const { setDemo } = useContext(TourContext) as TourContextValue;
  const router = useRouter();
  const pathname = usePathname();
  const [hasSession, setHasSession] = useState(true);
  useEffect(() => {
    try { setHasSession(!!localStorage.getItem('wiel.auth.v1')); } catch { setHasSession(false); }
  }, [pathname]);
  if (hasSession || pathname.startsWith('/recorrido') || pathname.startsWith('/mcp')) return null;
  return (
    <div data-tour-ui className="fixed bottom-3 left-3 z-[115] flex items-center gap-2 rounded-full bg-amber-300 px-3 py-1.5 text-[12px] font-bold text-[#1a1300] shadow-lg">
      DEMO / PAPER · datos simulados
      <button type="button" className="underline cursor-pointer" onClick={() => { setDemo(false); router.push('/recorrido'); }}>
        Salir de la demo
      </button>
    </div>
  );
}
