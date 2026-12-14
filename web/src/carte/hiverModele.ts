/**
 * Modèle du fond « Hiver simulé » : calculs purs, sans réseau. La photo aérienne de l'IGN (prise l'été) est repeinte en
 * plein hiver. Rien n'est inventé : rochers, forêts, chemins et lacs sont ceux de la photo ; le relief dit où la neige
 * tient et comment le soleil d'hiver l'éclaire. Ce n'est jamais la neige du jour, et l'écran le dit.
 *
 * Chaque dalle est calculée avec une marge prise sur ses voisines : flous, pentes et ombres sont les mêmes des deux
 * côtés d'un bord, aucune couture ne se voit.
 *
 * Réglages vérifiés contre une vraie photo d'hiver (Val Thorens, février 2014 ou avant) : barres rocheuses, couloirs et
 * chemins tombent aux mêmes endroits ; les plaques soufflées par le vent, elles, changent d'un hiver à l'autre.
 */
export const MODELE = {
  /** La neige couvre tout au-dessus de `altPleine`, rien en dessous de `altNulle` (m). */
  altNulle: 800, altPleine: 1200,
  /** Les versants sud bas fondent plus vite : moins de neige au soleil sous `altSud` (m). */
  altSud: 1800, fonteSud: 0.2,
  /** Pente où la neige ne tient plus (°), sur `transition` degrés ; un couloir (creux) la garde jusqu'à +`creux`.
   *  Lendemain de chute : la neige fraîche colle aux pentes raides et aux rochers. */
  penteNue: 54, transition: 10, creux: 8,
  /** Soleil d'hiver bas, au sud-sud-est, vers 11 h en janvier. */
  azimutSoleil: 160, hauteurSoleil: 22,
  /** Ombres portées par les crêtes, cherchées jusqu'à `portee` m vers le soleil. */
  portee: 5000,
  /** Le vent découvre les bosses et les crêtes au-dessus de `altVent` (m), en plaques : ce qui est sombre d'abord. */
  altVent: 1900, bombeVent: 0.6, echelleVent: 1.2, ventFrais: 0.35,
  /** Une forêt ouverte compte pour `ouverte` d'une forêt fermée ; hauteur des arbres (m), pour leur relief et leur ombre.
   *  `neigeArbres` : part des cimes chargée de neige fraîche, côté soleil ; `aiguilles` : vert sombre des conifères. */
  ouverte: 0.6, hauteurArbres: 12, neigeArbres: 0.5, aiguilles: [0.15, 0.2, 0.16],
  /** Lumière d'un grand beau après la chute, comme sur une photo : neige blanc cassé au soleil, jamais éblouissante,
   *  ombre bleu ardoise (le ciel seul l'éclaire). Exposition retenue et épaule longue : chaque bosse au soleil garde
   *  son modelé au lieu de virer au blanc. */
  ciel: [0.34, 0.45, 0.58], soleil: [0.52, 0.47, 0.38],
} as const;

export const T = 256;           // côté d'une dalle
export const MARGE = 64;        // pixels pris aux voisines de chaque côté : assez pour 10 m de flou au plus fin
export const S = T + 2 * MARGE; // côté de la zone calculée
const DEG = 180 / Math.PI;
const borne = (v: number, a = 0, b = 1) => (v < a ? a : v > b ? b : v);
const lisser = (v: number) => { const t = borne(v); return t * t * (3 - 2 * t); };

// ───────── flous ─────────

/** Une passe de moyenne glissante sur 2r + 1 pixels, bords répétés. */
function passe(a: Float32Array, b: Float32Array, l: number, h: number, r: number, horizontale: boolean) {
  const n = horizontale ? l : h, rangs = horizontale ? h : l, pas = horizontale ? 1 : l, saut = horizontale ? l : 1;
  const inv = 1 / (2 * r + 1);
  for (let k = 0; k < rangs; k++) {
    const o = k * saut;
    let s = 0;
    for (let i = -r; i <= r; i++) s += a[o + borne(i, 0, n - 1) * pas];
    for (let i = 0; i < n; i++) {
      b[o + i * pas] = s * inv;
      s += a[o + Math.min(n - 1, i + r + 1) * pas] - a[o + Math.max(0, i - r) * pas];
    }
  }
}
export function moyenne(src: Float32Array, l: number, h: number, r: number): Float32Array {
  const a = new Float32Array(src.length), b = new Float32Array(src.length);
  passe(src, a, l, h, r, true);
  passe(a, b, l, h, r, false);
  return b;
}
/** Proche d'un flou gaussien d'écart type `sigma` pixels : trois moyennes successives. */
export function flou(src: Float32Array, l: number, h: number, sigma: number): Float32Array {
  const r = Math.max(1, Math.round((Math.sqrt(4 * sigma * sigma + 1) - 1) / 2));
  let x = src;
  for (let p = 0; p < 3; p++) x = moyenne(x, l, h, r);
  return x;
}

/** Direction du soleil dans l'image (x vers l'est, y vers le sud). */
const soleilImage = () => {
  const az = MODELE.azimutSoleil / DEG;
  return { dx: Math.sin(az), dy: -Math.cos(az) };
};

// ───────── ombres portées par les crêtes ─────────

/**
 * Ombre portée (0 au soleil, 1 à l'ombre) sur la dalle, calculée sur un relief grossier qui voit loin.
 * `alt` : relief grossier (l × h) ; (u0, v0) : coin haut-gauche de la dalle dans ce relief ; `f` : pixels de la dalle
 * par pixel grossier ; `m` : mètres par pixel grossier. Calcul sur une grille de 65 × 65 points alignée sur les
 * coins de la dalle (les voisines calculent les mêmes points sur leur bord), puis interpolé.
 */
export function ombresPortees(alt: Float32Array, l: number, h: number, u0: number, v0: number, f: number, m: number): Float32Array {
  const N = 64, pas = T / N;
  const val = (u: number, v: number) => {
    const x = borne(u, 0, l - 1.001), y = borne(v, 0, h - 1.001), i = Math.floor(x), j = Math.floor(y), a = x - i, b = y - j, k = j * l + i;
    return (alt[k] * (1 - a) + alt[k + 1] * a) * (1 - b) + (alt[k + l] * (1 - a) + alt[k + l + 1] * a) * b;
  };
  const { dx, dy } = soleilImage();
  const tanEl = Math.tan(MODELE.hauteurSoleil / DEG);
  const K = Math.ceil(MODELE.portee / m);
  const grille = new Float32Array((N + 1) * (N + 1));
  for (let j = 0; j <= N; j++) {
    for (let i = 0; i <= N; i++) {
      const u = u0 + (i * pas) / f, v = v0 + (j * pas) / f, h0 = val(u, v);
      let excedent = -1;
      for (let k = 2; k <= K; k++) {
        const e = (val(u + k * dx, v + k * dy) - h0) / (k * m) - tanEl;
        if (e > excedent) excedent = e;
      }
      grille[j * (N + 1) + i] = lisser(excedent / 0.035 + 0.5);   // bord d'ombre net, à peine adouci
    }
  }
  const sortie = new Float32Array(T * T);
  for (let y = 0; y < T; y++) {
    const gy = (y + 0.5) / pas, j = Math.min(N - 1, Math.floor(gy)), b = gy - j;
    for (let x = 0; x < T; x++) {
      const gx = (x + 0.5) / pas, i = Math.min(N - 1, Math.floor(gx)), a = gx - i, k = j * (N + 1) + i;
      sortie[y * T + x] = (grille[k] * (1 - a) + grille[k + 1] * a) * (1 - b) + (grille[k + N + 1] * (1 - a) + grille[k + N + 2] * a) * b;
    }
  }
  return sortie;
}

// ───────── peinture ─────────

export interface Entrees {
  photo: Uint8ClampedArray;   // S × S × 4, photo IGN avec sa marge
  alt: Float32Array;          // S × S, altitudes (m), même grille
  foret: Float32Array;        // S × S, part de forêt 0 à 1
  piste: Float32Array;        // S × S, piste damée 0 à 1 (OpenSkiMap)
  route: Float32Array;        // S × S, route déneigée 0 à 1 (IGN)
  couloir: Float32Array;      // S × S, couloir sans arbres 0 à 1 : chemin, ligne de remontée, piste
  ombre: Float32Array;        // T × T, ombre portée des crêtes
  m: number;                  // mètres par pixel
}

/** Repeint une dalle : T × T × 4 octets. */
export function peindre({ photo, alt, foret, piste, route, couloir, ombre, m }: Entrees): Uint8ClampedArray {
  const luma = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) luma[i] = (0.3 * photo[4 * i] + 0.59 * photo[4 * i + 1] + 0.11 * photo[4 * i + 2]) / 255;
  const lisse = flou(alt, S, S, 0.9);
  const tasse = flou(alt, S, S, borne(3 / m, 1.2, 6));            // sous la dameuse : plus de petites bosses
  const large = flou(alt, S, S, borne(10 / m, 1, 20));            // une dizaine de mètres : l'échelle des bosses et des couloirs
  const cuvette = moyenne(alt, S, S, Math.round(borne(40 / m, 2, MARGE - 1)));   // le ciel éclaire moins le fond des creux
  // Fenêtres en mètres, pour que le rendu garde son caractère d'un zoom à l'autre.
  const fin = flou(luma, S, S, borne(5 / m, 0.7, 4));                       // grain de la photo : traces, murets, cailloux
  // Arbres, vus sur la photo : sombres et grenus (les conifères sont gris-bleu, pas verts). Le contour des forêts de l'IGN englobe clairières, chemins et
  // couloirs des remontées : il ne sert que d'indice. Hors forêt, les arbres isolés comptent aussi, sous 2 300 m.
  const r1 = borne(1.2 / m, 0.5, 2), r3 = Math.round(borne(4 / m, 1, 5)), r15 = Math.round(borne(7.5 / m, 1, MARGE - 1));
  const carre = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) carre[i] = luma[i] * luma[i];
  const lt = flou(luma, S, S, r1);
  const moyen = moyenne(luma, S, S, r3), moyCarre = moyenne(carre, S, S, r3), alentour = moyenne(luma, S, S, r15);
  const brut = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) {
    const seuil = 0.26 + 0.08 * foret[i];
    const grenu = borne((Math.sqrt(Math.max(0, moyCarre[i] - moyen[i] * moyen[i])) - 0.02) / 0.025);   // l'eau, elle, est lisse
    const limite = borne((2300 + 300 * foret[i] - alt[i]) / 150);
    // Sombre dans l'absolu (forêt dense), ou plus sombre que le pré autour (arbre isolé, mélèze clair).
    const sombre = Math.max(borne((seuil - lt[i]) / 0.07), borne((alentour[i] - lt[i] - 0.03) / 0.06) * borne((0.44 - lt[i]) / 0.06));
    brut[i] = sombre * grenu * limite * (1 - 0.95 * couloir[i]);
  }
  // Un houppier est une masse, pas un contour : on bouche les trous entre ses bords.
  // De près, le haut éclairé d'une cime est clair sur la photo : on remplit la cime sur 1,5 m.
  const plein = flou(brut, S, S, borne(1.5 / m, 0.4, 3));
  const houppier = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) houppier[i] = borne(Math.max(brut[i], (1.4 + 0.4 * borne(1 - m / 2)) * plein[i]));
  const { dx, dy } = soleilImage();
  // Relief des arbres : une cime arrondie, haute de `hauteurArbres`. Elle s'éclaire côté soleil et porte son ombre.
  const H = MODELE.hauteurArbres;
  // Chaque arbre fait sa bosse : sur la photo d'été, le haut d'une cime est plus clair que les creux entre les arbres.
  const bosses = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) bosses[i] = houppier[i] * (0.35 + 0.65 * borne(0.5 + (lt[i] - moyen[i]) / 0.05));
  // Une cime est un cône arrondi, jamais un plateau : pas de plafond.
  const cime = flou(bosses, S, S, borne(1.4 / m, 0.6, 3));
  for (let i = 0; i < S * S; i++) cime[i] *= 1.5;
  const az = MODELE.azimutSoleil / DEG, el = MODELE.hauteurSoleil / DEG;
  const sx = Math.sin(az), sy = Math.cos(az), se = Math.sin(el), ce = Math.cos(el), te = Math.tan(el);
  const portee = Math.min(MARGE - 1, Math.ceil(H / te / m));
  const out = new Uint8ClampedArray(T * T * 4);
  const ciel = MODELE.ciel, sol = MODELE.soleil, aig = MODELE.aiguilles, moyCiel = (ciel[0] + ciel[1] + ciel[2]) / 3;
  const blanc = [0, 0, 0], sec = [0, 0, 0];
  for (let y = 0; y < T; y++) {
    for (let x = 0; x < T; x++) {
      const X = x + MARGE, Y = y + MARGE, i = Y * S + X, o = y * T + x;
      const a = alt[i], l = luma[i], pi = piste[i], ro = route[i] * borne((2450 - a) / 100);   // au-dessus des stations, rien n'est déneigé
      const h = houppier[i];
      // Relief : la piste damée est plus lisse que la neige autour.
      const gx = ((lisse[i + 1] - lisse[i - 1]) * (1 - pi) + (tasse[i + 1] - tasse[i - 1]) * pi) / (2 * m);
      const gy = ((lisse[i + S] - lisse[i - S]) * (1 - pi) + (tasse[i + S] - tasse[i - S]) * pi) / (2 * m);   // vers le sud
      const g = Math.hypot(gx, gy), pente = Math.atan(g) * DEG;
      const direct = Math.max(0, (-gx * sx + gy * sy) * ce + se) / Math.sqrt(g * g + 1);
      // Même calcul, cime des arbres comprise : un côté au soleil, l'autre à l'ombre.
      const tx = gx + (cime[i + 1] - cime[i - 1]) * H / (2 * m), ty = gy + (cime[i + S] - cime[i - S]) * H / (2 * m);
      const directCime = Math.max(0, (-tx * sx + ty * sy) * ce + se) / Math.sqrt(tx * tx + ty * ty + 1);
      const bombe = -(large[i - 1] + large[i + 1] + large[i - S] + large[i + S] - 4 * large[i]) / (m * m) * 100;   // > 0 sur une bosse
      // Où la neige tient : jamais sur les barres raides, mieux dans les couloirs que sur les éperons.
      const penteNue = MODELE.penteNue - MODELE.creux * borne(bombe / 1.5, -1, 1);
      let n = lisser((a - MODELE.altNulle) / (MODELE.altPleine - MODELE.altNulle));
      // Bord de la neige net, en plaques : ce qui est clair sur la photo se couvre d'abord, le rocher sombre reste.
      n *= lisser(((penteNue - pente) / MODELE.transition - 0.5) * 1.3 + 0.5 + 1.2 * (l - fin[i]) + 0.5 * (l - 0.35));
      const sud = borne(-gy / Math.max(g, 1e-6)) * borne(g / 0.25);              // versant tourné vers le sud
      n *= 1 - MODELE.fonteSud * sud * borne((MODELE.altSud - a) / 600);
      // Le vent n'a pas encore tout soufflé : seules les crêtes les plus exposées se découvrent.
      const vent = borne((bombe - MODELE.bombeVent) / MODELE.echelleVent) * borne((a - MODELE.altVent) / 500) * (1 - pi);
      n *= 1 - MODELE.ventFrais * vent * (0.3 + 0.7 * borne((0.45 - l) / 0.2));
      n *= 1 - 0.95 * h;
      n *= 1 - 0.75 * ro;                                                        // route déneigée, neige tassée sur les bords
      // Ombre des arbres : une cime, vers le soleil, plus haute que le rayon qui en vient.
      let arbre = 0;
      const hi = cime[i] * H;
      for (let k = 1; k <= portee; k++) {
        const j = Math.round(Y + k * dy) * S + Math.round(X + k * dx);
        const e = cime[j] * H - hi - k * m * te;
        if (e > 0) arbre = Math.max(arbre, borne(e / 5));
      }
      // Lumière reçue : soleil (sauf ombres portées) et ciel (moins au fond des creux et sous les arbres).
      const ombreTotale = 1 - (1 - 0.9 * ombre[o]) * (1 - 0.85 * arbre);
      const soleilDe = (dir: number) => { const d = dir / se; return (d / (0.4 + 0.6 * d)) * (1 - ombreTotale); };
      const soleil = soleilDe(direct), soleilCime = soleilDe(directCime);
      // Le ciel éclaire mieux ce qui regarde vers le haut et vers le soleil : l'ombre garde le modelé du relief.
      const modele = borne(0.68 + 0.32 / Math.sqrt(g * g + 1) + 0.18 * (direct / se - 1), 0.5, 1.2);
      // Le fond des petits creux reçoit moins de ciel, le haut des bosses un peu plus.
      const creux = 1 - 0.1 * borne(-bombe / 1.5) + 0.04 * borne(bombe / 1.5);
      const voute = (1 - 0.25 * borne((cuvette[i] - a) / (25 + 2 * m))) * (1 - 0.25 * arbre * (1 - h)) * modele * creux;
      // Neige fraîche lisse : elle ne garde que les petites ombres de la photo (bosses, blocs) ; la piste damée, rien.
      const grain = 1 + 0.2 * borne(l - fin[i], -0.1, 0.02) * (1 - pi) + 0.02 * pi;
      // Neige plaquée sur les rochers, en stries : dans les creux et sur les vires que la photo montre claires.
      const stries = lisser(0.45 + 5 * (l - fin[i]) - 0.3 * borne(bombe / 1.5, -1, 1));
      const voile = (0.1 + 0.55 * stries) * borne((pente - 30) / 20) * (1 - h) * (1 - ro);
      // Neige sur les cimes : un givrage léger, un peu plus côté soleil et sur les branches que la photo montre claires.
      const charge = MODELE.neigeArbres * h * lisser((a - MODELE.altNulle) / 500) * borne(0.15 + 0.6 * soleilCime + 3 * (l - fin[i]));
      // Ce qui n'est pas sous la neige : rocher humide gris froid, herbe éteinte, aiguilles des conifères, asphalte.
      // Pas de vert ni de jaune d'été : en hiver, tout ce qui dépasse est gris.
      const pr = photo[4 * i] / 255, pg = photo[4 * i + 1] / 255, pb = photo[4 * i + 2] / 255;
      const froid = (1 - h) * 0.88;
      sec[0] = pr + (l * 0.93 - pr) * froid; sec[1] = pg + (l * 0.99 - pg) * froid; sec[2] = pb + (l * 1.07 - pb) * froid;
      for (let c = 0; c < 3; c++) {
        blanc[c] = (ciel[c] * voute + soleil * sol[c]) * grain;
        const blancCime = ciel[c] * voute + soleilCime * sol[c];
        // Rocher et arbres reçoivent aussi la lumière renvoyée par la neige autour : jamais noirs, même à l'ombre.
        const lumiere = 0.72 * ciel[c] * voute / moyCiel + 0.5 * soleil + 0.06;
        const lumiereCime = 0.65 * ciel[c] * voute / moyCiel + 0.6 * soleilCime + 0.05;
        const sol0 = Math.pow(0.75 * sec[c] + 0.25 * l, 1.2) * lumiere * (1 - ro) + (0.34 + 0.2 * l) * lumiere * ro;   // rocher gris, asphalte
        const arbreC = (aig[c] * 0.75 + 0.25 * sec[c] * 0.5) * lumiereCime * (1 - charge) + blancCime * charge;   // cime : aiguilles et neige
        const nu = sol0 * (1 - h) + arbreC * h;
        let v = nu * (1 - n) + blanc[c] * n;
        v = v * (1 - voile) + blanc[c] * voile;
        // Épaule longue : le plein soleil s'approche du blanc sans l'atteindre, les bosses restent lisibles.
        out[4 * o + c] = 255 * (v < 0.74 ? v : 0.74 + 0.24 * (1 - Math.exp(-(v - 0.74) / 0.24)));
      }
      out[4 * o + 3] = 255;
    }
  }
  return out;
}
