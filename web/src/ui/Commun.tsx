import type { CSSProperties } from 'react';
import type { Orientation, TypeNeige } from '../types/contrats';
import { NEIGE, ORIENTATIONS, categorieBera, categorieDanger, couleurQualite, encreQualite, motQualite, nomOrientation } from '../donnees/format';
import './commun.css';

/** Indice de danger : couleur officielle + chiffre, jamais la couleur seule. */
export function PastilleDanger({ indice, taille = 'm', avecNom = false }: { indice: number; taille?: 's' | 'm' | 'l'; avecNom?: boolean }) {
  const c = categorieDanger(indice);
  return (
    <span className={`danger danger--${taille}`} title={`Danger ${c.nom.toLowerCase()} (${Math.round(indice)} sur 100)`}>
      <span className="danger__pastille chiffre" style={{ background: c.couleur, color: c.encre }}>{c.rang}</span>
      {avecNom && <span className="danger__nom">{c.nom}</span>}
      <span className="sr">Danger {c.nom.toLowerCase()}, indice {Math.round(indice)} sur 100</span>
    </span>
  );
}

/** Niveau BERA officiel, 1 à 5, en losange comme sur les panneaux. */
export function NiveauBera({ niveau, taille = 'm' }: { niveau: number; taille?: 's' | 'm' | 'l' }) {
  const c = categorieBera(niveau);
  return (
    <span className={`bera bera--${taille}`} title={`Risque d'avalanche ${niveau} sur 5 : ${c.nom.toLowerCase()}`}>
      <span className="bera__losange" style={{ background: c.couleur }} />
      <span className="bera__chiffre chiffre" style={{ color: c.encre }}>{niveau}</span>
      <span className="sr">Risque d'avalanche {niveau} sur 5, {c.nom.toLowerCase()}</span>
    </span>
  );
}

export function ScoreNeige({ q, taille = 'm' }: { q: number; taille?: 's' | 'm' | 'l' }) {
  return (
    <span className={`score score--${taille} chiffre`} style={{ background: couleurQualite(q), color: encreQualite(q) }} title={`Qualité de neige : ${motQualite(q).toLowerCase()} (${Math.round(q)} sur 100)`}>
      {Math.round(q)}
      <span className="sr"> sur 100, neige {motQualite(q).toLowerCase()}</span>
    </span>
  );
}

export function PuceNeige({ type }: { type: TypeNeige }) {
  return <span className="puce-neige" title={NEIGE[type].phrase}>{NEIGE[type].nom}</span>;
}

/** Rose miniature : le secteur plein indique vers où la face regarde. */
export function Boussole({ orientation, taille = 28 }: { orientation: Orientation; taille?: number }) {
  const i = ORIENTATIONS.indexOf(orientation);
  const p = (deg: number, r: number) => `${14 + r * Math.sin((deg * Math.PI) / 180)},${14 - r * Math.cos((deg * Math.PI) / 180)}`;
  const a = i * 45;
  const style: CSSProperties = { width: taille, height: taille };
  return (
    <span className="boussole" title={`Face ${nomOrientation(orientation)}`}>
      <svg viewBox="0 0 28 28" style={style} aria-hidden="true">
        <circle cx="14" cy="14" r="12" fill="var(--givre-2)" />
        <path d={`M14,14 L${p(a - 22.5, 12)} A12,12 0 0 1 ${p(a + 22.5, 12)} Z`} fill="var(--encre)" />
        <path d="M14,0.5 l2,3 h-4 z" fill="var(--encre-3)" />
      </svg>
      <span className="boussole__lettre chiffre">{orientation}</span>
      <span className="sr">Face {nomOrientation(orientation)}</span>
    </span>
  );
}
