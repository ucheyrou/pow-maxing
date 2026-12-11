import { useMemo, useState } from 'react';
import type { Grille, IdStation } from '../types/contrats';
import { TYPES_NEIGE } from '../types/contrats';
import { NEIGE, categorieDanger, couleurQualite, encreQualite, metres, nomOrientation, nomStation } from '../donnees/format';
import { dangerSuppose, type Instant } from './donneesCarte';

interface Case { a: number; o: number; alt: number; q: number; n: number; d: number | null }
const R = 116;
const R0 = 15;
/** Pente à laquelle on juge le danger d'une case : celle où partent la plupart des avalanches de skieurs. */
const PENTE_REPERE = 35;

/** Index de créneau dans grille.json pour une date et une heure, ou null si la grille ne les couvre pas. */
export function creneauGrille(g: Grille | null, t: Instant): number | null {
  if (!g?.jours || !g.heures) return null;
  const j = g.jours.indexOf(t.date);
  const h = g.heures.indexOf(t.h);
  return j < 0 || h < 0 ? null : j * g.heures.length + h;
}

function lireCases(g: Grille, creneau: number, station: IdStation | 'toutes', fiable: boolean): Case[] | null {
  const [nS, nA, nO, nP] = [g.stations.length, g.altitudes.length, g.orientations.length, g.pentes?.length ?? 0];
  if (g.q.length < (creneau + 1) * nS * nA * nO) return null;
  const stations = station === 'toutes' ? g.stations.map((_, i) => i) : [g.stations.indexOf(station)];
  if (stations.some((s) => s < 0)) return null;
  const avecDanger = nP > 0 && (g.d?.length ?? 0) >= (creneau + 1) * nA * nO * nP;
  const ip = avecDanger ? Math.max(0, g.pentes.findIndex((p) => p >= PENTE_REPERE)) : 0;
  const cases: Case[] = [];
  for (let a = 0; a < nA; a++) for (let o = 0; o < nO; o++) {
    const ks = stations.map((s) => ((creneau * nS + s) * nA + a) * nO + o);
    const voix = new Map<number, number>();
    ks.forEach((k) => voix.set(g.n[k], (voix.get(g.n[k]) ?? 0) + 1));
    cases.push({
      a, o, alt: g.altitudes[a],
      q: ks.reduce((s, k) => s + g.q[k], 0) / ks.length,
      n: [...voix].sort((x, y) => y[1] - x[1])[0][0],
      d: avecDanger ? Math.max(g.d[((creneau * nA + a) * nO + o) * nP + ip], fiable ? 0 : dangerSuppose(PENTE_REPERE)) : null,
    });
  }
  return cases;
}

const pol = (deg: number, r: number): string => `${(r * Math.sin((deg * Math.PI) / 180)).toFixed(2)},${(-r * Math.cos((deg * Math.PI) / 180)).toFixed(2)}`;

export function Rose({ grille, station, t, fiable }: { grille: Grille | null; station: IdStation | 'toutes'; t: Instant; fiable: boolean }) {
  const [vise, setVise] = useState<[number, number] | null>(null);
  const creneau = creneauGrille(grille, t);
  const cases = useMemo(() => (grille && creneau !== null ? lireCases(grille, creneau, station, fiable) : null), [grille, creneau, station, fiable]);
  const lieu = station === 'toutes' ? 'les 3 Vallées' : nomStation(station);
  if (!grille || !cases) return <p className="cx-vide">La neige par altitude et par versant n'est pas disponible pour ce créneau.</p>;

  const nA = grille.altitudes.length;
  const w = (R - R0) / nA;
  const mieux = cases.filter((c) => TYPES_NEIGE[c.n] !== 'insuffisante').reduce<Case | null>((m, c) => (!m || c.q > m.q ? c : m), null);
  const lue = vise ? cases.find((c) => c.a === vise[0] && c.o === vise[1]) ?? mieux : mieux;
  const secteur = (c: Case) => {
    const ext = R - c.a * w;
    const int = ext - w;
    const deg = c.o * 45;
    return `M${pol(deg - 22.5, ext)} A${ext},${ext} 0 0 1 ${pol(deg + 22.5, ext)} L${pol(deg + 22.5, int)} A${int},${int} 0 0 0 ${pol(deg - 22.5, int)} Z`;
  };

  return (
    <div className="rose">
      <svg viewBox="-138 -138 276 276" role="img" aria-label={`Qualité de neige à ${lieu} selon l'altitude et le versant${mieux ? `. Meilleure : versant ${nomOrientation(grille.orientations[mieux.o])} vers ${metres(mieux.alt)}` : ''}`} onPointerLeave={() => setVise(null)}>
        {cases.map((c) => (
          <path
            key={`${c.a}-${c.o}`} d={secteur(c)} className="rose__case"
            fill={couleurQualite(c.q)}
            onPointerEnter={() => setVise([c.a, c.o])} onPointerDown={() => setVise([c.a, c.o])}
          />
        ))}
        {/* Une altitude sur deux : toutes ne tiendraient pas. */}
        {cases.filter((c) => grille.orientations[c.o] === 'S' && c.a % 2 === 0).map((c) => (
          <text key={c.a} x="0" y={R - (c.a + 0.5) * w + 3.2} className="rose__alt" fill={encreQualite(c.q)}>{c.alt}</text>
        ))}
        {grille.orientations.map((o, i) => {
          const [x, y] = pol(i * 45, R + 13).split(',');
          return <text key={o} x={x} y={Number(y) + 4.5} className={`rose__dir${o.length === 1 ? ' rose__dir--fort' : ''}`}>{o}</text>;
        })}
        {lue && <path d={secteur(lue)} className="rose__vise" />}
      </svg>
      <div className="rose__lecture" aria-live="polite">
        {lue ? (
          <>
            <p className="rose__titre">{vise ? '' : 'Le mieux : '}{vise ? `Versant ${nomOrientation(grille.orientations[lue.o])}` : `versant ${nomOrientation(grille.orientations[lue.o])}`}, {metres(lue.alt)}</p>
            <p><strong className="chiffre rose__note" style={{ background: couleurQualite(lue.q), color: encreQualite(lue.q) }}>{Math.round(lue.q)}</strong> {NEIGE[TYPES_NEIGE[lue.n]]?.nom ?? 'Neige inconnue'}</p>
            <p className="rose__danger">{lue.d === null ? 'Danger non calculé' : `Danger ${categorieDanger(lue.d).nom.toLowerCase()} dans une pente à ${PENTE_REPERE}°`}</p>
          </>
        ) : (
          <>
            <p className="rose__titre">Trop peu de neige partout à ce créneau</p>
          </>
        )}
        <p className="rose__aide">Une montagne vue d'en haut : le sommet au centre, la vallée au bord.</p>
      </div>
    </div>
  );
}
