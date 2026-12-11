import type { Grille, Terrain } from '../types/contrats';
import { RACINE_DONNEES } from '../donnees/chargement';
import { categorieDanger, rvbQualite } from '../donnees/format';
import { dangerSuppose } from './donneesCarte';

/**
 * Surcouches « neige partout » et « danger partout », calculées ici à partir du raster de terrain.
 * Pour chaque heure on prépare une table altitude × orientation (× pente), puis chaque pixel
 * n'est plus qu'une lecture : quelques dizaines de millisecondes pour tout le domaine.
 */
export type ModeSurcouche = 'neige' | 'danger';

interface Pixels { largeur: number; hauteur: number; a: Uint8ClampedArray; b: Uint8ClampedArray }
let pixels: Promise<Pixels | null> | null = null;

async function lirePng(nom: string): Promise<ImageData | null> {
  const r = await fetch(`${RACINE_DONNEES}/statique/${nom}`, { cache: 'no-cache' });
  if (!r.ok || !(r.headers.get('content-type') ?? '').startsWith('image')) return null;
  // Sans conversion de couleur : ces octets sont des mesures, pas des teintes.
  const img = await createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  const toile = document.createElement('canvas');
  toile.width = img.width;
  toile.height = img.height;
  const ctx = toile.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0);
  img.close();
  return ctx.getImageData(0, 0, toile.width, toile.height);
}

/** Sur un très grand raster, un pixel sur deux suffit : la mémoire d'un téléphone est comptée. */
const PIXELS_MAX = 3_500_000;
function charger(): Promise<Pixels | null> {
  pixels ??= Promise.all([lirePng('terrain_a.png'), lirePng('terrain_b.png')]).then(([a, b]) => {
    if (!a || !b || a.width !== b.width || a.height !== b.height) return null;
    const pas = Math.ceil(Math.sqrt((a.width * a.height) / PIXELS_MAX));
    if (pas <= 1) return { largeur: a.width, hauteur: a.height, a: a.data, b: b.data };
    const largeur = Math.floor(a.width / pas);
    const hauteur = Math.floor(a.height / pas);
    const reduire = (src: ImageData) => {
      const s = new Uint32Array(src.data.buffer);
      const d = new Uint32Array(largeur * hauteur);
      for (let y = 0; y < hauteur; y++) for (let x = 0; x < largeur; x++) d[y * largeur + x] = s[y * pas * src.width + x * pas];
      return new Uint8ClampedArray(d.buffer);
    };
    return { largeur, hauteur, a: reduire(a), b: reduire(b) };
  }).catch(() => null);
  void pixels.then((p) => { if (!p) pixels = null; });
  return pixels;
}

const NB_ORIENT = 72;               // pas de 5°
const PENTE_MIN = 10;
const NB_PENTES = 56;               // 10° à 65°, pas de 1°
const couleur = (r: number, v: number, b: number, a = 255): number => ((a << 24) | (b << 16) | (v << 8) | r) >>> 0;

/** Indice bas et part vers l'indice haut dans une échelle croissante. */
function reperer(echelle: number[], v: number): [number, number] {
  if (v <= echelle[0]) return [0, 0];
  for (let i = 1; i < echelle.length; i++) if (v <= echelle[i]) return [i - 1, (v - echelle[i - 1]) / (echelle[i] - echelle[i - 1])];
  return [echelle.length - 1, 0];
}

/** Danger par altitude, orientation et pente. `null` si la grille est incomplète. Sans bulletin fiable : au moins celui d'un risque 3. */
function tableDanger(g: Grille, creneau: number, fiable: boolean): Uint8Array | null {
  const nA = g.altitudes.length;
  const nO = g.orientations.length;
  const nP = g.pentes?.length ?? 0;
  const base = creneau * nA * nO * nP;
  if (!nP || (g.d?.length ?? 0) < base + nA * nO * nP) return null;
  const t = new Uint8Array(256 * NB_ORIENT * NB_PENTES);
  for (let alt = 0; alt < 256; alt++) {
    const [a0, fa] = reperer(g.altitudes, 1000 + alt * 10);
    const a1 = Math.min(nA - 1, a0 + 1);
    for (let o = 0; o < NB_ORIENT; o++) {
      const pos = ((o * 360) / NB_ORIENT / 360) * nO;
      const o0 = Math.floor(pos) % nO;
      const o1 = (o0 + 1) % nO;
      const fo = pos - Math.floor(pos);
      for (let p = 0; p < NB_PENTES; p++) {
        const [p0, fp] = reperer(g.pentes, PENTE_MIN + p);
        const p1 = Math.min(nP - 1, p0 + 1);
        const v = (a: number, oo: number) => {
          const k = base + (a * nO + oo) * nP;
          return g.d[k + p0] * (1 - fp) + g.d[k + p1] * fp;
        };
        const bas = v(a0, o0) * (1 - fo) + v(a0, o1) * fo;
        const haut = v(a1, o0) * (1 - fo) + v(a1, o1) * fo;
        t[(alt * NB_ORIENT + o) * NB_PENTES + p] = Math.round(Math.max(bas * (1 - fa) + haut * fa, fiable ? 0 : dangerSuppose(PENTE_MIN + p)));
      }
    }
  }
  return t;
}

function tableNeige(g: Grille, creneau: number, stations: (string)[]): Uint32Array | null {
  const nS = g.stations.length;
  const nA = g.altitudes.length;
  const nO = g.orientations.length;
  const base = creneau * nS * nA * nO;
  if ((g.q?.length ?? 0) < base + nS * nA * nO) return null;
  const t = new Uint32Array(stations.length * 256 * NB_ORIENT);
  stations.forEach((nom, i) => {
    const s = g.stations.indexOf(nom as Grille['stations'][number]);
    if (s < 0) return; // station inconnue de la grille : transparent
    for (let alt = 0; alt < 256; alt++) {
      const [a0, fa] = reperer(g.altitudes, 1000 + alt * 10);
      const a1 = Math.min(nA - 1, a0 + 1);
      for (let o = 0; o < NB_ORIENT; o++) {
        const pos = (o / NB_ORIENT) * nO;
        const o0 = Math.floor(pos) % nO;
        const o1 = (o0 + 1) % nO;
        const fo = pos - Math.floor(pos);
        const v = (a: number, oo: number) => g.q[base + (s * nA + a) * nO + oo];
        const q = (v(a0, o0) * (1 - fo) + v(a0, o1) * fo) * (1 - fa) + (v(a1, o0) * (1 - fo) + v(a1, o1) * fo) * fa;
        t[(i * 256 + alt) * NB_ORIENT + o] = couleur(...rvbQualite(q));
      }
    }
  });
  return t;
}

/** Image prête à poser sur la carte, ou `null` si un fichier manque (à dire à l'écran). */
export async function calculerSurcouche(mode: ModeSurcouche, g: Grille | null, terrain: Terrain | null, creneau: number, fiable: boolean): Promise<ImageData | null> {
  if (!g || !terrain || !g.altitudes?.length || !g.orientations?.length) return null;
  const px = await charger();
  if (!px) return null;
  const danger = mode === 'danger' ? tableDanger(g, creneau, fiable) : null;
  const neige = mode === 'neige' ? tableNeige(g, creneau, terrain.stations) : null;
  if (!neige && !danger) return null;

  const teintes = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    const h = parseInt(categorieDanger(i).couleur.slice(1), 16);
    teintes[i] = couleur(h >> 16, (h >> 8) & 255, h & 255);
  }
  const orient = new Uint8Array(256);
  for (let i = 0; i < 256; i++) orient[i] = Math.round((i / 255) * NB_ORIENT) % NB_ORIENT;

  const sortie = new ImageData(px.largeur, px.hauteur);
  const d32 = new Uint32Array(sortie.data.buffer);
  const { a, b, largeur, hauteur } = px;
  const nStations = terrain.stations.length;
  for (let y = 0, i = 0; y < hauteur; y++) {
    for (let x = 0; x < largeur; x++, i++) {
      const k = i * 4;
      const st = b[k];
      if (st >= nStations || b[k + 1] === 255) continue;
      const o = orient[a[k]];
      const alt = a[k + 2];
      if (neige) { d32[i] = neige[(st * 256 + alt) * NB_ORIENT + o]; continue; }
      const pente = a[k + 1] >> 1;
      const ip = pente <= PENTE_MIN ? 0 : pente >= PENTE_MIN + NB_PENTES ? NB_PENTES - 1 : pente - PENTE_MIN;
      d32[i] = teintes[danger![(alt * NB_ORIENT + o) * NB_PENTES + ip]];
    }
  }
  return sortie;
}
