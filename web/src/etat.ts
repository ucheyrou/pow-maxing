import { useSyncExternalStore } from 'react';
import { jourParis } from './donnees/format';
import type { IdStation } from './types/contrats';

/** État partagé de l'interface, reflété dans l'adresse pour pouvoir partager un lien. */
export type Onglet = 'carte' | 'previsions' | 'methode';
export interface Etat {
  onglet: Onglet;
  station: IdStation | 'toutes';
  face: string | null;
  jour: number;   // 0 = aujourd'hui
  heure: number;  // index dans conditions.heures
}

const ONGLETS: Onglet[] = ['carte', 'previsions', 'methode'];
const STATIONS = ['toutes', 'courchevel', 'meribel', 'menuires', 'valthorens', 'orelle'];

function heureParDefaut(): number {
  const h = new Date().getHours();
  return h < 10 ? 0 : h < 12 ? 1 : h < 14 ? 2 : 3;
}

function lire(): Etat {
  const [chemin, requete = ''] = location.hash.replace(/^#\/?/, '').split('?');
  const p = new URLSearchParams(requete);
  const entier = (c: string, max: number, defaut: number) => {
    const brut = p.get(c);
    const n = brut === null ? NaN : Number(brut);
    return Number.isInteger(n) && n >= 0 && n <= max ? n : defaut;
  };
  // Un lien porte une date : relu le lendemain, il montre toujours le même jour. Les anciens portaient un rang.
  const jour = (defaut: number) => {
    const brut = p.get('jour') ?? '';
    if (!/^\d{4}-\d{2}-\d{2}$/.test(brut)) return entier('jour', 6, defaut);
    const ecart = Math.round((Date.parse(brut) - Date.parse(jourParis())) / 86_400_000);
    return ecart >= 0 && ecart <= 6 ? ecart : defaut;
  };
  const station = p.get('station') ?? 'toutes';
  // Après 17 h la journée de ski est finie : on ouvre sur demain.
  const soir = new Date().getHours() >= 17;
  return {
    onglet: ONGLETS.includes(chemin as Onglet) ? (chemin as Onglet) : 'carte',
    station: (STATIONS.includes(station) ? station : 'toutes') as Etat['station'],
    face: p.get('face'),
    jour: jour(soir ? 1 : 0),
    heure: entier('heure', 3, soir ? 1 : heureParDefaut()),
  };
}

let etat = lire();
const abonnes = new Set<() => void>();

function ecrireAdresse() {
  const p = new URLSearchParams();
  if (etat.station !== 'toutes') p.set('station', etat.station);
  if (etat.face) p.set('face', etat.face);
  p.set('jour', jourParis(etat.jour));
  p.set('heure', String(etat.heure));
  history.replaceState(null, '', `#/${etat.onglet}?${p}`);
}

export function lireEtat(): Etat {
  return etat;
}
export function changer(partiel: Partial<Etat>): void {
  etat = { ...etat, ...partiel };
  ecrireAdresse();
  abonnes.forEach((f) => f());
}
export function abonner(f: () => void): () => void {
  abonnes.add(f);
  return () => abonnes.delete(f);
}
export function useEtat(): Etat {
  return useSyncExternalStore(abonner, lireEtat);
}

window.addEventListener('hashchange', () => {
  etat = lire();
  abonnes.forEach((f) => f());
});
