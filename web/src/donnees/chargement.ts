import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FeatureCollection, LineString, MultiPolygon, Point, Polygon } from 'geojson';
import type {
  AccesFace, Bulletin, Conditions, Domaine, EtatSource, Face, Frise, Grille, Meteo, Piste, Remontee, Repere, Tendance, Terrain, Zone,
} from '../types/contrats';
import { jourParis } from './format';

/** Chaque fichier peut manquer sans bloquer les autres : `null` = indisponible, à montrer à l'écran. */
export interface Donnees {
  faces: FeatureCollection<Polygon | MultiPolygon, Face> | null;
  remontees: FeatureCollection<LineString, Remontee> | null;
  pistes: FeatureCollection<LineString, Piste> | null;
  reperes: FeatureCollection<Point, Repere> | null;
  zones: FeatureCollection<Polygon | MultiPolygon, Zone> | null;
  acces: Record<string, AccesFace> | null;
  terrain: Terrain | null;
  conditions: Conditions | null;
  grille: Grille | null;
  meteo: Meteo | null;
  frise: Frise | null;
  tendance: Tendance | null;
  bulletin: Bulletin | null;
  domaine: Domaine | null;
  sources: EtatSource[] | null;
  /** Heure du dernier calcul, quand il est trop ancien pour être montré (conditions vaut alors null). */
  perimees: string | null;
  /** Le réseau ne répond pas : ces données sont les dernières reçues. */
  sansReseau: boolean;
}

const RACINE_DONNEES = `${import.meta.env.BASE_URL}data`;
const STATIQUES = { faces: 'faces.geojson', remontees: 'remontees.geojson', pistes: 'pistes.geojson', reperes: 'reperes.geojson', zones: 'zones.geojson', acces: 'acces.json', terrain: 'terrain.json' } as const;
const DIRECTS = { conditions: 'conditions.json', grille: 'grille.json', meteo: 'meteo.json', frise: 'frise.json', tendance: 'tendance.json', bulletin: 'bulletin.json', domaine: 'domaine.json', sources: 'sources.json' } as const;
const RAFRAICHIR_MS = 5 * 60_000;
/** Au-delà, toute une journée de mises à jour a manqué : ces notes ne disent plus rien de la neige du jour. */
const TROP_VIEUX_MS = 24 * 3_600_000;

/** Une tendance à plusieurs mois tient plus longtemps. */
const TENDANCE_TROP_VIEILLE_MS = 7 * TROP_VIEUX_MS;

/** Un fichier abîmé compte comme un fichier absent : mieux vaut le dire que planter ou afficher n'importe quoi. */
const objet = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x);
const listes = (x: unknown, ...cles: string[]): boolean => objet(x) && cles.every((c) => Array.isArray(x[c]));
const BIEN_FORME: Record<string, (x: unknown) => boolean> = {
  faces: (x) => listes(x, 'features'), remontees: (x) => listes(x, 'features'), pistes: (x) => listes(x, 'features'), reperes: (x) => listes(x, 'features'), zones: (x) => listes(x, 'features'),
  acces: objet, terrain: (x) => listes(x, 'coins'),
  conditions: (x) => listes(x, 'jours', 'heures') && objet((x as Conditions).faces) && !Number.isNaN(Date.parse((x as Conditions).genere_le)),
  grille: (x) => listes(x, 'jours', 'heures', 'stations', 'altitudes', 'q', 'n', 'd'),
  meteo: (x) => listes(x, 'jours') && objet((x as Meteo).stations),
  frise: (x) => objet(x) && typeof x.detail_jusqu_au === 'string' && Array.isArray(x.scenarios) && objet(x.stations) && Object.values(x.stations).every((s) => listes(s, 'jours', 'semaines', 'niveaux')) && !Number.isNaN(Date.parse((x as unknown as Frise).genere_le)),
  tendance: (x) => listes(x, 'periodes') && !Number.isNaN(Date.parse((x as Tendance).genere_le)),
  bulletin: (x) => listes(x, 'jours') && typeof (x as Bulletin).etat === 'string',
  domaine: (x) => objet(x) && objet(x.stations) && objet(x.remontees),
  sources: Array.isArray,
};

type Lecture<T> = (r: Response) => Promise<T | null>;
const enJson = (cle: string): Lecture<unknown> => async (r) => {
  const x: unknown = (r.headers.get('content-type') ?? '').includes('json') ? await r.json() : null;
  return BIEN_FORME[cle](x) ? x : null;
};

async function lire<T>(adresse: string, cache: RequestCache, lecture: Lecture<T>): Promise<T | null> {
  try {
    const r = await fetch(adresse, { cache });
    return r.ok ? await lecture(r) : null;
  } catch {
    return null;
  }
}

/** Empreinte des fichiers du terrain, calculée à la construction du site (vite.config.ts). */
declare const __TERRAIN__: string;
/**
 * Le terrain pèse lourd et ne change presque jamais. Son adresse porte son empreinte : le navigateur garde sa copie au
 * lieu de tout retélécharger à chaque mise à jour du site, ce qui compte sur le réseau d'une station.
 */
/** Adresse absolue d'un fichier du terrain, avec son empreinte : aussi pour les workers, qui n'ont pas la base du site. */
export const adresseStatique = (nom: string): string => new URL(`${RACINE_DONNEES}/statique/${nom}?v=${__TERRAIN__}`, document.baseURI).href;

export async function lireStatique<T>(nom: string, lecture: Lecture<T>): Promise<T | null> {
  const adresse = adresseStatique(nom);
  if (import.meta.env.DEV) return lire(adresse, 'no-cache', lecture);
  // Une copie abîmée ne doit pas rester : on la redemande.
  return (await lire(adresse, 'force-cache', lecture)) ?? lire(adresse, 'reload', lecture);
}

/** `reseau` : faux quand le réseau ne répond pas, que sw.js ait ressorti sa copie ou non. */
async function lireDirect(cle: string, nom: string): Promise<{ x: unknown; reseau: boolean }> {
  try {
    const r = await fetch(`${RACINE_DONNEES}/direct/${nom}`, { cache: 'no-cache' });
    return { x: r.ok ? await enJson(cle)(r) : null, reseau: !r.headers.has('x-sans-reseau') };
  } catch (e) {
    return { x: null, reseau: e instanceof SyntaxError };
  }
}

async function lireGroupe<T>(fichiers: Record<string, string>, lireFichier: (cle: string, nom: string) => Promise<T>): Promise<Record<string, T>> {
  return Object.fromEntries(await Promise.all(Object.entries(fichiers).map(async ([cle, nom]) => [cle, await lireFichier(cle, nom)] as const)));
}

const table = <T, U>(o: Record<string, T>, f: (x: T) => U): Record<string, U> => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, f(v)]));

/**
 * Met les fichiers à l'heure qu'il est. Entre minuit et la première mise à jour, leur premier jour est celui de la
 * veille : on retire les jours passés, pour que le jour 0 soit aujourd'hui partout. Un bulletin dont la validité est
 * échue devient périmé, même si aucune mise à jour n'est passée pour le constater.
 */
export function aLHeure(brut: Donnees, aujourdhui = jourParis(), maintenant = Date.now()): Donnees {
  const { conditions: c, grille: g, meteo: m, bulletin: b, frise: f, tendance: t } = brut;
  const passes = (jours: string[]) => jours.filter((j) => j < aujourdhui).length;
  const d: Donnees = { ...brut, perimees: null };
  if (f && maintenant - Date.parse(f.genere_le) > TROP_VIEUX_MS) d.frise = null;
  if (t && maintenant - Date.parse(t.genere_le) > TENDANCE_TROP_VIEILLE_MS) d.tendance = null;
  if (c && maintenant - Date.parse(c.genere_le) > TROP_VIEUX_MS) {
    d.conditions = null;
    d.grille = null;
    d.perimees = c.genere_le;
  } else if (c && passes(c.jours) > 0) {
    const n = passes(c.jours);
    const k = n * c.heures.length;
    d.conditions = { ...c, jours: c.jours.slice(n), faces: table(c.faces, (f) => ({ q: f.q?.slice(k) ?? [], n: f.n?.slice(k) ?? [], d: f.d?.slice(k) ?? [], jours: f.jours?.slice(n) ?? [] })) };
  }
  if (d.grille && g && passes(g.jours) > 0) {
    const n = passes(g.jours);
    const reste = (x: number[]) => x.slice((x.length / g.jours.length) * n);
    d.grille = { ...g, jours: g.jours.slice(n), q: reste(g.q), n: reste(g.n), d: reste(g.d) };
  }
  if (m && passes(m.jours) > 0) {
    const n = passes(m.jours);
    d.meteo = {
      ...m, jours: m.jours.slice(n),
      stations: table(m.stations, (s) => ({
        ...s, jours: s.jours?.filter((j) => j.date >= aujourdhui) ?? [],
        // Le cumul repart d'aujourd'hui.
        modeles: s.modeles?.map((x) => ({ ...x, cumul_cm: x.cumul_cm.slice(n).map((v) => (v === null ? null : Math.max(0, v - (x.cumul_cm[n - 1] ?? 0)))) })) ?? [],
      })) as Meteo['stations'],
    };
  }
  if (b) {
    const echu = b.valide_jusqu_a !== null && maintenant > Date.parse(b.valide_jusqu_a);
    d.bulletin = { ...b, etat: b.etat === 'a_jour' && echu ? 'perime' : b.etat, jours: b.jours.filter((j) => j.date >= aujourdhui) };
  }
  return d;
}

export function useDonnees(): { donnees: Donnees | null; recharger: () => void } {
  const [statique, setStatique] = useState<Record<string, unknown> | null>(null);
  const [direct, setDirect] = useState<Record<string, unknown> | null>(null);

  const recharger = useCallback(() => {
    void lireGroupe(DIRECTS, lireDirect).then((lus) => setDirect((avant) => ({
      // Réseau perdu en route : on garde ce qu'on avait, l'écran dit de quand ça date.
      ...table(lus, (l) => l.x),
      ...(avant ? Object.fromEntries(Object.entries(lus).filter(([, l]) => l.x === null && !l.reseau).map(([cle]) => [cle, avant[cle]])) : {}),
      sansReseau: Object.values(lus).some((l) => !l.reseau),
    })));
  }, []);

  useEffect(() => {
    void lireGroupe(STATIQUES, (cle, nom) => lireStatique(nom, enJson(cle))).then(setStatique);
    recharger();
    const t = setInterval(recharger, RAFRAICHIR_MS);
    const auRetour = () => { if (document.visibilityState === 'visible') recharger(); };
    document.addEventListener('visibilitychange', auRetour);
    addEventListener('online', recharger);
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', auRetour); removeEventListener('online', recharger); };
  }, [recharger]);

  const aujourdhui = jourParis();
  const donnees = useMemo(
    () => (statique && direct ? aLHeure({ ...statique, ...direct } as unknown as Donnees, aujourdhui) : null),
    [statique, direct, aujourdhui],
  );
  return { donnees, recharger };
}
