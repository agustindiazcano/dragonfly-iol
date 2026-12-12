'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Compass } from 'lucide-react';
import { useTour } from './TourProvider';
import { TOURS, tourMs } from './tours';

/** Botón «Recorrido» del menú: lanza cualquiera de los tres recorridos sobre la app real. */
export function TourMenu() {
  const { start } = useTour();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);

  return (
    <span ref={box} className="relative inline-block">
      <button
        type="button"
        data-tour="nav-tour"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] text-[13px] font-semibold text-[#c2afff] hover:bg-[#b8a0ff]/15 transition cursor-pointer"
      >
        <Compass className="w-3.5 h-3.5" />
        <span>Recorrido</span>
      </button>
      {open && (
        <div role="menu" aria-label="Recorridos guiados"
          className="absolute right-0 top-full z-40 mt-2 w-72 rounded-xl border border-white/15 bg-[#0b1020] p-1.5 text-left shadow-2xl">
          {TOURS.map((t) => (
            <button key={t.id} type="button" role="menuitem" onClick={() => { setOpen(false); start(t.id); }}
              className="block w-full rounded-lg px-3 py-2 text-left hover:bg-white/10 cursor-pointer">
              <span className="block text-[13px] font-bold text-white">{t.label}</span>
              <span className="block text-[11.5px] text-[#afbdd1]">≈ {Math.round(tourMs(t) / 1000)} s · {t.blurb}</span>
            </button>
          ))}
          <Link href="/recorrido" onClick={() => setOpen(false)} className="block rounded-lg px-3 py-2 text-[12px] text-[#8ee0ff] hover:bg-white/10">
            Ver la página del recorrido
          </Link>
        </div>
      )}
    </span>
  );
}
