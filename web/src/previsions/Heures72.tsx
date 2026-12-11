import { useMemo } from 'react';
import { metres, orientationDepuisDegres } from '../donnees/format';
import type { HoraireMeteo, IdNiveau, IdStation, MeteoStation } from '../types/contrats';
import type { Modele } from './calculs';
import { jourBref, nombreFr, parisParties } from './calculs';
import { COULEUR_NIVEAU, ENCRE, ENCRE_2, GRILLE, ORDRE_NIVEAUX } from './couleurs';
import { Annonce, CleLegende, Infobulle, Legende, graduations, plafond, useCurseur, useLargeur } from './graphiques';
import type { LigneTip } from './graphiques';
import { Manque } from './Section';

const fmt = (v: number, dec = 0) => nombreFr(v, dec);

export function Heures72({ modele, station }: { modele: Modele; station: IdStation }) {
  const ms = modele.meteoStation(station);
  const h = ms?.horaire;
  if (!ms || !h || (h.temps?.length ?? 0) < 2) return <Manque>La prévision heure par heure de cette station est indisponible.</Manque>;
  return <Graphe72 ms={ms} h={h} />;
}

function Graphe72({ ms, h }: { ms: MeteoStation; h: HoraireMeteo }) {
  const [ref, largeur] = useLargeur();
  const N = h.temps.length;

  const g = { gauche: 44, droite: 10, jours: 22, titre: 20, ecart: 8, bas: 24 };
  const panneaux = [
    { id: 'temp', h: 112 }, { id: 'neige', h: 62 }, { id: 'vent', h: 76 }, { id: 'iso', h: 86 },
  ] as const;
  const tops: Record<string, number> = {};
  let cursor = g.jours;
  panneaux.forEach((p) => { tops[p.id] = cursor + g.titre; cursor += g.titre + p.h + g.ecart; });
  const hauteur = cursor - g.ecart + g.bas;
  const bas = hauteur - g.bas;

  const pas = N > 1 ? (largeur - g.gauche - g.droite) / (N - 1) : 0;
  const x = (i: number) => g.gauche + i * pas;
  const indexDepuisX = (px: number) => (pas > 0 ? Math.max(0, Math.min(N - 1, Math.round((px - g.gauche) / pas))) : null);
  const { i: actif, props } = useCurseur(N, indexDepuisX);

  const parties = useMemo(() => h.temps.map(parisParties), [h]);

  const nuit = (hr: number) => hr >= 18 || hr < 8;
  const nuits: [number, number][] = [];
  parties.forEach((p, i) => {
    if (!nuit(p.heure)) return;
    const dernier = nuits[nuits.length - 1];
    if (dernier && dernier[1] === i - 1) dernier[1] = i; else nuits.push([i, i]);
  });
  const segments: { date: string; de: number; a: number }[] = [];
  parties.forEach((p, i) => {
    const s = segments[segments.length - 1];
    if (s && s.date === p.date) s.a = i; else segments.push({ date: p.date, de: i, a: i });
  });
  const minuits = parties.map((p, i) => (p.heure === 0 ? i : -1)).filter((i) => i >= 0);

  const alt = (k: IdNiveau) => ms.niveaux.find((n) => n.id === k)?.alt;
  const chemin = (vals: (number | null | undefined)[], y: (v: number) => number) => {
    let d = '';
    vals.forEach((v, i) => { if (typeof v === 'number' && Number.isFinite(v)) d += `${d && vals[i - 1] !== undefined && typeof vals[i - 1] === 'number' ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; });
    return d;
  };

  // Échelles
  const tAll = ORDRE_NIVEAUX.flatMap((k) => h.t[k] ?? []).filter((v) => typeof v === 'number');
  const tLo = Math.floor(Math.min(...tAll) - 1), tHi = Math.ceil(Math.max(...tAll) + 1);
  const tTicks = graduations(tLo, tHi, 4);
  const yT = (v: number) => tops.temp + panneaux[0].h * (1 - (v - tLo) / (tHi - tLo || 1));

  const nMax = Math.max(0, ...ORDRE_NIVEAUX.flatMap((k) => h.neige_cm[k] ?? []));
  const nTop = plafond(Math.max(nMax, 0.5), 2);
  const nTicks = graduations(0, nTop, 2);
  const yN = (v: number) => tops.neige + panneaux[1].h * (1 - v / nTop);
  const totalHaut = (h.neige_cm.haut ?? []).reduce((a, b) => a + (b || 0), 0);

  const vTop = plafond(Math.max(10, ...(h.rafales_kmh ?? []), ...(h.vent_kmh ?? [])), 4);
  const vTicks = graduations(0, vTop, 3);
  const yV = (v: number) => tops.vent + panneaux[2].h * (1 - v / vTop);

  const alts = ORDRE_NIVEAUX.map(alt).filter((a): a is number => typeof a === 'number');
  const isoVals = (h.iso0 ?? []).filter((v) => typeof v === 'number');
  const iLo = Math.floor((Math.min(...isoVals, ...alts) - 150) / 100) * 100;
  const iHi = Math.ceil((Math.max(...isoVals, ...alts) + 150) / 100) * 100;
  const iTicks = graduations(iLo, iHi, 3);
  const yI = (v: number) => tops.iso + panneaux[3].h * (1 - (v - iLo) / (iHi - iLo || 1));

  const echelleTick = pas * 6 >= 40 ? 6 : 12;

  const tips = (i: number): LigneTip[] => {
    const l: LigneTip[] = [];
    ORDRE_NIVEAUX.forEach((k) => l.push({ couleur: COULEUR_NIVEAU[k], etiquette: `température, ${alt(k) ? metres(alt(k)!) : k}`, valeur: `${fmt(h.t[k]?.[i] ?? NaN, 1)}°` }));
    const chutes = ORDRE_NIVEAUX.map((k) => ({ k, v: h.neige_cm[k]?.[i] ?? 0 }));
    if (chutes.every((c) => c.v < 0.05)) l.push({ etiquette: 'neige', valeur: '0 cm' });
    else chutes.forEach((c) => l.push({ couleur: COULEUR_NIVEAU[c.k], etiquette: `neige, ${alt(c.k) ? metres(alt(c.k)!) : c.k}`, valeur: `${fmt(c.v, 1)} cm` }));
    l.push({ couleur: ENCRE, etiquette: `vent, de ${orientationDepuisDegres(h.vent_dir?.[i] ?? 0)}`, valeur: `${Math.round(h.vent_kmh[i])} km/h` });
    l.push({ couleur: ENCRE_2, tirets: true, etiquette: 'rafales', valeur: `${Math.round(h.rafales_kmh[i])} km/h` });
    l.push({ etiquette: 'isotherme 0 °C', valeur: metres(h.iso0[i]) });
    return l;
  };
  const titreTip = (i: number) => `${jourBref(parties[i].date)}, ${parties[i].heure} h`;

  return (
    <div className="prev-graphe prev-graphe--72" ref={ref}>
      <Legende>
        {ORDRE_NIVEAUX.map((k) => <CleLegende key={k} couleur={COULEUR_NIVEAU[k]} texte={`${alt(k) ? metres(alt(k)!) : k}, ${k}`} />)}
        <li className="prev-legende__item"><span className="prev-nuit-cle" aria-hidden="true" /><span>Nuit, de 18 h à 8 h</span></li>
      </Legende>
      {largeur > 0 && (
        <svg width={largeur} height={hauteur} className="prev-svg" role="group" aria-label="Prévision heure par heure sur 72 heures : température, neige, vent, isotherme zéro. Flèches gauche et droite pour parcourir les heures." {...props}>
          {/* nuit */}
          {nuits.map(([a, b], k) => (
            <rect key={k} x={Math.max(g.gauche, x(a) - pas / 2)} y={g.jours} width={Math.min(largeur - g.droite, x(b) + pas / 2) - Math.max(g.gauche, x(a) - pas / 2)} height={bas - g.jours} fill="#edf2f7" />
          ))}
          {/* jours */}
          {minuits.map((i) => <line key={i} x1={x(i)} x2={x(i)} y1={4} y2={bas} stroke="#9fb2c4" strokeWidth="1" />)}
          {segments.map((s) => {
            const w = x(s.a) - x(s.de);
            return w > 36 ? <text key={s.date} x={(x(s.de) + x(s.a)) / 2} y={14} textAnchor="middle" className="prev-svg__jour">{jourBref(s.date)}</text> : null;
          })}

          {/* titres */}
          <text x={g.gauche} y={tops.temp - 7} className="prev-svg__titre">Température, °C</text>
          <text x={g.gauche} y={tops.neige - 7} className="prev-svg__titre">Neige, cm par heure <tspan className="prev-svg__aux" display={largeur > 460 ? undefined : 'none'}>total {fmt(totalHaut, totalHaut < 10 ? 1 : 0)} cm à {alt('haut') ? metres(alt('haut')!) : 'haute altitude'}</tspan></text>
          <text x={g.gauche} y={tops.vent - 7} className="prev-svg__titre">Vent et rafales, km/h <tspan className="prev-svg__aux" display={largeur > 520 ? undefined : 'none'}>trait plein : vent, tirets : rafales</tspan></text>
          <text x={g.gauche} y={tops.iso - 7} className="prev-svg__titre">Isotherme 0 °C, m <tspan className="prev-svg__aux" display={largeur > 520 ? undefined : 'none'}>altitude au-dessus de laquelle il gèle</tspan></text>

          {/* grilles */}
          {tTicks.map((t) => <g key={`t${t}`}><line x1={g.gauche} x2={largeur - g.droite} y1={yT(t)} y2={yT(t)} stroke={t === 0 ? '#8aa0b4' : GRILLE} strokeWidth="1" /><text x={g.gauche - 6} y={yT(t) + 4} textAnchor="end" className="prev-svg__tick">{fmt(t)}</text></g>)}
          {nTicks.map((t) => <g key={`n${t}`}><line x1={g.gauche} x2={largeur - g.droite} y1={yN(t)} y2={yN(t)} stroke={t === 0 ? '#c4d2de' : GRILLE} strokeWidth="1" /><text x={g.gauche - 6} y={yN(t) + 4} textAnchor="end" className="prev-svg__tick">{fmt(t, nTop < 2 ? 1 : 0)}</text></g>)}
          {vTicks.map((t) => <g key={`v${t}`}><line x1={g.gauche} x2={largeur - g.droite} y1={yV(t)} y2={yV(t)} stroke={t === 0 ? '#c4d2de' : GRILLE} strokeWidth="1" /><text x={g.gauche - 6} y={yV(t) + 4} textAnchor="end" className="prev-svg__tick">{fmt(t)}</text></g>)}
          {iTicks.map((t) => <g key={`i${t}`}><line x1={g.gauche} x2={largeur - g.droite} y1={yI(t)} y2={yI(t)} stroke={GRILLE} strokeWidth="1" /><text x={g.gauche - 6} y={yI(t) + 4} textAnchor="end" className="prev-svg__tick">{fmt(t)}</text></g>)}

          {/* températures */}
          {[...ORDRE_NIVEAUX].reverse().map((k) => <path key={k} d={chemin(h.t[k] ?? [], yT)} fill="none" stroke={COULEUR_NIVEAU[k]} strokeWidth="2" strokeLinejoin="round" />)}
          {/* neige */}
          {nMax < 0.05 && <text x={(g.gauche + largeur - g.droite) / 2} y={tops.neige + panneaux[1].h / 2 - 6} textAnchor="middle" className="prev-svg__aux">Pas de chute prévue sur 72 h</text>}
          {[...ORDRE_NIVEAUX].reverse().map((k) => <path key={k} d={chemin(h.neige_cm[k] ?? [], yN)} fill="none" stroke={COULEUR_NIVEAU[k]} strokeWidth="2" strokeLinejoin="round" />)}
          {/* vent */}
          <path d={chemin(h.rafales_kmh, yV)} fill="none" stroke={ENCRE_2} strokeWidth="1.8" strokeDasharray="5 3" />
          <path d={chemin(h.vent_kmh, yV)} fill="none" stroke={ENCRE} strokeWidth="2" strokeLinejoin="round" />
          {/* isotherme et altitudes des niveaux */}
          {ORDRE_NIVEAUX.map((k) => alt(k) !== undefined && (
            <g key={k}>
              <line x1={g.gauche} x2={largeur - g.droite} y1={yI(alt(k)!)} y2={yI(alt(k)!)} stroke={COULEUR_NIVEAU[k]} strokeWidth="1" opacity="0.8" />
              <text x={largeur - g.droite - 2} y={yI(alt(k)!) - 4} textAnchor="end" className="prev-svg__tick prev-svg__halo">{metres(alt(k)!)}</text>
            </g>
          ))}
          <path d={chemin(h.iso0, yI)} fill="none" stroke={ENCRE} strokeWidth="2" strokeLinejoin="round" />

          {/* axe des heures */}
          {parties.map((p, i) => p.heure % echelleTick === 0 && i > 0 && i < N - 1 ? (
            <g key={i}><line x1={x(i)} x2={x(i)} y1={bas} y2={bas + 4} stroke="#9fb2c4" /><text x={x(i)} y={bas + 16} textAnchor="middle" className="prev-svg__tick">{p.heure} h</text></g>
          ) : null)}

          {/* curseur */}
          {actif !== null && (
            <g>
              <line x1={x(actif)} x2={x(actif)} y1={g.jours} y2={bas} stroke={ENCRE} strokeWidth="1" />
              {ORDRE_NIVEAUX.map((k) => typeof h.t[k]?.[actif] === 'number' && <circle key={`t${k}`} cx={x(actif)} cy={yT(h.t[k][actif])} r="4" fill={COULEUR_NIVEAU[k]} stroke="#fff" strokeWidth="2" />)}
              <circle cx={x(actif)} cy={yV(h.vent_kmh[actif])} r="4" fill={ENCRE} stroke="#fff" strokeWidth="2" />
              <circle cx={x(actif)} cy={yI(h.iso0[actif])} r="4" fill={ENCRE} stroke="#fff" strokeWidth="2" />
            </g>
          )}
        </svg>
      )}
      {actif !== null && largeur > 0 && <Infobulle x={x(actif)} largeur={largeur} titre={titreTip(actif)} lignes={tips(actif)} />}
      <Annonce texte={actif === null ? '' : `${titreTip(actif)} : ${tips(actif).map((l) => `${l.etiquette} ${l.valeur}`).join(', ')}`} />
      <details className="prev-tableau">
        <summary>Afficher les valeurs heure par heure en tableau</summary>
        <div className="prev-tableau__defile" tabIndex={0} role="region" aria-label="Tableau des valeurs heure par heure">
          <table>
            <thead>
              <tr>
                <th scope="col">Heure</th>
                {ORDRE_NIVEAUX.map((k) => <th key={`t${k}`} scope="col">T° {alt(k) ? metres(alt(k)!) : k}</th>)}
                {ORDRE_NIVEAUX.map((k) => <th key={`n${k}`} scope="col">Neige {alt(k) ? metres(alt(k)!) : k}</th>)}
                <th scope="col">Vent</th><th scope="col">Rafales</th><th scope="col">Iso 0 °C</th>
              </tr>
            </thead>
            <tbody>
              {parties.map((p, i) => (
                <tr key={i}>
                  <th scope="row">{jourBref(p.date)} {p.heure} h</th>
                  {ORDRE_NIVEAUX.map((k) => <td key={`t${k}`}>{fmt(h.t[k]?.[i] ?? NaN, 1)}°</td>)}
                  {ORDRE_NIVEAUX.map((k) => <td key={`n${k}`}>{fmt(h.neige_cm[k]?.[i] ?? NaN, 1)} cm</td>)}
                  <td>{Math.round(h.vent_kmh[i])} km/h</td><td>{Math.round(h.rafales_kmh[i])} km/h</td><td>{metres(h.iso0[i])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
