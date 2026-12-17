/**
 * CONTRATS DE DONNÉES — source unique de vérité entre le pipeline Python et le site.
 *
 * Toute sortie JSON du pipeline DOIT respecter ces types. On ne modifie ce fichier
 * qu'en accord avec le coordinateur : il casse tout le monde s'il change.
 *
 *   /data/statique/*  construit une fois (terrain, faces, remontées, itinéraires)
 *   /data/direct/*    régénéré à chaque mise à jour (6 fois par jour)
 *
 * Conventions : altitudes en m, distances en m, neige en cm, vent en km/h, températures en °C,
 * angles en degrés (0 = nord, sens horaire), coordonnées [lon, lat] WGS84,
 * dates ISO 8601 avec fuseau, jours "AAAA-MM-JJ", heures locales Europe/Paris.
 */

export type IdStation = 'courchevel' | 'meribel' | 'menuires' | 'valthorens' | 'orelle';
export type Orientation = 'N' | 'NE' | 'E' | 'SE' | 'S' | 'SO' | 'O' | 'NO';

/** État de surface de la neige. L'ordre de cette liste sert d'index dans grille.json. */
export const TYPES_NEIGE = [
  'poudreuse',    // 0  froide, profonde, peu touchée par le vent
  'fraiche',      // 1  quelques cm frais sur un fond plus dur
  'froide',       // 2  vieille poudre, neige froide tracée ou à faces planes
  'ventee',       // 3  travaillée par le vent, cartonnée, plaquée
  'printemps',    // 4  transformée, décaillée en surface ("moquette")
  'croute',       // 5  croûte de regel ou soufflée, cassante
  'dure',         // 6  béton, glace, neige très dure
  'humide',       // 7  lourde, collante, soupe
  'insuffisante', // 8  pas assez de neige pour skier
] as const;
export type TypeNeige = (typeof TYPES_NEIGE)[number];

/** Classement interne du modèle : le site n'en tire que « non_skiable » et « a_eviter » (danger fort). Il n'écarte aucune face pour son danger. */
export type Conseil = 'favorable' | 'prudence' | 'a_eviter' | 'non_skiable';

// ───────────────────────────── STATIQUE ─────────────────────────────

/** faces.geojson — FeatureCollection<Polygon | MultiPolygon, Face> */
export interface Face {
  id: string;                  // slug stable : "courchevel-saulire-n-1"
  nom: string;                 // "Face nord de la Saulire"
  station: IdStation;
  secteur: string;             // toponyme de rattachement : "Saulire"
  orientation: Orientation;
  orientation_deg: number;
  alt_min: number;
  alt_max: number;
  alt_moy: number;
  denivele: number;
  pente_moy: number;
  pente_p90: number;           // pente des 10 % les plus raides : sert au danger
  pente_max: number;
  surface_ha: number;
  centre: [number, number];
  entree: [number, number, number];   // point d'entrée haut [lon, lat, alt]
  sortie: [number, number, number];   // point bas
  glacier: boolean;
  zone_protegee: string | null;       // "Réserve naturelle du Plan de Tuéda"…
  interdite: string | null;           // nom de la zone où le ski hors piste est interdit ; alors, aucun accès
  part_piste: number;                 // 0–1 : part de la face à moins de 40 m d'une piste
  pistes: string[];                   // ids des pistes qui la traversent
  piege_terrain: number;              // 0–1 : barres, goulets, replats sous la face
  horizon: number[];                  // 36 angles (tous les 10°) masquant le soleil
  c2c: { id: number; titre: string; cotation: string | null; url: string }[];
}

/** zones.geojson — FeatureCollection<Polygon | MultiPolygon, Zone> : là où le ski hors piste est interdit */
export interface Zone {
  nom: string;
  regle: string;               // "ski hors piste interdit"
  source: string;              // adresse du texte officiel
}

/** remontees.geojson — FeatureCollection<LineString, Remontee>, tracé du bas vers le haut */
export interface Remontee {
  id: string;                  // 10 premiers caractères du feature_id OpenSkiMap
  nom: string;
  type: 'telecabine' | 'telepherique' | 'telesiege' | 'teleski' | 'funiculaire' | 'tapis' | 'autre';
  station: IdStation;
  alt_bas: number;
  alt_haut: number;
  longueur_m: number;
  duree_min: number;           // trajet + attente moyenne
}

/** pistes.geojson — FeatureCollection<LineString, Piste>, tracé du haut vers le bas */
export interface Piste {
  id: string;
  nom: string | null;
  difficulte: 'verte' | 'bleue' | 'rouge' | 'noire' | 'freeride' | 'inconnue';
  station: IdStation;
  alt_haut: number;
  alt_bas: number;
  longueur_m: number;
}

/** reperes.geojson — FeatureCollection<Point, Repere> : sommets, cols, villages pour les étiquettes */
export interface Repere {
  nom: string;
  type: 'sommet' | 'col' | 'station' | 'lac' | 'glacier' | 'refuge';
  alt: number | null;
  rang: 1 | 2 | 3;             // 1 = toujours affiché, 3 = seulement de près
}

/** acces.json — Record<id de face, AccesFace> */
export interface AccesFace {
  options: OptionAcces[];      // de la meilleure à la moins bonne, 1 à 3
}
export interface OptionAcces {
  id: string;
  titre: string;               // "Par le téléphérique de la Saulire"
  origine: 'documente' | 'calcule';
  engage: boolean;             // seul moyen trouvé d'y aller : plus long, plus raide ou plus à pied que d'habitude
  source: { nom: string; url: string } | null;
  remontees: string[];         // ids de toutes les remontées empruntées, dans l'ordre
  segments: SegmentAcces[];
  etapes: string[];            // consignes en français, une phrase chacune
  distance_m: number;
  montee_a_pied_m: number;     // dénivelé positif hors remontées
  denivele_ski_m: number;      // dénivelé de la descente dans la face
  duree_min: number;           // du départ station au sommet de la face
  pente_max_approche: number;  // pente max traversée hors de la face elle-même
  pente_max_descente: number;  // pente dépassée sur au moins 20 m de la descente ou du retour
  profil: [number, number, number][]; // [distance m, altitude m, index du segment]
  avertissements: string[];
  /** Faces raides sous lesquelles passent les tronçons hors piste, et sur combien de mètres. */
  domine_par: { face: string; m: number }[];
}
export interface SegmentAcces {
  type: 'remontee' | 'piste' | 'traversee' | 'montee' | 'descente' | 'sortie';
  nom: string | null;
  ref: string | null;          // id remontée ou piste
  coords: [number, number, number][];
  distance_m: number;
  denivele_m: number;          // signé
  pente_max: number;
}

/**
 * terrain.json + terrain_a.png + terrain_b.png — raster en EPSG:3857, pour colorer la carte
 * côté navigateur sans recharger d'image.
 *   terrain_a : R = orientation (0–255 ↔ 0–360°), V = pente × 2 (°), B = (altitude − 1000) / 10
 *   terrain_b : R = index de station (0–4, 255 = hors domaine), V = 255 si non skiable (forêt, lac, falaise)
 *   Alpha = 255 partout (ne jamais stocker de donnée dans l'alpha).
 */
export interface Terrain {
  largeur: number;
  hauteur: number;
  /** coins [lon, lat] : haut-gauche, haut-droite, bas-droite, bas-gauche (ordre MapLibre) */
  coins: [[number, number], [number, number], [number, number], [number, number]];
  resolution_m: number;
  stations: IdStation[];
}

/**
 * forets.json : forêts de la BD TOPO de l'IGN, pour le fond « Hiver simulé » (la neige s'y voit entre les arbres).
 * Un anneau : premier point en unités depuis `origine`, puis écarts au point précédent, [x0, y0, dx1, dy1, …],
 * 1 unité = `pas` degré. Une forêt : [anneau extérieur, trous…].
 */
export interface Forets {
  origine: [number, number];
  pas: number;
  fermees: number[][][];        // forêt fermée et bois
  ouvertes: number[][][];       // forêt ouverte : plus de neige entre les arbres
}

/**
 * batiments.json : bâtiments de la BD TOPO de l'IGN, en relief sur la carte 3D. Anneaux codés comme forets.json,
 * avec un pas plus fin. Un bâtiment : [anneau extérieur, trous…], au même rang que sa hauteur.
 */
export interface Batiments {
  origine: [number, number];
  pas: number;
  hauteurs: number[];           // m, au dixième ; estimée par les étages (3 m chacun) quand l'IGN ne la donne pas
  contours: number[][][];
}

/**
 * routes.json : routes revêtues de la BD TOPO de l'IGN, déneigées sur le fond « Hiver simulé ». Même codage que
 * forets.json, mais des lignes : premier point en unités depuis l'origine, puis écarts, dernier point compris.
 */
export interface Routes {
  origine: [number, number];
  pas: number;
  largeurs: number[];           // m, largeur de chaussée au dixième ; estimée par le nombre de voies sinon
  traces: number[][];           // au même rang que sa largeur ; au moins deux points
}

/**
 * chemins.json : chemins, routes empierrées et sentiers de la BD TOPO, au format de `Routes`. L'hiver, ils restent
 * enneigés mais dégagent un couloir dans la forêt (fond « Hiver simulé »).
 */
export type Chemins = Routes;

// ───────────────────────────── DIRECT ─────────────────────────────

/**
 * Créneau = un jour et une heure. Les tableaux "par créneau" sont aplatis :
 *   index = indexJour × heures.length + indexHeure
 */
export interface Conditions {
  maquette?: boolean;          // true = fausses données de développement (bandeau obligatoire)
  genere_le: string;
  prochaine_maj: string;
  jours: string[];             // 7 jours, aujourd'hui en premier
  heures: number[];            // [9, 11, 13, 15]
  faces: Record<string, ConditionsFace>;
}
export interface ConditionsFace {
  q: number[];                 // qualité de neige 0–100, par créneau
  n: TypeNeige[];              // type de neige, par créneau
  d: number[];                 // indice de danger 0–100, par créneau
  jours: JourFace[];           // 7
}
export interface JourFace {
  date: string;
  conseil: Conseil;
  score: number;               // 0–100 : qualité pondérée par le danger. Le site classe sur la neige seule (q)
  meilleure_heure: number | null;
  niveau_bera: 1 | 2 | 3 | 4 | 5;  // niveau appliqué à cette face (altitude, versant, moment)
  bera_officiel: boolean;      // false = estimation du modèle
  /** Pente à ne pas dépasser ce jour-là sur cette face (méthode de réduction) : 40, 35, 30 ou 0. null = niveau 1. */
  pente_limite: number | null;
  confiance: number;           // 0–100
  fraiche_24h_cm: number;
  fraiche_72h_cm: number;
  epaisseur_cm: number;
  t_min: number;
  t_max: number;
  vent_kmh: number;
  rafales_kmh: number;
  vent_dir: number;            // d'où vient le vent
  soleil_h: number;            // heures de soleil direct sur la face
  composantes: { fraicheur: number; conservation: number; vent: number; fond: number; visibilite: number };
  facteurs: FacteurDanger[];   // triés du plus aggravant au plus atténuant
  resume: string;              // une ou deux phrases
}
export interface FacteurDanger {
  code: 'bera' | 'pente' | 'versant' | 'altitude' | 'vent' | 'neige_fraiche' | 'sous_couche' | 'redoux' | 'terrain' | 'glacier' | 'donnees' | 'soleil';
  texte: string;
  effet: number;               // points ajoutés (+) ou retirés (−) à l'indice
}

/** grille.json — neige par altitude × orientation : surcouche de carte et rose des neiges */
export interface Grille {
  jours: string[];
  heures: number[];
  stations: IdStation[];
  altitudes: number[];         // croissantes
  orientations: Orientation[]; // 8, dans l'ordre N, NE, E, SE, S, SO, O, NO
  pentes: number[];            // classes de pente pour le danger, ex. [20, 27, 32, 37, 42]
  q: number[];                 // [créneau][station][altitude][orientation] aplati
  n: number[];                 // idem, index dans TYPES_NEIGE
  d: number[];                 // [créneau][altitude][orientation][pente] aplati
}

export type IdNiveau = 'bas' | 'milieu' | 'haut';
export type Ciel = 'soleil' | 'voile' | 'variable' | 'couvert' | 'neige' | 'neige_forte' | 'pluie' | 'orage';

/** meteo.json */
export interface Meteo {
  genere_le: string;
  jours: string[];
  stations: Record<IdStation, MeteoStation>;
}
export interface MeteoStation {
  niveaux: { id: IdNiveau; alt: number; libelle: string }[];
  jours: JourMeteo[];
  horaire: HoraireMeteo;       // 72 heures à partir de maintenant
  /** neige cumulée (cm) en fin de journée au niveau "milieu" ; null au-delà de l'échéance du modèle */
  modeles: { nom: string; cumul_cm: (number | null)[] }[];
}
export interface JourMeteo {
  date: string;
  neige_cm: Record<IdNiveau, { min: number; med: number; max: number }>;
  pluie_mm: Record<IdNiveau, number>;
  t_min: Record<IdNiveau, number>;
  t_max: Record<IdNiveau, number>;
  vent_kmh: number;            // moyen maxi, niveau haut
  rafales_kmh: number;
  vent_dir: number;
  iso0_min: number;
  iso0_max: number;
  limite_pluie_neige: number | null;
  soleil_h: number;
  ciel: Ciel;
  confiance: number;           // 0–100, baisse avec l'échéance et le désaccord des modèles
}
export interface HoraireMeteo {
  temps: string[];
  t: Record<IdNiveau, number[]>;
  neige_cm: Record<IdNiveau, number[]>;
  pluie_mm: Record<IdNiveau, number[]>;
  vent_kmh: number[];
  rafales_kmh: number[];
  vent_dir: number[];
  nebulosite: number[];
  iso0: number[];
}

/**
 * frise.json — neige tombée et qualité de la neige, jour par jour, de J−15 à J+15.
 * D'aujourd'hui à `detail_jusqu_au`, ce sont les chiffres de meteo.json et de conditions.json. Après, une tendance.
 */
export interface Frise {
  genere_le: string;
  aujourdhui: string;
  detail_jusqu_au: string;     // dernier jour de la prévision détaillée (J+6)
  scenarios: string[];         // modèles mondiaux qui donnent la tendance ; vide = pas de tendance
  n_scenarios: number;         // ce qu'ils ont lancé en tout : la tendance en est la moyenne, la fourchette huit sur dix
  stations: Record<IdStation, FriseStation>;
}
export interface FriseStation {
  niveaux: MeteoStation['niveaux'];
  jours: JourFrise[];          // 22 à 31 jours qui se suivent
  semaines: SemaineFrise[];    // du lundi au dimanche, limitées aux jours de la frise
}
/** Un tiers de journée : sa part du total (med), et jusqu'où il peut aller (écart des modèles, puis des scénarios). */
export interface Tiers { min: number; med: number; max: number }
export interface JourFrise {
  date: string;
  neige_cm: Record<IdNiveau, { min: number; med: number; max: number }>;  // tombée ce jour-là ; dans le passé, min = med = max
  /** med réparti entre 0–8 h, 8–16 h et 16–24 h (heure de Paris), au prorata du modèle ; la somme refait med.
   *  null = le modèle ne sait pas répartir. Absent d'une ancienne frise gardée en mémoire. */
  tiers_cm?: Record<IdNiveau, [Tiers, Tiers, Tiers] | null>;
  chute: Record<IdNiveau, number> | null;  // tendance seulement : scénarios sur cent qui voient 10 cm ou plus ce jour-là
  cumul7_cm: Record<IdNiveau, number>;  // tombée en sept jours, ce jour compris
  t: Record<IdNiveau, { min: number; max: number }> | null;  // °C, la plus basse et la plus haute du jour ; tendance : moyenne des scénarios
  en_tombant: Record<IdNiveau, EnTombant | null>;  // la neige du jour au moment où elle tombe ; null = moins d'1 cm
  q: number | null;            // note moyenne de la station, comme sur la carte ; null = pas de calcul
  q_min: number | null;        // fourchette de la tendance ; q_min = q = q_max ailleurs
  q_max: number | null;
  mieux: number | null;        // note moyenne du cinquième de la surface le mieux noté
  poudre: number | null;       // part de la surface en poudreuse ou en neige fraîche, en %
  type: TypeNeige | null;      // neige dominante
  mesure: { alt: number; cm: number } | null;  // neige fraîche mesurée le matin par la station
}
/**
 * La neige qui tombe, notée avant que soleil, vent et jours ne la travaillent : d'après l'air où elle tombe, le vent et
 * la pluie du même jour (modele/chute.py). Moyenne des heures au prorata des centimètres.
 */
export interface EnTombant {
  q: number;                   // 0–100, même échelle de couleurs que les faces
  q_min: number;               // fourchette de la tendance ; q_min = q = q_max ailleurs
  q_max: number;
  genre: GenreChute;
  t: number;                   // °C pendant la chute
  vent: number;                // km/h sur une pente exposée, pendant la chute
  pluie: number;               // % de l'eau du jour tombée en pluie
}
export type GenreChute = 'legere' | 'dense' | 'lourde' | 'ventee' | 'mouillee';
export interface SemaineFrise {
  du: string;
  au: string;
  neige_cm: Record<IdNiveau, { tombe: number; min: number; med: number; max: number }>;  // tombe : jours déjà passés
  q: number | null;            // moyenne des jours
}

/**
 * tendance.json — au-delà de quinze jours : la normale, la prévision saisonnière, les hivers qui ressemblent au nôtre, les
 * grands phénomènes. Rien n'y annonce un jour précis. `null` = source indisponible ou trop ancienne.
 */
export interface Tendance {
  genere_le: string;
  altitude: number;            // où la neige est comptée : 2 400 m
  hivers_normale: number;      // la normale porte sur les N derniers hivers
  depuis: number;              // première année des archives
  periodes: PeriodeTendance[]; // 1 à 5 : deux quinzaines, puis trois mois entiers
  /** Épaisseur du jour ; `rang` = nombre d'hivers, sur `sur`, qui avaient moins de neige à cette date. */
  manteau: { date: string; cm: number; normale: Normale; rang: number; sur: number } | null;
  /** Pacifique : écart de température, et hivers comparables ("2015-16"). classe : −2 La Niña forte … 2 El Niño fort. */
  enso: { saison: string; annee: number; ecart: number; classe: -2 | -1 | 0 | 1 | 2; record: boolean; depuis: number; hivers: string[] } | null;
  /** Oscillation arctique : scénarios jour par jour, et leur valeur en fin de prévision. `effet` : neige en dix jours ici. */
  ao: {
    date: string; jours: string[]; bas: number[]; median: number[]; haut: number[]; scenarios: number;
    fin: Normale; effet: Record<'basse' | 'moyenne' | 'haute', { cm: number; n: number }> | null;
  } | null;
}
/** Huit fois sur dix entre p10 et p90 ; une fois sur deux sous p50. */
export interface Normale { p10: number; p50: number; p90: number }
export interface PeriodeTendance {
  du: string;
  au: string;
  normale: Normale;            // neige tombée, en cm
  /** Cet hiver, d'après la prévision saisonnière. `part` : scénarios sur cent plus neigeux que d'habitude ; `ecart_t` en °C. */
  modele: (Normale & { part: number; ecart_t: number | null; scenarios: number }) | null;
  hivers: { hiver: string; cm: number }[];  // ce qu'ont donné les hivers comparables ; vide pour une quinzaine
  au_dessus: number;           // combien d'entre eux ont dépassé la médiane
  verdict_hivers: VerdictTendance;  // ce que disent ces seuls hivers ; null = trop peu
  verdict: VerdictTendance;    // prévision saisonnière et hivers comparables ensemble ; null = ni l'une ni les autres
}
export type VerdictTendance = 'plus' | 'moins' | 'partage' | null;

/** bulletin.json — risque d'avalanche officiel, complété d'estimations pour les jours suivants */
export interface Bulletin {
  massif: string;
  etat: 'a_jour' | 'perime' | 'absent';
  source: string;
  url: string;
  emis_le: string | null;
  valide_jusqu_a: string | null;
  jours: BulletinJour[];       // 7
  textes: { resume: string | null; stabilite: string | null; qualite: string | null; tendance: string | null };
  situations: { code: number; libelle: string }[];
  /** Jour du bulletin complet d'où viennent les trois champs suivants : un à deux jours de retard. */
  complements_du: string | null;
  neige_fraiche: { date: string; min_cm: number; max_cm: number; prevu?: boolean }[];
  enneigement: { alt: number; nord_cm: number; sud_cm: number }[];
  limite_skiable: { nord: number; sud: number } | null;
}
export interface BulletinJour {
  date: string;
  officiel: boolean;
  niveau_max: 1 | 2 | 3 | 4 | 5;
  paliers: { de: number | null; a: number | null; matin: number; apres_midi: number }[];
  orientations: Orientation[]; // versants les plus dangereux
  commentaire: string | null;
}

/** domaine.json — ce que publient les stations */
export type EtatOuverture = 'ouvert' | 'ferme' | 'prevision' | 'hors_saison' | 'inconnu';
export interface Domaine {
  releve_le: string;
  stations: Record<IdStation, DomaineStation>;
  remontees: Record<string, EtatOuverture>;  // par id
  pistes: Record<string, { etat: EtatOuverture; damee: boolean }>;
}
export interface DomaineStation {
  nom: string;
  neige_bas: { alt: number; cm: number } | null;
  neige_haut: { alt: number; cm: number } | null;
  derniere_chute: { date: string; cm_bas: number | null; cm_haut: number | null } | null;
  qualite: string | null;
  /** `prevues` : ouvertures annoncées par la station pour le lendemain, publiées le soir. */
  remontees: { ouvertes: number; prevues: number; total: number };
  pistes: { ouvertes: number; prevues: number; total: number };
  bulletin: string | null;
  poste: { alt: number; date: string; hauteur_cm: number | null; fraiche_cm: number | null; t: number | null } | null;
  url: string;
}

/** sources.json — fraîcheur de chaque source, affichée dans le site */
export interface EtatSource {
  id: string;
  nom: string;
  role: string;                // "Risque d'avalanche officiel"
  url: string;
  etat: 'ok' | 'degrade' | 'erreur';
  date_donnee: string | null;
  recupere_le: string | null;
  detail: string | null;
}
