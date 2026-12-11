import type { IdStation, Orientation, TypeNeige } from '../types/contrats';

/** Vocabulaire, couleurs et formats communs. Un seul endroit, pour que les onglets parlent pareil. */

export const STATIONS: { id: IdStation; nom: string; detail: string }[] = [
  { id: 'courchevel', nom: 'Courchevel', detail: 'La Tania, Le Praz, Moriond' },
  { id: 'meribel', nom: 'Méribel', detail: 'Mottaret, Brides-les-Bains' },
  { id: 'menuires', nom: 'Les Menuires', detail: 'Saint-Martin-de-Belleville' },
  { id: 'valthorens', nom: 'Val Thorens', detail: '' },
  { id: 'orelle', nom: 'Orelle', detail: 'Maurienne' },
];
export const nomStation = (id: IdStation): string => STATIONS.find((s) => s.id === id)?.nom ?? id;
/** « à Courchevel », « aux Menuires ». */
export const aStation = (id: IdStation): string => (id === 'menuires' ? 'aux Menuires' : `à ${nomStation(id)}`);

export const ORIENTATIONS: Orientation[] = ['N', 'NE', 'E', 'SE', 'S', 'SO', 'O', 'NO'];
const NOMS_ORIENTATION: Record<Orientation, string> = {
  N: 'nord', NE: 'nord-est', E: 'est', SE: 'sud-est', S: 'sud', SO: 'sud-ouest', O: 'ouest', NO: 'nord-ouest',
};
export const nomOrientation = (o: Orientation): string => NOMS_ORIENTATION[o];
export const orientationDepuisDegres = (d: number): Orientation => ORIENTATIONS[Math.round((((d % 360) + 360) % 360) / 45) % 8];

export const NEIGE: Record<TypeNeige, { nom: string; phrase: string }> = {
  poudreuse: { nom: 'Poudreuse', phrase: 'Froide et profonde, peu touchée par le vent.' },
  fraiche: { nom: 'Neige fraîche', phrase: 'Quelques centimètres frais sur un fond plus dur.' },
  froide: { nom: 'Vieille poudre', phrase: 'Neige froide, restée meuble mais ancienne.' },
  ventee: { nom: 'Neige ventée', phrase: 'Travaillée par le vent, cartonnée ou plaquée.' },
  printemps: { nom: 'Neige de printemps', phrase: 'Regelée la nuit, ramollie en surface : la moquette.' },
  croute: { nom: 'Croûte', phrase: 'Couche gelée en surface, cassante ou portante.' },
  dure: { nom: 'Neige dure', phrase: 'Très dure, voire glacée.' },
  humide: { nom: 'Neige humide', phrase: 'Lourde et collante.' },
  insuffisante: { nom: 'Trop peu de neige', phrase: 'Le fond est trop mince pour skier hors-piste.' },
};

export interface CategorieDanger { rang: 1 | 2 | 3 | 4 | 5; nom: string; couleur: string; encre: string }
export function categorieDanger(indice: number): CategorieDanger {
  if (indice < 20) return { rang: 1, nom: 'Faible', couleur: '#ccff66', encre: '#10263b' };
  if (indice < 40) return { rang: 2, nom: 'Limité', couleur: '#ffff00', encre: '#10263b' };
  if (indice < 60) return { rang: 3, nom: 'Marqué', couleur: '#ff9900', encre: '#10263b' };
  if (indice < 80) return { rang: 4, nom: 'Fort', couleur: '#ff0000', encre: '#ffffff' };
  return { rang: 5, nom: 'Très fort', couleur: '#000000', encre: '#ffffff' };
}
/** Couleur et nom d'un niveau BERA officiel (1 à 5). */
export const categorieBera = (n: number): CategorieDanger => categorieDanger([0, 10, 30, 50, 70, 90][Math.min(5, Math.max(1, Math.round(n)))]);

/** Du bleu ciel au rouge par le violet : ni vert, ni jaune, ni orange, qui disent le danger. */
const RAMPE: [number, [number, number, number]][] = [
  [15, [115, 200, 247]], [25, [129, 178, 255]], [35, [155, 151, 252]], [45, [182, 122, 230]],
  [55, [205, 92, 189]], [65, [218, 60, 131]], [70, [221, 42, 96]], [76, [220, 18, 40]],
];
/** Qualité 0–100 → couleur. Bleu ciel = mauvais, rouge = excellent. */
export function rvbQualite(q: number): [number, number, number] {
  const v = Math.max(RAMPE[0][0], q);
  for (let i = 1; i < RAMPE.length; i++) {
    const [b, cb] = RAMPE[i];
    const [a, ca] = RAMPE[i - 1];
    if (v <= b) {
      const t = (v - a) / (b - a);
      return [0, 1, 2].map((k) => Math.round(ca[k] + (cb[k] - ca[k]) * t)) as [number, number, number];
    }
  }
  return RAMPE[RAMPE.length - 1][1];
}
export const couleurQualite = (q: number): string => `rgb(${rvbQualite(q).join(' ')})`;
export const encreQualite = (q: number): string => (q >= 60 ? '#ffffff' : '#10263b');
/** Le dégradé entier, pour les légendes. */
export const DEGRADE_QUALITE = `linear-gradient(to right, ${[0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100].map(couleurQualite).join(', ')})`;
export function motQualite(q: number): string {
  return q >= 80 ? 'Excellente' : q >= 65 ? 'Très bonne' : q >= 50 ? 'Bonne' : q >= 35 ? 'Moyenne' : q >= 20 ? 'Médiocre' : 'Mauvaise';
}

const J_COURT = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', timeZone: 'Europe/Paris' });
const J_LONG = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Europe/Paris' });
const HEURE = new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Paris' });
const midi = (jour: string) => new Date(`${jour}T12:00:00Z`);
const J_ISO = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' });
/** Jour civil à Paris d'une date ISO. */
export const jourParisDe = (iso: string): string => J_ISO.format(new Date(iso));
/** Jour civil à Paris, "AAAA-MM-JJ". `decalage` en jours. */
export const jourParis = (decalage = 0): string => J_ISO.format(new Date(Date.now() + decalage * 86_400_000));
/**
 * Avec un index : "Aujourd'hui", "Demain" ou "sam. 12". Se fie à la vraie date et non à la position,
 * car entre minuit et la première mise à jour le premier jour des données est celui de la veille.
 */
export const jourCourt = (jour: string, i?: number): string =>
  i !== undefined && jour === jourParis() ? "Aujourd'hui" : i !== undefined && jour === jourParis(1) ? 'Demain' : J_COURT.format(midi(jour));
export const jourLong = (jour: string): string => J_LONG.format(midi(jour));
export const heure = (iso: string): string => HEURE.format(new Date(iso)).replace(':', ' h ');
export function ilYA(iso: string): string {
  // Une date sans heure se compte en jours de calendrier : la veille est « hier », pas « il y a 2 j ».
  if (iso.length <= 10) {
    const jours = Math.round((Date.parse(jourParis()) - Date.parse(iso)) / 86_400_000);
    return jours <= 0 ? "aujourd'hui" : jours === 1 ? 'hier' : `il y a ${jours} j`;
  }
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  if (min < 2) return "à l'instant";
  if (min < 60) return `il y a ${min} min`;
  const h = Math.round(min / 60);
  return h < 24 ? `il y a ${h} h` : `il y a ${Math.round(h / 24)} j`;
}

const NB = new Intl.NumberFormat('fr-FR');
export const metres = (m: number): string => `${NB.format(Math.round(m))} m`;
export const distance = (m: number): string => (m < 950 ? `${Math.round(m / 10) * 10} m` : `${(m / 1000).toFixed(1).replace('.', ',')} km`);
export const duree = (min: number): string => (min < 60 ? `${Math.round(min)} min` : `${Math.floor(min / 60)} h ${String(Math.round(min % 60)).padStart(2, '0')}`);
export const temperature = (t: number): string => `${t > 0 ? '+' : t < 0 ? '−' : ''}${Math.abs(Math.round(t))}°`;

/** Index d'un créneau dans les tableaux aplatis de conditions.json. */
export const creneau = (jour: number, iHeure: number, nbHeures: number): number => jour * nbHeures + iHeure;
