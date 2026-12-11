import type { Position } from 'geojson';
import type { Donnees } from '../donnees/chargement';
import { STATIONS, distance, metres } from '../donnees/format';
import type { Ciel, ConditionsFace, EtatOuverture, Face, IdStation, JourFace, JourMeteo, OptionAcces, SegmentAcces, TypeNeige } from '../types/contrats';

/** Tout ce que la carte et le panneau déduisent des fichiers. Fonctions pures, aucun affichage. */

const DATE_PARIS = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' });
const HEURE_PARIS = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Paris', hour: '2-digit', hourCycle: 'h23' });
const J_COURT = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', timeZone: 'Europe/Paris' });
export const dateParis = (d: Date = new Date()): string => DATE_PARIS.format(d);

/** Nom du jour d'après la vraie date : un fichier périmé ne doit pas faire passer hier pour aujourd'hui. */
export function nomJour(date: string): string {
  const ecart = Math.round((Date.parse(date) - Date.parse(dateParis())) / 86_400_000);
  if (ecart === 0) return "Aujourd'hui";
  if (ecart === 1) return 'Demain';
  if (ecart === -1) return 'Hier';
  return J_COURT.format(new Date(`${date}T12:00:00Z`));
}

export interface Calendrier { jours: string[]; heures: number[] }
export function calendrier(d: Donnees): Calendrier {
  const heures = d.conditions?.heures?.length ? d.conditions.heures : d.grille?.heures?.length ? d.grille.heures : [9, 11, 13, 15];
  const jours = d.conditions?.jours?.length ? d.conditions.jours
    : d.grille?.jours?.length ? d.grille.jours
      : d.bulletin?.jours?.length ? d.bulletin.jours.map((j) => j.date)
        : Array.from({ length: 7 }, (_, i) => dateParis(new Date(Date.now() + i * 86_400_000)));
  return { jours, heures };
}

export interface Instant { jour: number; heure: number; date: string; h: number }
export function instant(c: Calendrier, jour: number, heure: number): Instant {
  const j = Math.min(Math.max(0, jour), c.jours.length - 1);
  const h = Math.min(Math.max(0, heure), c.heures.length - 1);
  return { jour: j, heure: h, date: c.jours[j], h: c.heures[h] };
}

/** Indice de danger (fort) à partir duquel un trajet qui passe par cette pente, ou dessous, le signale. */
const SEUIL_DANGER = 60;

/**
 * Le danger n'écarte aucune face : il s'affiche, et c'est le skieur qui juge sur place.
 * « sans_acces » : aucun chemin trouvé pour y aller, la descendre et revenir aux pistes. Montrée et classée, après les autres.
 * « interdite » : le ski hors piste n'y est pas autorisé.
 */
export type Statut = 'normale' | 'sans_acces' | 'interdite' | 'non_skiable' | 'inconnue';
export interface VueFace {
  face: Face;
  q: number | null;
  n: TypeNeige | null;
  /** Indice de danger au créneau. Sans bulletin valable, jamais sous celui d'un risque 3. */
  d: number | null;
  jour: JourFace | null;
  /** Niveau de risque retenu : 3 au moins, sans bulletin valable. */
  niveau: number | null;
  statut: Statut;
  /** Danger fort ou très fort, ou pente au-dessus de la limite du jour : un chemin qui la traverse ou passe dessous le signale. */
  dangereuse: boolean;
  /** Pente (°) à ne pas dépasser ce jour-là sur cette face ; null au niveau 1. */
  limite: number | null;
  /** La plus basse des limites du jour : une approche ou un retour changent de versant et d'altitude. */
  limiteTrajet: number | null;
  /** Remontée ou piste fermée ce jour-là, quand aucun accès ne s'en passe. */
  ferme: Lieu | null;
  /** On n'y va que par un accès engagé : plus long, plus raide ou plus à pied. */
  engage: boolean;
}

export const bulletinFiable = (d: Donnees): boolean => d.bulletin?.etat === 'a_jour';

/** Le relief lissé adoucit les raidillons d'une face (danger.MARGE_PENTE) ; la pente d'un trajet est mesurée sans lissage. */
const MARGE_FACE = 1.5;
const MARGE_TRAJET = 0.5;
/** Niveau qu'on suppose quand le bulletin manque ou n'est plus valable, et pente interdite à ce niveau. */
const NIVEAU_SANS_BULLETIN = 3;
const LIMITE_SANS_BULLETIN = 35;
/** À partir de ce niveau, une avalanche part à distance ou toute seule : passer sous une pente dangereuse expose aussi. */
const NIVEAU_DESSOUS = 3;

/** Danger d'une pente quand on ne sait rien du risque : barème du niveau 3 (danger.indice_base), dix points de marge. */
export function dangerSuppose(pente: number): number {
  const base = pente < 30 ? Math.max(25, 40 - 4 * (30 - pente)) : pente <= 35 ? 40 + 4 * (pente - 30) : 60 + 2 * (pente - 35);
  return Math.min(100, base + 10);
}

/** `fiable` : le bulletin officiel est à jour (bulletinFiable). Sinon, on suppose partout un risque 3. */
export function vueFace(face: Face, c: ConditionsFace | undefined, t: Instant, nbHeures: number, fiable: boolean): VueFace {
  const k = t.jour * nbHeures + t.heure;
  const q = c?.q?.[k] ?? null;
  const n = c?.n?.[k] ?? null;
  const calcule = c?.d?.[k] ?? null;
  const d = calcule === null || fiable ? calcule : Math.max(calcule, dangerSuppose(face.pente_p90));
  const jour = c?.jours?.[t.jour] ?? null;
  const prevue = jour?.pente_limite ?? null;
  const limite = fiable ? prevue : Math.min(prevue ?? LIMITE_SANS_BULLETIN, LIMITE_SANS_BULLETIN);
  const niveau = fiable ? jour?.niveau_bera ?? null : Math.max(jour?.niveau_bera ?? 0, NIVEAU_SANS_BULLETIN);
  const dangereuse = jour?.conseil === 'a_eviter' || (d !== null && d >= SEUIL_DANGER) || (!fiable && limite !== null && face.pente_p90 >= limite - MARGE_FACE);
  let statut: Statut = 'normale';
  if (face.interdite) statut = 'interdite';
  else if (q === null || d === null || !jour) statut = 'inconnue';
  else if (jour.conseil === 'non_skiable' || n === 'insuffisante') statut = 'non_skiable';
  return { face, q, n, d, jour, niveau, statut, dangereuse, limite, limiteTrajet: limite, ferme: null, engage: false };
}

const vuesConnues = new WeakMap<Donnees, Map<number, VueFace[]>>();
/** Toutes les faces à un créneau. Gardées en mémoire : la fiche en redemande vingt-huit, la carte sept. */
export function vuesFaces(donnees: Donnees, t: Instant, nbHeures: number): VueFace[] {
  const connues = vuesConnues.get(donnees) ?? new Map<number, VueFace[]>();
  vuesConnues.set(donnees, connues);
  const creneau = t.jour * nbHeures + t.heure;
  const vues = connues.get(creneau) ?? calculerVues(donnees, t, nbHeures);
  connues.set(creneau, vues);
  return vues;
}
function calculerVues(donnees: Donnees, t: Instant, nbHeures: number): VueFace[] {
  const faces = donnees.conditions?.faces;
  const fiable = bulletinFiable(donnees);
  const vues = (donnees.faces?.features ?? []).map((f) => vueFace(f.properties, faces?.[f.properties.id], t, nbHeures, fiable));
  const limites = vues.map((v) => v.limite).filter((x) => x !== null);
  const pire = limites.length ? Math.min(...limites) : null;
  for (const v of vues) v.limiteTrajet = pire;
  for (const v of vues) {
    // Fichier des itinéraires absent : la fiche le dit, la neige et le danger restent valables.
    const options = donnees.acces?.[v.face.id]?.options;
    if (v.statut !== 'normale' || !options) continue;
    if (!options.length) { v.statut = 'sans_acces'; continue; }
    v.ferme = lieuBloquant(donnees, options, t.date);
    v.engage = options.every((o) => o.engage);
  }
  return vues;
}
/** En dessous de cet écart dans la journée, sur la neige comme sur le danger, aucune heure ne se détache. */
const ECART_HEURES = 3;
/** Heure à conseiller ce jour-là, ou `null` quand toutes se valent. */
export function heureConseillee(d: Donnees, v: VueFace, jour: number, nbHeures: number): number | null {
  const c = d.conditions?.faces?.[v.face.id];
  const ecart = (l: number[] | undefined) => { const x = l?.slice(jour * nbHeures, (jour + 1) * nbHeures) ?? []; return x.length ? Math.max(...x) - Math.min(...x) : 0; };
  return ecart(c?.q) < ECART_HEURES && ecart(c?.d) < ECART_HEURES ? null : v.jour?.meilleure_heure ?? null;
}
/** Faces dangereuses que les tronçons hors piste d'un accès traversent. */
const traverse = (d: Donnees, o: OptionAcces, idFace: string, dangers: Map<string, VueFace>): VueFace[] =>
  facesTraversees(d, o, idFace).map((id) => dangers.get(id)).filter((v) => v !== undefined);
/** Faces dangereuses sous lesquelles ils passent : une avalanche partie de là-haut arrive jusqu'au chemin. */
const passeSous = (o: OptionAcces, dangers: Map<string, VueFace>): VueFace[] =>
  (o.domine_par ?? []).map((x) => dangers.get(x.face)).filter((v) => v !== undefined);
const menaceDeLoin = (v: VueFace): boolean => (v.niveau ?? NIVEAU_DESSOUS) >= NIVEAU_DESSOUS;

/** 0 : on sait y aller ; 1 : par un accès engagé ; 2 : l'accès est fermé ; 3 : aucun accès trouvé. */
export const rangAcces = (v: VueFace): number => (v.statut === 'sans_acces' ? 3 : v.ferme ? 2 : v.engage ? 1 : 0);
/** Ce qui complique l'accès, en quelques mots. `null` : on y va simplement. */
export const obstacleAcces = (v: VueFace): string | null =>
  v.statut === 'sans_acces' ? 'Aucun itinéraire trouvé' : v.ferme ? texteFerme(v.ferme) : v.engage ? 'Accès engagé' : null;
/** Ordre du classement : d'abord les faces où l'on va le plus simplement, puis la meilleure neige, puis le moindre danger. */
export const parNeige = (a: VueFace, b: VueFace): number => rangAcces(a) - rangAcces(b) || (b.q ?? 0) - (a.q ?? 0) || (a.d ?? 100) - (b.d ?? 100);
export const classable = (v: VueFace): boolean => v.statut === 'normale' || v.statut === 'sans_acces';

export interface Classement { meilleures: VueFace[]; nonSkiables: number; inconnues: number; interdites: VueFace[] }
export function classer(vues: VueFace[], station: IdStation | 'toutes'): Classement {
  const ici = vues.filter((v) => station === 'toutes' || v.face.station === station);
  return {
    meilleures: ici.filter(classable).sort(parNeige),
    nonSkiables: ici.filter((v) => v.statut === 'non_skiable').length,
    inconnues: ici.filter((v) => v.statut === 'inconnue').length,
    interdites: ici.filter((v) => v.statut === 'interdite'),
  };
}

export interface MoyenneStation { station: IdStation; q: number }
/** La neige de chaque station dans son ensemble : moyenne de ses faces, au prorata de leur surface. La meilleure d'abord. */
export function moyennesStations(vues: VueFace[]): MoyenneStation[] {
  return idsStations.flatMap((station) => {
    const faces = vues.filter((v) => v.face.station === station && v.q !== null && v.statut !== 'interdite');
    const surface = faces.reduce((s, v) => s + v.face.surface_ha, 0);
    return surface > 0 ? [{ station, q: faces.reduce((s, v) => s + (v.q ?? 0) * v.face.surface_ha, 0) / surface }] : [];
  }).sort((a, b) => b.q - a.q);
}

// ───────────────────────────── Météo ─────────────────────────────

const NOM_CIEL: Record<Ciel, string> = {
  soleil: 'Grand soleil', voile: 'Soleil voilé', variable: 'Éclaircies', couvert: 'Couvert', neige: 'Neige', neige_forte: 'Neige soutenue', pluie: 'Pluie', orage: 'Orage',
};
export const nomCiel = (c: Ciel): string => NOM_CIEL[c] ?? 'Temps inconnu';

export interface TempsCreneau { ciel: Ciel; t: number | null; alt: number | null; vent: number | null; precis: boolean }
/** Le temps qu'il fait au créneau : heure par heure sous 72 h, sinon la tendance du jour. */
export function tempsAuCreneau(d: Donnees, station: IdStation, t: Instant): TempsCreneau | null {
  const s = d.meteo?.stations?.[station];
  if (!s) return null;
  const alt = s.niveaux?.find((n) => n.id === 'milieu')?.alt ?? null;
  const h = s.horaire;
  const i = h?.temps?.findIndex((iso) => {
    const dt = new Date(iso);
    return dateParis(dt) === t.date && Number(HEURE_PARIS.format(dt)) === t.h;
  }) ?? -1;
  const jour = s.jours?.find((j) => j.date === t.date);
  if (h && i >= 0) {
    const neige = h.neige_cm?.milieu?.[i] ?? 0;
    const pluie = h.pluie_mm?.milieu?.[i] ?? 0;
    const nuages = h.nebulosite?.[i];
    const ciel: Ciel = neige >= 1.5 ? 'neige_forte' : neige >= 0.1 ? 'neige' : pluie >= 0.2 ? 'pluie'
      : nuages === undefined ? (jour?.ciel ?? 'variable') : nuages < 20 ? 'soleil' : nuages < 50 ? 'voile' : nuages < 85 ? 'variable' : 'couvert';
    return { ciel, t: h.t?.milieu?.[i] ?? null, alt, vent: h.vent_kmh?.[i] ?? null, precis: true };
  }
  if (!jour) return null;
  return { ciel: jour.ciel, t: jour.t_max?.milieu ?? null, alt, vent: jour.vent_kmh ?? null, precis: false };
}
export function meteoDuJour(d: Donnees, station: IdStation | 'toutes', date: string): JourMeteo | null {
  const id = station === 'toutes' ? 'meribel' : station;
  return d.meteo?.stations?.[id]?.jours?.find((j) => j.date === date) ?? null;
}

// ───────────────────────────── Accès ─────────────────────────────

export const TYPE_SEGMENT: Record<SegmentAcces['type'], { nom: string; couleur: string }> = {
  remontee: { nom: 'Remontée', couleur: '#10263b' },
  piste: { nom: 'Piste', couleur: '#0a7f78' },
  traversee: { nom: 'Traversée', couleur: '#c026a3' },
  montee: { nom: 'Montée à pied', couleur: '#6d28d9' },
  descente: { nom: 'Descente de la face', couleur: '#e0005c' },
  sortie: { nom: 'Retour au domaine', couleur: '#0a7f78' },
};

export interface Lieu { type: 'remontee' | 'piste'; id: string; nom: string; etat: EtatOuverture }
export interface OptionVue {
  option: OptionAcces;
  remontees: Lieu[];
  /** Remontées et pistes du trajet fermées au dernier relevé. */
  fermees: Lieu[];
  /** Faces dangereuses que cet accès traverse. */
  exposees: string[];
  /** Faces dangereuses d'où une avalanche peut descendre jusqu'au chemin. */
  dessous: string[];
  /** Pente rencontrée, si elle atteint la limite du jour. */
  raide: number | null;
}
/** Ce qu'un accès a de plus dangereux, en quelques mots. `null` si rien à signaler. */
export const pointNoir = (o: OptionVue): string | null =>
  o.option.engage ? 'accès engagé' : o.exposees.length ? 'traverse une pente dangereuse' : o.dessous.length ? 'passe sous une pente dangereuse' : o.raide !== null ? `pente de ${Math.round(o.raide)}°` : null;
export const estFermee = (e: EtatOuverture): boolean => e === 'ferme' || e === 'hors_saison';
export const texteFerme = (l: Lieu): string => `${l.type === 'piste' ? 'Piste fermée' : 'Remontée fermée'} : ${l.nom}`;

/** Remontées (dans l'ordre), puis pistes du trajet. */
function lieux(d: Donnees, o: OptionAcces): Lieu[] {
  const res: Lieu[] = [...new Set(o.remontees ?? [])].map((id) => ({
    type: 'remontee', id,
    nom: d.remontees?.features.find((f) => f.properties.id === id)?.properties.nom ?? o.segments?.find((s) => s.ref === id)?.nom ?? 'sans nom',
    etat: d.domaine?.remontees?.[id] ?? 'inconnu',
  }));
  for (const s of o.segments ?? []) {
    if (s.type === 'piste' && s.ref && !res.some((l) => l.id === s.ref)) res.push({ type: 'piste', id: s.ref, nom: s.nom ?? 'sans nom', etat: d.domaine?.pistes?.[s.ref]?.etat ?? 'inconnu' });
  }
  return res;
}
/**
 * Dernier jour pour lequel un « fermé » relevé veut dire quelque chose : le lendemain du relevé. En fin de
 * journée, tant que la station n'a pas annoncé le lendemain, tout est fermé et cela ne dit rien du lendemain.
 */
function fermetureValable(d: Donnees): string {
  if (!d.domaine) return '';
  const releve = new Date(d.domaine.releve_le);
  const finDeJournee = Number(HEURE_PARIS.format(releve)) >= 16 && !Object.values(d.domaine.remontees ?? {}).includes('prevision');
  return dateParis(new Date(releve.getTime() + (finDeJournee ? 0 : 86_400_000)));
}
/** Ce qui empêche d'emprunter tous ces accès ce jour-là. « Hors saison » vaut toute la semaine, faute d'annonce contraire. */
function lieuBloquant(d: Donnees, options: OptionAcces[], date: string): Lieu | null {
  const proche = date <= fermetureValable(d);
  const bloquants = options.map((o) => lieux(d, o).find((l) => l.etat === 'hors_saison' || (proche && l.etat === 'ferme')));
  return bloquants.every((l) => l !== undefined) ? bloquants[0] ?? null : null;
}

// Un accès hors piste peut couper une AUTRE face, parfois plus dangereuse que celle où il mène.
const TRAVERSEE_MIN_M = 50;   // en dessous, c'est un tracé qui longe une limite
const PAS_M = 25;
interface Contour { id: string; b: Emprise; anneaux: Position[][] }
const contours = new WeakMap<object, Contour[]>();
const traversees = new WeakMap<OptionAcces, string[]>();

function dedans(c: Contour, x: number, y: number): boolean {
  if (x < c.b[0] || x > c.b[2] || y < c.b[1] || y > c.b[3]) return false;
  let oui = false;
  for (const a of c.anneaux) for (let i = 0, j = a.length - 1; i < a.length; j = i++) {
    if ((a[i][1] > y) !== (a[j][1] > y) && x < ((a[j][0] - a[i][0]) * (y - a[i][1])) / (a[j][1] - a[i][1]) + a[i][0]) oui = !oui;
  }
  return oui;
}
/** Faces coupées par les tronçons hors piste d'un accès. Ne dépend pas de l'heure : calculé une fois. */
function facesTraversees(d: Donnees, o: OptionAcces, idFace: string): string[] {
  const connu = traversees.get(o);
  if (connu) return connu;
  if (!d.faces) return [];
  let cs = contours.get(d.faces);
  if (!cs) {
    cs = d.faces.features.map((f) => ({ id: f.properties.id, b: emprise([f.geometry]) ?? [0, 0, 0, 0] as Emprise, anneaux: f.geometry.type === 'Polygon' ? f.geometry.coordinates : f.geometry.coordinates.flat() }));
    contours.set(d.faces, cs);
  }
  const metresDedans = new Map<string, number>();
  for (const s of o.segments ?? []) {
    if (s.type === 'remontee' || s.type === 'piste') continue;
    for (let i = 1; i < (s.coords?.length ?? 0); i++) {
      const [a, b] = [s.coords[i - 1], s.coords[i]];
      const long = ecartMetres(a, b);
      const n = Math.max(1, Math.ceil(long / PAS_M));
      for (let k = 0; k < n; k++) {
        const f = (k + 0.5) / n;
        for (const c of cs) {
          if (c.id !== idFace && dedans(c, a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)) metresDedans.set(c.id, (metresDedans.get(c.id) ?? 0) + long / n);
        }
      }
    }
  }
  const res = [...metresDedans].filter(([, m]) => m >= TRAVERSEE_MIN_M).map(([id]) => id);
  traversees.set(o, res);
  return res;
}

/**
 * Méthode de réduction : la pente par laquelle le trajet atteint la limite du jour, ou `null`. La descente se juge à la
 * limite de la face ; l'approche et le retour, qui passent par d'autres versants, à la plus basse limite du jour.
 */
function penteExcessive(o: OptionAcces, v: VueFace): number | null {
  const descente = o.pente_max_descente ?? 0;
  const retour = Math.min(descente, Math.max(0, ...(o.segments ?? []).filter((s) => s.type === 'sortie').map((s) => s.pente_max)));
  const hors = Math.max(o.pente_max_approche ?? 0, retour);
  const trop = (pente: number, limite: number | null) => (limite !== null && pente >= limite - MARGE_TRAJET ? pente : null);
  const pentes = [trop(descente, v.limite), trop(hors, v.limiteTrajet)].filter((p) => p !== null);
  return pentes.length ? Math.max(...pentes) : null;
}

/** Options d'accès ; celles qui sont fermées passent en dernier, les plus dangereuses juste avant. `null` = fichier ou face manquants. */
export function optionsAcces(d: Donnees, idFace: string, vues: VueFace[]): OptionVue[] | null {
  const acces = d.acces?.[idFace];
  if (!acces) return null;
  const vue = vues.find((v) => v.face.id === idFace);
  const dangers = new Map(vues.filter((v) => v.dangereuse).map((v) => [v.face.id, v]));
  const noms = (l: VueFace[]) => l.map((v) => v.face.nom);
  const liste = (acces.options ?? []).map((option): OptionVue => {
    const tous = lieux(d, option);
    const traversees = traverse(d, option, idFace, dangers);
    const sous = passeSous(option, dangers).filter((v) => !traversees.includes(v));
    return {
      option, remontees: tous.filter((l) => l.type === 'remontee'), fermees: tous.filter((l) => estFermee(l.etat)),
      exposees: noms(traversees), dessous: noms(sous.filter(menaceDeLoin)),
      raide: vue ? penteExcessive(option, vue) : null,
    };
  });
  const rang = (o: OptionVue) => 2 * Number(o.fermees.length > 0) + Number(pointNoir(o) !== null);
  return liste.sort((a, b) => rang(a) - rang(b));
}

const RAD = Math.PI / 180;
export function ecartMetres(a: Position, b: Position): number {
  const x = (b[0] - a[0]) * RAD * Math.cos(((a[1] + b[1]) / 2) * RAD);
  const y = (b[1] - a[1]) * RAD;
  return Math.hypot(x, y) * 6_371_000;
}

/** Position [lon, lat] à `dist` mètres du départ, en calant chaque segment du profil sur son tracé. */
export function positionSurTrace(o: OptionAcces, dist: number): [number, number] | null {
  const profil = o.profil ?? [];
  if (!profil.length || !o.segments?.length) return null;
  let iseg = profil[profil.length - 1][2];
  for (let i = 0; i < profil.length; i++) if (profil[i][0] >= dist) { iseg = profil[i][2]; break; }
  const [debut, fin] = bornesSegment(o, iseg);
  const coords = o.segments[iseg]?.coords;
  if (!coords?.length) return null;
  const part = fin > debut ? Math.min(1, Math.max(0, (dist - debut) / (fin - debut))) : 0;
  const pas = coords.slice(1).map((c, i) => ecartMetres(coords[i], c));
  let reste = part * pas.reduce((s, p) => s + p, 0);
  for (let i = 0; i < pas.length; i++) {
    if (reste <= pas[i] || i === pas.length - 1) {
      const k = pas[i] > 0 ? Math.min(1, reste / pas[i]) : 0;
      return [coords[i][0] + (coords[i + 1][0] - coords[i][0]) * k, coords[i][1] + (coords[i + 1][1] - coords[i][1]) * k];
    }
    reste -= pas[i];
  }
  return [coords[0][0], coords[0][1]];
}
function bornesSegment(o: OptionAcces, iseg: number): [number, number] {
  const points = o.profil.filter((p) => p[2] === iseg);
  if (!points.length) return [0, 0];
  const avant = o.profil.filter((p) => p[2] < iseg).at(-1);
  return [avant ? avant[0] : points[0][0], points[points.length - 1][0]];
}
/** L'inverse : la distance du profil la plus proche d'un point de la carte. */
export function distanceSurTrace(o: OptionAcces, point: [number, number]): number | null {
  const total = o.profil?.at(-1)?.[0] ?? 0;
  let mieux: number | null = null;
  let ecart = Infinity;
  for (let i = 0; i <= 120; i++) {
    const dist = (total * i) / 120;
    const p = positionSurTrace(o, dist);
    if (!p) continue;
    const e = ecartMetres(p, point);
    if (e < ecart) { ecart = e; mieux = dist; }
  }
  return mieux;
}

const xml = (s: string) => s.replace(/[<>&"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' })[c]!);
export function gpx(face: Face, o: OptionAcces): string {
  const mention = o.origine === 'calcule' ? 'Tracé calculé, non vérifié sur le terrain.' : `Tracé documenté${o.source ? ` : ${o.source.nom}` : ''}.`;
  const segments = o.segments.map((s) => `    <trkseg>\n${s.coords.map((c) => `      <trkpt lat="${c[1]}" lon="${c[0]}">${Number.isFinite(c[2]) ? `<ele>${c[2]}</ele>` : ''}</trkpt>`).join('\n')}\n    </trkseg>`).join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="Pow Maxing" xmlns="http://www.topografix.com/GPX/1/1">
  <metadata><name>${xml(`${face.nom}, ${o.titre}`)}</name><desc>${xml(mention)}</desc></metadata>
  <wpt lat="${face.entree[1]}" lon="${face.entree[0]}"><ele>${face.entree[2]}</ele><name>Entrée de la face</name></wpt>
  <trk>
    <name>${xml(face.nom)}</name><desc>${xml(mention)}</desc>
${segments}
  </trk>
</gpx>
`;
}
export function telecharger(nom: string, contenu: string): void {
  const url = URL.createObjectURL(new Blob([contenu], { type: 'application/gpx+xml' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = nom;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ───────────────────────────── Divers ─────────────────────────────

export type Emprise = [number, number, number, number];
export function emprise(geometries: Iterable<{ coordinates: unknown }>): Emprise | null {
  const b: Emprise = [Infinity, Infinity, -Infinity, -Infinity];
  const visiter = (c: unknown): void => {
    if (!Array.isArray(c)) return;
    if (typeof c[0] === 'number' && typeof c[1] === 'number') {
      b[0] = Math.min(b[0], c[0]); b[1] = Math.min(b[1], c[1]); b[2] = Math.max(b[2], c[0]); b[3] = Math.max(b[3], c[1]);
    } else c.forEach(visiter);
  };
  for (const g of geometries) visiter(g.coordinates);
  return Number.isFinite(b[0]) ? b : null;
}
export const altitudes = (f: Face): string => `${metres(f.alt_min).replace(/\sm$/, '')} à ${metres(f.alt_max)}`;
export const resumeAcces = (o: OptionAcces): string => `${distance(o.distance_m)}, ${metres(o.montee_a_pied_m)} de montée à pied`;
export const idsStations = STATIONS.map((s) => s.id);
