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
  altNulle: 900, altPleine: 1300,
  /** Les versants sud bas fondent plus vite : moins de neige au soleil sous `altSud` (m). */
  altSud: 1800, fonteSud: 0.3,
  /** Pente où la neige ne tient plus (°), sur `transition` degrés ; un couloir (creux) la garde jusqu'à +`creux`. */
  penteNue: 52, transition: 12, creux: 8,
  /** Soleil d'hiver bas, au sud-sud-est, vers 11 h en janvier. */
  azimutSoleil: 160, hauteurSoleil: 22,
  /** Ombres portées par les crêtes, cherchées jusqu'à `portee` m vers le soleil. */
  portee: 5000,
  /** Le vent découvre les bosses et les crêtes au-dessus de `altVent` (m), en plaques : ce qui est sombre d'abord. */
  altVent: 1900, bombeVent: 0.6, echelleVent: 1.2,
  /** Une forêt ouverte compte pour `ouverte` d'une forêt fermée ; hauteur des arbres pour leur ombre (m). */
  ouverte: 0.6, hauteurArbres: 14,
  /** Lumière : ciel bleuté (seul dans l'ombre) et soleil chaud ; ensemble, une neige blanche qui ne brûle pas au soleil. */
  ciel: [0.62, 0.67, 0.78], soleil: [0.3, 0.26, 0.17],
} as const;

export const T = 256;           // côté d'une dalle
export const MARGE = 32;        // pixels pris aux voisines de chaque côté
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
      grille[j * (N + 1) + i] = lisser(excedent / 0.06 + 0.5);   // pénombre douce au bord de l'ombre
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
  ombre: Float32Array;        // T × T, ombre portée des crêtes
  m: number;                  // mètres par pixel
}

/** Repeint une dalle : T × T × 4 octets. */
export function peindre({ photo, alt, foret, ombre, m }: Entrees): Uint8ClampedArray {
  const luma = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) luma[i] = (0.3 * photo[4 * i] + 0.59 * photo[4 * i + 1] + 0.11 * photo[4 * i + 2]) / 255;
  const lisse = flou(alt, S, S, 1.2);
  const large = flou(alt, S, S, borne(10 / m, 1, 10));          // une dizaine de mètres : l'échelle des bosses et des couloirs
  // Fenêtres en mètres, pour que le rendu garde son caractère d'un zoom à l'autre.
  const voisinage = moyenne(luma, S, S, Math.round(borne(7.5 / m, 1, 7)));   // un houppier est plus sombre que ses abords
  const fin = flou(luma, S, S, borne(5 / m, 0.7, 4));                       // grain de la photo : traces, murets, cailloux
  // Houppiers : sombres dans la forêt. Leur ombre tombe à l'opposé du soleil, sur la neige.
  const houppier = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) houppier[i] = foret[i] * (1 - borne((luma[i] - voisinage[i] + 0.02) / 0.07));
  const { dx, dy } = soleilImage();
  const longueur = Math.min(MARGE - 1, Math.round(MODELE.hauteurArbres / Math.tan(MODELE.hauteurSoleil / DEG) / m * 0.6));

  const az = MODELE.azimutSoleil / DEG, el = MODELE.hauteurSoleil / DEG;
  const sx = Math.sin(az), sy = Math.cos(az), se = Math.sin(el), ce = Math.cos(el);
  const out = new Uint8ClampedArray(T * T * 4);
  const [cr, cg, cb] = MODELE.ciel, [sr, sg, sb] = MODELE.soleil;
  for (let y = 0; y < T; y++) {
    for (let x = 0; x < T; x++) {
      const X = x + MARGE, Y = y + MARGE, i = Y * S + X, o = y * T + x;
      // Relief
      const gx = (lisse[i + 1] - lisse[i - 1]) / (2 * m);
      const gy = (lisse[i + S] - lisse[i - S]) / (2 * m);                       // vers le sud
      const g = Math.hypot(gx, gy), pente = Math.atan(g) * DEG;
      const direct = Math.max(0, (-gx * sx + gy * sy) * ce + se) / Math.sqrt(g * g + 1);
      const bombe = -(large[i - 1] + large[i + 1] + large[i - S] + large[i + S] - 4 * large[i]) / (m * m) * 100;   // > 0 sur une bosse
      const a = alt[i], l = luma[i];
      // Où la neige tient
      const penteNue = MODELE.penteNue - MODELE.creux * borne(bombe / 1.5, -1, 1);
      let n = lisser((a - MODELE.altNulle) / (MODELE.altPleine - MODELE.altNulle)) * borne((penteNue - pente) / MODELE.transition);
      const sud = borne(-gy / Math.max(g, 1e-6)) * borne(g / 0.25);              // versant tourné vers le sud
      n *= 1 - MODELE.fonteSud * sud * borne((MODELE.altSud - a) / 600);
      const vent = borne((bombe - MODELE.bombeVent) / MODELE.echelleVent) * borne((a - MODELE.altVent) / 500);
      n *= 1 - 0.85 * vent * (0.3 + 0.7 * borne((0.45 - l) / 0.2));
      const trouee = borne((l - voisinage[i] + 0.02) / 0.07);
      n *= 1 - foret[i] * (0.62 - 0.55 * trouee);
      // Ombre des arbres : un houppier entre ce point et le soleil.
      let arbre = 0;
      for (let k = 1; k <= longueur; k++) {
        const j = Math.round(Y + k * dy) * S + Math.round(X + k * dx);
        arbre = Math.max(arbre, houppier[j] * (1 - (k - 1) / longueur));
      }
      // Lumière reçue : soleil (sauf ombre portée et ombre des arbres) et ciel.
      const d = direct / se;   // 1 sur le plat ; jusqu'à 2,7 face au soleil, adouci pour garder le modelé
      const soleil = (d / (0.4 + 0.6 * d)) * (1 - 0.88 * ombre[o]) * (1 - 0.65 * arbre);
      const grain = 1 + 0.4 * (l - fin[i]);
      // Rocher en lumière d'hiver ; un voile de neige reste plaqué sur les rochers à l'ombre.
      const voile = 0.16 * (1 - Math.min(1, soleil)) * borne((pente - 30) / 20) * (1 - foret[i]);
      for (let c = 0; c < 3; c++) {
        const p = photo[4 * i + c] / 255, ciel = c === 0 ? cr : c === 1 ? cg : cb, sol = c === 0 ? sr : c === 1 ? sg : sb;
        const blanc = (ciel + soleil * sol) * grain;
        const roche = (0.75 * p + 0.25 * l) * (0.62 * ciel / 0.69 + 0.45 * soleil);
        const v = roche * (1 - n) + blanc * n;
        out[4 * o + c] = 255 * (v * (1 - voile) + blanc * voile);
      }
      out[4 * o + 3] = 255;
    }
  }
  return out;
}
