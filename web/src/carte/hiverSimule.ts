import { addProtocol } from 'maplibre-gl';
import { lireStatique } from '../donnees/chargement';
import type { Forets } from '../types/contrats';
import { DEM_TUILES, HIVER_SIMULE, ORTHO_TUILES } from './styleCarte';

/**
 * Fond « Hiver simulé » : la photo aérienne de l'IGN (prise l'été) repeinte en plein hiver, tuile par tuile, dans le
 * navigateur. Rien n'est inventé : rochers, forêts, chemins et lacs sont ceux de la photo ; le relief dit seulement où
 * la neige tient et comment elle est éclairée. Ce n'est jamais la neige du jour, et l'écran le dit.
 *
 * Réglages vérifiés contre une vraie photo d'hiver (Val Thorens, février 2014 ou avant) : barres rocheuses et chemins
 * tombent aux mêmes endroits ; les plaques soufflées par le vent, elles, changent d'un hiver à l'autre.
 */
export const MODELE = {
  /** La neige couvre tout au-dessus de `altPleine`, rien en dessous de `altNulle` (m). */
  altNulle: 900, altPleine: 1300,
  /** Au-delà de `penteNue`, plus de neige (barres rocheuses) ; elle s'amincit sur `transition` degrés avant. */
  penteNue: 52, transition: 14,
  /** Soleil d'hiver bas, au sud-sud-est : les faces nord restent bleutées, dans l'ombre. */
  azimutSoleil: 160, hauteurSoleil: 22,
  /** Le vent découvre les bosses et les crêtes au-dessus de `altVent` (m), en plaques : ce qui est sombre d'abord. */
  altVent: 1900, bombeVent: 0.6, echelleVent: 1.2,
  /** Dans une forêt fermée, la neige n'apparaît qu'entre les arbres. Une forêt ouverte compte pour `ouverte`. */
  ouverte: 0.6,
} as const;

const T = 256;          // côté d'une tuile de photo
const R = 512;          // côté d'une tuile de relief : celle du niveau z − 1 couvre 2 × 2 tuiles de photo, au même pas
const DEG = 180 / Math.PI;
const borne = (v: number, a = 0, b = 1) => (v < a ? a : v > b ? b : v);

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
/** Moyenne sur un carré de 2r + 1 pixels. */
function moyenne(src: Float32Array, l: number, h: number, r: number): Float32Array {
  const a = new Float32Array(src.length), b = new Float32Array(src.length);
  passe(src, a, l, h, r, true);
  passe(a, b, l, h, r, false);
  return b;
}
/** Proche d'un flou gaussien d'écart type `sigma` pixels : trois moyennes successives. */
function flou(src: Float32Array, l: number, h: number, sigma: number): Float32Array {
  const r = Math.max(1, Math.round((Math.sqrt(4 * sigma * sigma + 1) - 1) / 2));
  let x = src;
  for (let p = 0; p < 3; p++) x = moyenne(x, l, h, r);
  return x;
}

// ───────── relief : où la neige tient, comment elle est éclairée ─────────

interface Relief { neige: Float32Array; vent: Float32Array; soleil: Float32Array }

/** `alt` : R × R altitudes ; `m` : mètres par pixel. */
export function calculerRelief(alt: Float32Array, m: number): Relief {
  const lisse = flou(alt, R, R, 1.2);
  const large = flou(alt, R, R, borne(10 / m, 1, 12));   // une dizaine de mètres : l'échelle des bosses que le vent balaie
  const neige = new Float32Array(R * R), vent = new Float32Array(R * R), soleil = new Float32Array(R * R);
  const az = MODELE.azimutSoleil / DEG, el = MODELE.hauteurSoleil / DEG;
  const sx = Math.sin(az), sy = Math.cos(az), te = Math.tan(el), ce = Math.cos(el);
  for (let y = 0; y < R; y++) {
    const ym = Math.max(0, y - 1), yp = Math.min(R - 1, y + 1);
    for (let x = 0; x < R; x++) {
      const xm = Math.max(0, x - 1), xp = Math.min(R - 1, x + 1), i = y * R + x;
      const gx = (lisse[y * R + xp] - lisse[y * R + xm]) / ((xp - xm) * m);
      const gy = (lisse[yp * R + x] - lisse[ym * R + x]) / ((yp - ym) * m);   // vers le sud : les lignes descendent
      const pente = Math.atan(Math.hypot(gx, gy)) * DEG;
      soleil[i] = borne((-gx * sx + gy * sy + te) / Math.sqrt(gx * gx + gy * gy + 1) * ce);
      const bombe = -(large[y * R + xm] + large[y * R + xp] + large[ym * R + x] + large[yp * R + x] - 4 * large[i]) / (m * m) * 100;
      vent[i] = borne((bombe - MODELE.bombeVent) / MODELE.echelleVent) * borne((alt[i] - MODELE.altVent) / 500);
      neige[i] = borne((alt[i] - MODELE.altNulle) / (MODELE.altPleine - MODELE.altNulle)) * borne((MODELE.penteNue - pente) / MODELE.transition);
    }
  }
  return { neige, vent, soleil };
}

// ───────── peinture ─────────

/**
 * Repeint une tuile de photo. `rel` couvre 2 × 2 tuiles ; (qx, qy) dit laquelle est la nôtre. `foret` : 0 à 1, par pixel.
 */
export function peindre(photo: Uint8ClampedArray, rel: Relief, qx: number, qy: number, foret: Float32Array, m: number): Uint8ClampedArray {
  const luma = new Float32Array(T * T);
  for (let i = 0; i < T * T; i++) luma[i] = (0.3 * photo[4 * i] + 0.59 * photo[4 * i + 1] + 0.11 * photo[4 * i + 2]) / 255;
  // Fenêtres en mètres, pour que le rendu ne change pas de caractère d'un zoom à l'autre.
  const voisinage = moyenne(luma, T, T, Math.round(borne(7.5 / m, 1, 7)));   // un houppier est plus sombre que ses abords
  const fin = flou(luma, T, T, borne(5 / m, 0.7, 4));                       // grain de la photo : traces, murets, cailloux
  const out = new Uint8ClampedArray(T * T * 4);
  for (let y = 0; y < T; y++) {
    for (let x = 0; x < T; x++) {
      const i = y * T + x, j = (qy * T + y) * R + qx * T + x, l = luma[i];
      const trouee = borne((l - voisinage[i] + 0.02) / 0.07);
      const sombre = borne((0.45 - l) / 0.2);
      const n = rel.neige[j] * (1 - 0.85 * rel.vent[j] * (0.3 + 0.7 * sombre)) * (1 - foret[i] * (0.62 - 0.55 * trouee));
      const s = rel.soleil[j], e = 0.8 + 0.22 * s + 0.6 * (l - fin[i]), k = 0.7 + 0.3 * s;
      const blanc = [0.97 * e - 0.07 * (1 - s), 0.98 * e - 0.03 * (1 - s), e + 0.04 * (1 - s)];
      for (let c = 0; c < 3; c++) {
        const roche = (0.75 * photo[4 * i + c] / 255 + 0.25 * l) * k;   // la vraie photo, en lumière d'hiver
        out[4 * i + c] = 255 * (roche * (1 - n) + blanc[c] * n);
      }
      out[4 * i + 3] = 255;
    }
  }
  return out;
}

// ───────── forêts ─────────

/** Forêts en coordonnées Web Mercator normalisées (0 à 1), avec leur emprise, prêtes à dessiner à tout zoom. */
interface Foret { anneaux: Float64Array[]; x0: number; y0: number; x1: number; y1: number }
let forets: Promise<{ fermees: Foret[]; ouvertes: Foret[] }> | null = null;

const mx = (lon: number) => (lon + 180) / 360;
const my = (lat: number) => (1 - Math.asinh(Math.tan(lat / DEG)) / Math.PI) / 2;

function decoder(f: Forets, liste: number[][][]): Foret[] {
  return liste.map((anneaux) => {
    let x0 = 1, y0 = 1, x1 = 0, y1 = 0;
    const a = anneaux.map((v) => {
      const p = new Float64Array(v.length);
      let u = 0, w = 0;
      for (let k = 0; k < v.length; k += 2) {
        u += v[k]; w += v[k + 1];
        const X = mx(f.origine[0] + u * f.pas), Y = my(f.origine[1] + w * f.pas);
        p[k] = X; p[k + 1] = Y;
        x0 = Math.min(x0, X); x1 = Math.max(x1, X); y0 = Math.min(y0, Y); y1 = Math.max(y1, Y);
      }
      return p;
    });
    return { anneaux: a, x0, y0, x1, y1 };
  });
}

function chargerForets() {
  if (!forets) {
    forets = lireStatique<Forets>('forets.json', async (r) => {
      const x = (await r.json()) as Forets;
      return Array.isArray(x?.fermees) && Array.isArray(x?.ouvertes) && Array.isArray(x?.origine) ? x : null;
    }).then((f) => {
      if (!f) throw new Error('forêts indisponibles');
      return { fermees: decoder(f, f.fermees), ouvertes: decoder(f, f.ouvertes) };
    });
    // Une panne passagère ne doit pas condamner le fond jusqu'au rechargement de la page.
    forets.catch(() => { forets = null; });
  }
  return forets;
}

/** Part de forêt par pixel de la tuile (z, x, y) : 1 en forêt fermée, `MODELE.ouverte` en forêt ouverte. */
async function masqueForet(z: number, x: number, y: number): Promise<Float32Array> {
  const { fermees, ouvertes } = await chargerForets();
  const n = 2 ** z, ax = x / n, ay = y / n, bx = (x + 1) / n, by = (y + 1) / n, w = T * n;
  const toile = new OffscreenCanvas(T, T);
  const ctx = toile.getContext('2d', { willReadFrequently: true })!;
  ctx.globalCompositeOperation = 'lighter';
  const dessiner = (liste: Foret[], couleur: string) => {
    ctx.fillStyle = couleur;
    for (const f of liste) {
      if (f.x1 < ax || f.x0 > bx || f.y1 < ay || f.y0 > by) continue;
      const chemin = new Path2D();
      for (const p of f.anneaux) {
        chemin.moveTo(p[0] * w - x * T, p[1] * w - y * T);
        for (let k = 2; k < p.length; k += 2) chemin.lineTo(p[k] * w - x * T, p[k + 1] * w - y * T);
        chemin.closePath();
      }
      ctx.fill(chemin, 'evenodd');
    }
  };
  dessiner(fermees, '#ff0000');
  dessiner(ouvertes, '#00ff00');
  const px = ctx.getImageData(0, 0, T, T).data;
  const part = new Float32Array(T * T);
  for (let i = 0; i < T * T; i++) part[i] = Math.max(px[4 * i], MODELE.ouverte * px[4 * i + 1]) / 255;
  return flou(part, T, T, 0.8);
}

// ───────── tuiles ─────────

async function pixels(adresse: string, signal?: AbortSignal, taille = T): Promise<Uint8ClampedArray> {
  const r = await fetch(adresse, { signal });
  if (!r.ok) throw new Error(`${r.status} ${adresse}`);
  // Altitudes codées dans les couleurs : aucune correction de couleur ni de transparence ne doit les toucher.
  const image = await createImageBitmap(await r.blob(), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
  const toile = new OffscreenCanvas(taille, taille);
  const ctx = toile.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(image, 0, 0, taille, taille);
  image.close();
  return ctx.getImageData(0, 0, taille, taille).data;
}

const tuile = (modele: string, z: number, x: number, y: number) => modele.replace('{z}', String(z)).replace('{x}', String(x)).replace('{y}', String(y));
const metresParPixel = (z: number, y: number) => 40075016.7 * Math.cos(Math.atan(Math.sinh(Math.PI * (1 - (2 * (y + 0.5)) / 2 ** z)))) / (T * 2 ** z);

/** Une tuile de relief sert à quatre tuiles de photo voisines : on garde les dernières calculées. */
const reliefs = new Map<string, Promise<Relief>>();
function relief(z: number, x: number, y: number): Promise<Relief> {
  const cle = `${z - 1}/${x >> 1}/${y >> 1}`;
  let p = reliefs.get(cle);
  if (!p) {
    p = pixels(tuile(DEM_TUILES, z - 1, x >> 1, y >> 1), undefined, R).then((px) => {
      const alt = new Float32Array(R * R);
      for (let i = 0; i < R * R; i++) alt[i] = px[4 * i] * 256 + px[4 * i + 1] + px[4 * i + 2] / 256 - 32768;   // terrarium
      return calculerRelief(alt, metresParPixel(z, y));
    });
    p.catch(() => reliefs.delete(cle));
    reliefs.set(cle, p);
    if (reliefs.size > 24) reliefs.delete(reliefs.keys().next().value!);
  }
  return p;
}

let installe = false;
/** À appeler une fois, avant d'ajouter la source : `hiver-simule://{z}/{x}/{y}`. */
export function installerHiverSimule(): void {
  if (installe) return;
  installe = true;
  addProtocol(HIVER_SIMULE, async (params, abandon) => {
    const [z, x, y] = params.url.slice(HIVER_SIMULE.length + 3).split('/').map(Number);
    const [photo, rel, foret] = await Promise.all([pixels(tuile(ORTHO_TUILES, z, x, y), abandon.signal), relief(z, x, y), masqueForet(z, x, y)]);
    const image = new ImageData(peindre(photo, rel, x & 1, y & 1, foret, metresParPixel(z, y)) as Uint8ClampedArray<ArrayBuffer>, T, T);
    return { data: await createImageBitmap(image) };
  });
}
