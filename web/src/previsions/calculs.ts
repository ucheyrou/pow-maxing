import type { Donnees } from '../donnees/chargement';
import type {
  BulletinJour, ConditionsFace, IdNiveau, IdStation, JourFace, JourMeteo, MeteoStation, Orientation, TypeNeige,
} from '../types/contrats';
import { STATIONS } from '../donnees/format';
import { calendrier, classable, heureConseillee, instant, moyennesStations, obstacleAcces, rangAcces, vuesFaces, type VueFace } from '../carte/donneesCarte';

/**
 * Calculs de l'onglet Prévisions : tout est dérivé des fichiers de données, rien n'est écrit en dur.
 * Chaque fichier peut manquer : les fonctions renvoient alors null ou une liste vide, jamais une valeur inventée.
 */

export interface InfoFace {
  id: string;
  station: IdStation;
  nom: string;
  orientation: Orientation;
  alt: number;
  pente: number;
  cf: ConditionsFace;
}

export interface LigneFace {
  face: InfoFace;
  jf: JourFace;
  /** note de neige, type de neige et danger au meilleur créneau du jour, comme sur la carte */
  note: number;
  type: TypeNeige | null;
  d: number | null;
  /** heure à conseiller ; null quand toutes se valent */
  heureConseillee: number | null;
  /** ce qui complique l'accès ; null quand on y va simplement */
  obstacle: string | null;
  /** difficulté d'accès, de 0 (simple) à 3 (aucun accès trouvé) */
  rang: number;
}

export interface BilanStationJour {
  station: IdStation;
  /** les faces skiables, dans l'ordre de la carte : la meilleure neige d'abord */
  faces: LigneFace[];
  /** note de neige moyenne de la journée, toutes faces confondues */
  moyenne: number | null;
  /** faces connues (faces.geojson) sans ligne dans conditions.json, ou sans ce jour-là */
  nbManquantes: number;
  /** faces dont on connaît les conditions, même sans assez de neige */
  total: number;
}

export interface StatsJour {
  i: number;
  date: string;
  /** la station où la neige est la meilleure en moyenne */
  meilleure: MeilleurJour | null;
  /** plus forte neige médiane en altitude, toutes stations */
  neige: { cm: number; station: IdStation } | null;
}

export interface NiveauJour {
  niveau: number;
  officiel: boolean;
  /** vrai si le bulletin est absent ou périmé : on suppose au moins 3 */
  suppose: boolean;
  jour: BulletinJour | null;
}

export interface Modele {
  jours: string[];
  heures: number[];
  faces: Map<IdStation, InfoFace[]>;
  /** faces du fichier faces.geojson absentes de conditions.json */
  absentes: Map<IdStation, number>;
  bilan: (station: IdStation, i: number) => BilanStationJour;
  stats: (i: number) => StatsJour;
  meteoStation: (station: IdStation) => MeteoStation | null;
  meteoJour: (station: IdStation, i: number) => JourMeteo | null;
  niveau: (i: number) => NiveauJour | null;
  idNiveau: (station: IdStation, id: IdNiveau) => { alt: number; libelle: string } | null;
}

/** En dessous de cette confiance (%), une prévision est trop incertaine pour désigner un meilleur jour. */
const CONFIANCE_MIN = 40;
/** Un jour et une station, avec leur note de neige moyenne. */
export interface MeilleurJour { i: number; station: IdStation; moyenne: number }
/** Le jour et la station où la neige sera la meilleure en moyenne, parmi les jours que la prévision connaît assez ; à défaut, parmi tous. */
export function meilleurJour(m: Modele, stations: IdStation[], depuis: number): MeilleurJour | null {
  const choisir = (confiance: number): MeilleurJour | null => {
    let mieux: MeilleurJour | null = null;
    for (let i = depuis; i < m.jours.length; i++) {
      for (const s of stations) {
        const { moyenne } = m.bilan(s, i);
        if (moyenne !== null && (m.meteoJour(s, i)?.confiance ?? 0) >= confiance && (!mieux || moyenne > mieux.moyenne)) mieux = { i, station: s, moyenne };
      }
    }
    return mieux;
  };
  return choisir(CONFIANCE_MIN) ?? choisir(0);
}

function plusProche(heures: number[], h: number): number {
  let k = 0;
  heures.forEach((x, j) => { if (Math.abs(x - h) < Math.abs(heures[k] - h)) k = j; });
  return k;
}

const nombre = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null);

export function construireModele(donnees: Donnees): Modele {
  const { meteo, bulletin, faces: geo } = donnees;
  const jours = donnees.conditions?.jours ?? meteo?.jours ?? bulletin?.jours.map((j) => j.date) ?? [];
  const heures = donnees.conditions?.heures ?? [];
  // Sans le dessin des faces, la carte n'en montre aucune : ici non plus.
  const conditions = geo ? donnees.conditions : null;

  const proprietes = new Map((geo?.features ?? []).map((f) => [f.properties.id, f.properties]));
  const faces = new Map<IdStation, InfoFace[]>();
  STATIONS.forEach((s) => faces.set(s.id, []));
  Object.entries(conditions?.faces ?? {}).forEach(([id, cf]) => {
    const p = proprietes.get(id);
    // Ski hors piste interdit : ni note, ni itinéraire.
    if (!p || !cf || p.interdite) return;
    faces.get(p.station)?.push({ id, station: p.station, orientation: p.orientation, cf, nom: p.nom, alt: p.alt_moy, pente: p.pente_moy });
  });

  const absentes = new Map<IdStation, number>();
  if (geo && conditions) {
    STATIONS.forEach((s) => absentes.set(s.id, 0));
    geo.features.forEach((f) => {
      const p = f.properties;
      if (p && !conditions.faces[p.id]) absentes.set(p.station, (absentes.get(p.station) ?? 0) + 1);
    });
  }

  // Les mêmes vues que la carte, pour les mêmes notes.
  const cal = calendrier(donnees);
  const cacheVues = new Map<number, Map<string, VueFace>>();
  function vues(i: number, k: number): Map<string, VueFace> {
    const creneau = i * cal.heures.length + k;
    let m = cacheVues.get(creneau);
    if (!m) {
      m = new Map(vuesFaces(donnees, instant(cal, i, k), cal.heures.length).map((v) => [v.face.id, v]));
      cacheVues.set(creneau, m);
    }
    return m;
  }
  const cacheMoyennes = new Map<number, Map<IdStation, number>>();
  /** Note moyenne de chaque station sur la journée : la moyenne de ses créneaux. */
  function moyennes(i: number): Map<IdStation, number> {
    let m = cacheMoyennes.get(i);
    if (!m) {
      const parCreneau = cal.heures.map((_, k) => new Map(moyennesStations([...vues(i, k).values()]).map((x) => [x.station, x.q])));
      m = new Map(STATIONS.flatMap((s) => {
        const notes = parCreneau.map((x) => x.get(s.id)).filter((x) => x !== undefined);
        return notes.length ? [[s.id, notes.reduce((a, b) => a + b, 0) / notes.length] as const] : [];
      }));
      cacheMoyennes.set(i, m);
    }
    return m;
  }

  const cacheBilan = new Map<string, BilanStationJour>();
  function bilan(station: IdStation, i: number): BilanStationJour {
    const cle = `${station}/${i}`;
    const connu = cacheBilan.get(cle);
    if (connu) return connu;
    const lignes: LigneFace[] = [];
    let sansJour = 0, total = 0;
    (faces.get(station) ?? []).forEach((face) => {
      const jf = face.cf.jours?.[i];
      if (!jf) { sansJour++; return; }
      const nH = Math.max(1, heures.length);
      const base = i * nH;
      let k = -1;
      if (jf.meilleure_heure != null && heures.length) k = plusProche(heures, jf.meilleure_heure);
      else {
        let m = -Infinity;
        for (let j = 0; j < nH; j++) {
          const v = nombre(face.cf.q?.[base + j]);
          if (v !== null && v > m) { m = v; k = j; }
        }
      }
      const v = vues(i, Math.max(0, k)).get(face.id);
      if (!v || v.q === null || v.statut === 'inconnue') { sansJour++; return; }
      total++;
      if (!classable(v)) return;
      lignes.push({ face, jf, note: v.q, type: v.n, d: v.d, heureConseillee: heureConseillee(donnees, v, i, nH), obstacle: obstacleAcces(v), rang: rangAcces(v) });
    });
    const r: BilanStationJour = {
      station,
      faces: lignes.sort((a, b) => a.rang - b.rang || b.note - a.note || (a.d ?? 100) - (b.d ?? 100)),
      moyenne: moyennes(i).get(station) ?? null,
      nbManquantes: (absentes.get(station) ?? 0) + sansJour,
      total,
    };
    cacheBilan.set(cle, r);
    return r;
  }

  const meteoStation = (s: IdStation): MeteoStation | null => meteo?.stations?.[s] ?? null;
  const meteoJour = (s: IdStation, i: number): JourMeteo | null => {
    const ms = meteoStation(s);
    if (!ms) return null;
    const date = jours[i];
    return ms.jours?.find((j) => j.date === date) ?? null;
  };

  function stats(i: number): StatsJour {
    let meilleure: MeilleurJour | null = null;
    let neige: StatsJour['neige'] = null;
    STATIONS.forEach((s) => {
      const { moyenne } = bilan(s.id, i);
      if (moyenne !== null && (!meilleure || moyenne > meilleure.moyenne)) meilleure = { i, station: s.id, moyenne };
      const mj = meteoJour(s.id, i);
      const cm = mj?.neige_cm?.haut?.med;
      if (typeof cm === 'number' && (!neige || cm > neige.cm)) neige = { cm, station: s.id };
    });
    return { i, date: jours[i], meilleure, neige };
  }

  function niveau(i: number): NiveauJour | null {
    // Dans le doute, plus dangereux : bulletin ou jour absent, on suppose au moins le niveau 3.
    if (!bulletin) return { niveau: 3, officiel: false, suppose: true, jour: null };
    const jour = bulletin.jours.find((j) => j.date === jours[i]) ?? null;
    if (!jour) return { niveau: 3, officiel: false, suppose: true, jour: null };
    const frais = bulletin.etat === 'a_jour';
    return {
      niveau: frais ? jour.niveau_max : Math.max(3, jour.niveau_max),
      officiel: frais && jour.officiel,
      suppose: !frais,
      jour,
    };
  }

  return {
    jours, heures, faces, absentes, bilan, stats, meteoStation, meteoJour, niveau,
    idNiveau: (s, id) => meteoStation(s)?.niveaux?.find((n) => n.id === id) ?? null,
  };
}

/* ───────────── Textes ───────────── */

const JOUR_NOM = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', timeZone: 'Europe/Paris' });
const JOUR_BREF = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', timeZone: 'Europe/Paris' });
const jourMidi = (date: string) => new Date(`${date}T12:00:00Z`);
export const cap = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);
/** « aujourd'hui », « demain », « après-demain », puis « samedi 12 » */
export function nomJour(date: string, i: number): string {
  return i === 0 ? "aujourd'hui" : i === 1 ? 'demain' : i === 2 ? 'après-demain' : JOUR_NOM.format(jourMidi(date));
}
/** « samedi 12 » */
export const jourComplet = (date: string): string => JOUR_NOM.format(jourMidi(date));
/** « sam. 12 » */
export const jourBref = (date: string): string => JOUR_BREF.format(jourMidi(date)).replace(/\s+/g, ' ');
export function jourParties(date: string): { semaine: string; numero: string } {
  const p = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', timeZone: 'Europe/Paris' }).formatToParts(jourMidi(date));
  return {
    semaine: (p.find((x) => x.type === 'weekday')?.value ?? '').replace('.', ''),
    numero: p.find((x) => x.type === 'day')?.value ?? '',
  };
}

export function liste(items: string[]): string {
  if (items.length <= 1) return items.join('');
  return `${items.slice(0, -1).join(', ')} et ${items[items.length - 1]}`;
}
export const cmTexte = (cm: number): string => `${Math.round(cm)} cm`;
export const nombreFr = (n: number, dec = 0): string => n.toFixed(dec).replace('.', ',').replace('-', '−');

export function motConfiance(c: number): string {
  return c >= 75 ? 'Élevée' : c >= 50 ? 'Moyenne' : 'Faible';
}

/** Heure et jour à Paris d'une date ISO. */
const PARIS = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hourCycle: 'h23' });
export function parisParties(iso: string): { date: string; heure: number } {
  const p = PARIS.formatToParts(new Date(iso));
  const g = (t: string) => p.find((x) => x.type === t)?.value ?? '';
  return { date: `${g('year')}-${g('month')}-${g('day')}`, heure: Number(g('hour')) };
}
