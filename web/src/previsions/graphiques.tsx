import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import type { KeyboardEvent, PointerEvent, ReactNode, RefObject } from 'react';

/** Outils communs aux graphiques SVG maison : mesure de la largeur, curseur souris-clavier, infobulle, graduations. */

export function useLargeur(): [RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement | null>(null);
  const [l, setL] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setL(Math.floor(el.getBoundingClientRect().width));
    const o = new ResizeObserver(() => setL(Math.floor(el.getBoundingClientRect().width)));
    o.observe(el);
    return () => o.disconnect();
  }, []);
  return [ref, l];
}

/** Curseur : le pointeur, les flèches du clavier et le toucher donnent tous un index de donnée. */
export function useCurseur(n: number, indexDepuisX: (x: number) => number | null) {
  const [i, setI] = useState<number | null>(null);
  const depuisPointeur = useCallback((e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    setI(indexDepuisX(e.clientX - r.left));
  }, [indexDepuisX]);
  const props = {
    tabIndex: 0,
    onPointerMove: depuisPointeur,
    onPointerDown: depuisPointeur,
    onPointerLeave: () => setI(null),
    onFocus: () => setI((v) => v ?? 0),
    onBlur: () => setI(null),
    onKeyDown: (e: KeyboardEvent<SVGSVGElement>) => {
      const pas = e.shiftKey ? 6 : 1;
      if (e.key === 'ArrowRight') setI((v) => Math.min(n - 1, (v ?? -1) + pas));
      else if (e.key === 'ArrowLeft') setI((v) => Math.max(0, (v ?? n) - pas));
      else if (e.key === 'Home') setI(0);
      else if (e.key === 'End') setI(n - 1);
      else if (e.key === 'Escape') setI(null);
      else return;
      e.preventDefault();
    },
  };
  return { i, props };
}

export interface LigneTip {
  /** couleur de la clé (trait court) ; absente = pas de clé */
  couleur?: string;
  tirets?: boolean;
  etiquette: string;
  valeur: string;
}

/** Infobulle HTML : la valeur d'abord, le nom ensuite. Texte inséré par React, donc échappé. */
export function Infobulle({ x, largeur, titre, lignes }: { x: number; largeur: number; titre: string; lignes: LigneTip[] }) {
  const droite = x > largeur * 0.58;
  return (
    <div className="prev-tip" style={{ left: x, transform: `translateX(${droite ? 'calc(-100% - 12px)' : '12px'})` }} role="presentation">
      <div className="prev-tip__titre">{titre}</div>
      {lignes.map((l, k) => (
        <div className="prev-tip__ligne" key={k}>
          {l.couleur ? (
            <svg width="14" height="8" aria-hidden="true"><line x1="0" y1="4" x2="14" y2="4" stroke={l.couleur} strokeWidth="2.5" strokeLinecap="round" strokeDasharray={l.tirets ? '4 3' : undefined} /></svg>
          ) : <span className="prev-tip__vide" />}
          <span className="prev-tip__val chiffre">{l.valeur}</span>
          <span className="prev-tip__nom">{l.etiquette}</span>
        </div>
      ))}
    </div>
  );
}

/** Annonce pour lecteurs d'écran : même contenu que l'infobulle. */
export function Annonce({ texte }: { texte: string }) {
  return <div className="sr" aria-live="polite" role="status">{texte}</div>;
}

/** Graduations « rondes » entre min et max. */
export function graduations(min: number, max: number, cible = 4): number[] {
  const etendue = max - min || 1;
  const brut = etendue / cible;
  const p = 10 ** Math.floor(Math.log10(brut));
  const f = brut / p;
  const pas = (f < 1.5 ? 1 : f < 3.2 ? 2 : f < 7 ? 5 : 10) * p;
  const out: number[] = [];
  for (let v = Math.ceil(min / pas - 1e-9) * pas; v <= max + 1e-9; v += pas) out.push(Math.round(v * 1e6) / 1e6);
  return out;
}
export const plafond = (max: number, cible = 4): number => {
  const g = graduations(0, Math.max(max, 1), cible);
  const pas = g.length > 1 ? g[1] - g[0] : 1;
  return Math.max(g[g.length - 1], Math.ceil(max / pas) * pas);
};

export function Legende({ children }: { children: ReactNode }) {
  return <ul className="prev-legende">{children}</ul>;
}
export function CleLegende({ couleur, tirets, forme, texte }: { couleur: string; tirets?: boolean; forme?: 'rond' | 'carre' | 'losange' | 'triangle'; texte: string }) {
  return (
    <li className="prev-legende__item">
      <svg width="22" height="12" aria-hidden="true">
        <line x1="0" y1="6" x2="22" y2="6" stroke={couleur} strokeWidth="2.5" strokeLinecap="round" strokeDasharray={tirets ? '5 3' : undefined} />
        {forme && <Marque forme={forme} x={11} y={6} couleur={couleur} r={3.6} />}
      </svg>
      <span>{texte}</span>
    </li>
  );
}

/** Marqueur de série : la forme est un second codage, utile quand la teinte seule ne suffit pas. */
export function Marque({ forme, x, y, couleur, r = 4 }: { forme: 'rond' | 'carre' | 'losange' | 'triangle'; x: number; y: number; couleur: string; r?: number }) {
  const attr = { fill: couleur, stroke: '#fff', strokeWidth: 2, paintOrder: 'stroke' as const };
  if (forme === 'carre') return <rect x={x - r} y={y - r} width={2 * r} height={2 * r} rx="1" {...attr} />;
  if (forme === 'losange') return <path d={`M${x} ${y - r * 1.3}L${x + r * 1.3} ${y}L${x} ${y + r * 1.3}L${x - r * 1.3} ${y}Z`} {...attr} />;
  if (forme === 'triangle') return <path d={`M${x} ${y - r * 1.2}L${x + r * 1.2} ${y + r}L${x - r * 1.2} ${y + r}Z`} {...attr} />;
  return <circle cx={x} cy={y} r={r} {...attr} />;
}
