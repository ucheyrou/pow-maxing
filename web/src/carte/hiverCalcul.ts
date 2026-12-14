/**
 * Travailleur du fond « Hiver simulé » : télécharge la photo, le relief et les forêts autour d'une dalle, la repeint,
 * et renvoie l'image. Tout se passe hors du fil principal : la carte reste fluide pendant le calcul.
 */
import { flou, MARGE, MODELE, ombresPortees, peindre, S, T } from './hiverModele';

interface Adresses { photo: string; relief: string; forets: string; pistes: string; routes: string; chemins: string; remontees: string; batiments: string }
export type Demande = { id: number; z: number; x: number; y: number; adresses: Adresses } | { annuler: number };
export type Reponse = { id: number; image: ImageBitmap } | { id: number; erreur: string };

/** Le fil du travailleur (types DOM seulement dans ce projet). */
const portee = self as unknown as { onmessage: ((e: MessageEvent<Demande>) => void) | null; postMessage(m: Reponse, t?: Transferable[]): void };
const R = 512;                 // côté d'une dalle de relief
const GROSSIER_MAX = 11;       // niveau du relief qui voit loin pour les ombres portées (≈ 27 m par pixel)
const DEG = 180 / Math.PI;
const borne = (v: number, a: number, b: number) => (v < a ? a : v > b ? b : v);

const metresParPixel = (z: number, y: number) =>
  (40075016.7 * Math.cos(Math.atan(Math.sinh(Math.PI * (1 - (2 * (y + 0.5)) / 2 ** z))))) / (T * 2 ** z);
const tuile = (modele: string, z: number, x: number, y: number) =>
  modele.replace('{z}', String(z)).replace('{x}', String(x)).replace('{y}', String(y));

// ───────── téléchargements, gardés en mémoire : une dalle sert à ses voisines ─────────

function memoire<V>(taille: number) {
  const m = new Map<string, Promise<V>>();
  return (cle: string, faire: () => Promise<V>): Promise<V> => {
    let p = m.get(cle);
    if (p) { m.delete(cle); m.set(cle, p); return p; }          // la plus récente passe en dernier
    p = faire();
    p.catch(() => m.delete(cle));                               // une panne passagère n'est pas gardée
    m.set(cle, p);
    if (m.size > taille) m.delete(m.keys().next().value!);
    return p;
  };
}

/** Le serveur de l'IGN renvoie parfois un 404 passager sur une dalle qui existe : un second essai, pas plus. */
async function telecharger(adresse: string): Promise<Response> {
  const r = await fetch(adresse).catch(() => null);
  if (r?.ok) return r;
  await new Promise((f) => setTimeout(f, 600));
  const r2 = await fetch(adresse);
  if (!r2.ok) throw new Error(`${r2.status} ${adresse}`);
  return r2;
}

async function pixels(adresse: string, taille: number): Promise<Uint8ClampedArray> {
  const r = await telecharger(adresse);
  // Altitudes codées dans les couleurs : aucune correction de couleur ni de transparence ne doit les toucher.
  const image = await createImageBitmap(await r.blob(), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
  const toile = new OffscreenCanvas(taille, taille);
  const ctx = toile.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(image, 0, 0, taille, taille);
  image.close();
  return ctx.getImageData(0, 0, taille, taille).data;
}

const photos = memoire<Uint8ClampedArray>(80);
const photo = (a: Adresses, z: number, x: number, y: number) => photos(`${z}/${x}/${y}`, () => pixels(tuile(a.photo, z, x, y), T));

const reliefs = memoire<Float32Array>(24);
const relief = (a: Adresses, z: number, x: number, y: number) => reliefs(`${z}/${x}/${y}`, async () => {
  const px = await pixels(tuile(a.relief, z, x, y), R);
  const alt = new Float32Array(R * R);
  for (let i = 0; i < R * R; i++) alt[i] = px[4 * i] * 256 + px[4 * i + 1] + px[4 * i + 2] / 256 - 32768;   // terrarium
  return alt;
});
const sansPanne = <V>(p: Promise<V>) => p.catch(() => null);

// ───────── zones calculées : la dalle et sa marge ─────────

/** Photo de la dalle et de sa marge, prise sur les 8 voisines. Une voisine absente : le bord de la dalle est prolongé. */
async function zonePhoto(a: Adresses, z: number, x: number, y: number): Promise<Uint8ClampedArray> {
  const n = 2 ** z;
  const tuiles = await Promise.all([-1, 0, 1].flatMap((dy) => [-1, 0, 1].map((dx) =>
    dx === 0 && dy === 0 ? photo(a, z, x, y) : y + dy < 0 || y + dy >= n ? null : sansPanne(photo(a, z, (x + dx + n) % n, y + dy)))));
  const centre = tuiles[4]!;
  const out = new Uint8ClampedArray(S * S * 4);
  for (let ry = 0; ry < S; ry++) {
    const gy = ry - MARGE, ty = gy < 0 ? -1 : gy >= T ? 1 : 0;
    for (let rx = 0; rx < S; rx++) {
      const gx = rx - MARGE, tx = gx < 0 ? -1 : gx >= T ? 1 : 0;
      let t = tuiles[(ty + 1) * 3 + tx + 1], px = gx - tx * T, py = gy - ty * T;
      if (!t) { t = centre; px = borne(gx, 0, T - 1); py = borne(gy, 0, T - 1); }
      const s = 4 * (py * T + px), d = 4 * (ry * S + rx);
      out[d] = t[s]; out[d + 1] = t[s + 1]; out[d + 2] = t[s + 2]; out[d + 3] = 255;
    }
  }
  return out;
}

/** Altitudes sur la même grille que la photo : le relief du niveau z − 1 (512 px) a le pas de la photo du niveau z. */
async function zoneRelief(a: Adresses, z: number, x: number, y: number): Promise<Float32Array> {
  const zr = z - 1, X0 = x * T - MARGE, Y0 = y * T - MARGE;
  const cx = Math.floor((x * T + T / 2) / R), cy = Math.floor((y * T + T / 2) / R);
  const tx0 = Math.floor(X0 / R), ty0 = Math.floor(Y0 / R), tx1 = Math.floor((X0 + S - 1) / R), ty1 = Math.floor((Y0 + S - 1) / R);
  const cles: [number, number][] = [];
  for (let ty = ty0; ty <= ty1; ty++) for (let tx = tx0; tx <= tx1; tx++) cles.push([tx, ty]);
  const tuiles = await Promise.all(cles.map(([tx, ty]) => (tx === cx && ty === cy ? relief(a, zr, tx, ty) : sansPanne(relief(a, zr, tx, ty)))));
  const de = (tx: number, ty: number) => tuiles[(ty - ty0) * (tx1 - tx0 + 1) + tx - tx0];
  const out = new Float32Array(S * S);
  for (let ry = 0; ry < S; ry++) {
    const gy = Y0 + ry, ty = Math.floor(gy / R);
    for (let rx = 0; rx < S; rx++) {
      const gx = X0 + rx, tx = Math.floor(gx / R);
      const t = de(tx, ty);
      out[ry * S + rx] = t
        ? t[(gy - ty * R) * R + gx - tx * R]
        : de(cx, cy)![borne(gy - cy * R, 0, R - 1) * R + borne(gx - cx * R, 0, R - 1)];
    }
  }
  return out;
}

/** Relief grossier sur 3 × 3 dalles (environ 40 km de côté), assez pour voir jusqu'où portent les ombres. */
interface Grossier { alt: Float32Array; tx: number; ty: number; m: number }
const grossiers = memoire<Grossier>(3);
function zoneGrossiere(a: Adresses, zc: number, tx: number, ty: number): Promise<Grossier> {
  return grossiers(`${zc}/${tx}/${ty}`, async () => {
    const L = 3 * R;
    const tuiles = await Promise.all([-1, 0, 1].flatMap((dy) => [-1, 0, 1].map((dx) =>
      dx === 0 && dy === 0 ? relief(a, zc, tx, ty) : sansPanne(relief(a, zc, tx + dx, ty + dy)))));
    const alt = new Float32Array(L * L);   // une voisine absente reste à 0 m : elle ne porte aucune ombre
    tuiles.forEach((t, k) => {
      if (!t) return;
      const ox = (k % 3) * R, oy = Math.floor(k / 3) * R;
      for (let j = 0; j < R; j++) alt.set(t.subarray(j * R, (j + 1) * R), (oy + j) * L + ox);
    });
    return { alt, tx, ty, m: metresParPixel(zc, ty) * (T / R) };
  });
}

async function ombre(a: Adresses, z: number, x: number, y: number): Promise<Float32Array> {
  const zc = Math.min(z - 1, GROSSIER_MAX), f = 2 ** (z - 1 - zc);   // pixels de photo par pixel grossier
  const tx = Math.floor((x * T + T / 2) / f / R), ty = Math.floor((y * T + T / 2) / f / R);
  const g = await zoneGrossiere(a, zc, tx, ty);
  return ombresPortees(g.alt, 3 * R, 3 * R, (x * T) / f - (tx - 1) * R, (y * T) / f - (ty - 1) * R, f, g.m);
}

// ───────── forêts ─────────

interface Foret { anneaux: Float64Array[]; x0: number; y0: number; x1: number; y1: number }
interface Forets { fermees: Foret[]; ouvertes: Foret[] }
interface Brut { origine: [number, number]; pas: number; fermees: number[][][]; ouvertes: number[][][] }
let forets: Promise<Forets> | null = null;

const mx = (lon: number) => (lon + 180) / 360;
const my = (lat: number) => (1 - Math.asinh(Math.tan(lat / DEG)) / Math.PI) / 2;

/** Forêts en Web Mercator normalisé (0 à 1), avec leur emprise : prêtes à dessiner à tout zoom. */
function decoder(f: Brut, liste: number[][][]): Foret[] {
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

function chargerForets(adresse: string): Promise<Forets> {
  if (!forets) {
    forets = fetch(adresse).then(async (r) => {
      const f = (r.ok ? await r.json() : null) as Brut | null;
      if (!Array.isArray(f?.fermees) || !Array.isArray(f?.ouvertes) || !Array.isArray(f?.origine)) throw new Error('forêts indisponibles');
      return { fermees: decoder(f, f.fermees), ouvertes: decoder(f, f.ouvertes) };
    });
    forets.catch(() => { forets = null; });
  }
  return forets;
}

/** Part de forêt par pixel de la zone : 1 en forêt fermée, `MODELE.ouverte` en forêt ouverte. */
async function zoneForet(a: Adresses, z: number, x: number, y: number): Promise<Float32Array> {
  const { fermees, ouvertes } = await chargerForets(a.forets);
  const n = 2 ** z, w = T * n, ox = x * T - MARGE, oy = y * T - MARGE;
  const ax = ox / w, ay = oy / w, bx = (ox + S) / w, by = (oy + S) / w;
  const toile = new OffscreenCanvas(S, S);
  const ctx = toile.getContext('2d', { willReadFrequently: true })!;
  ctx.globalCompositeOperation = 'lighter';
  const dessiner = (liste: Foret[], couleur: string) => {
    ctx.fillStyle = couleur;
    for (const f of liste) {
      if (f.x1 < ax || f.x0 > bx || f.y1 < ay || f.y0 > by) continue;
      ctx.beginPath();
      for (const p of f.anneaux) {
        ctx.moveTo(p[0] * w - ox, p[1] * w - oy);
        for (let k = 2; k < p.length; k += 2) ctx.lineTo(p[k] * w - ox, p[k + 1] * w - oy);
        ctx.closePath();
      }
      ctx.fill('evenodd');
    }
  };
  dessiner(fermees, '#ff0000');
  dessiner(ouvertes, '#00ff00');
  const px = ctx.getImageData(0, 0, S, S).data;
  const part = new Float32Array(S * S);
  for (let i = 0; i < S * S; i++) part[i] = Math.max(px[4 * i], MODELE.ouverte * px[4 * i + 1]) / 255;
  return flou(part, S, S, 0.8);
}

// ───────── pistes damées et routes déneigées ─────────

/** Une ligne en Web Mercator normalisé, sa largeur (m) et son emprise. */
interface Ligne { p: Float64Array; largeur: number; x0: number; y0: number; x1: number; y1: number }
const LARGEUR_PISTE: Record<string, number> = { verte: 30, bleue: 30, rouge: 26, noire: 24 };   // les itinéraires ne sont pas damés

function ligne(coords: [number, number][], largeur: number): Ligne {
  const p = new Float64Array(coords.length * 2);
  let x0 = 1, y0 = 1, x1 = 0, y1 = 0;
  coords.forEach(([lon, lat], k) => {
    const X = mx(lon), Y = my(lat);
    p[2 * k] = X; p[2 * k + 1] = Y;
    x0 = Math.min(x0, X); x1 = Math.max(x1, X); y0 = Math.min(y0, Y); y1 = Math.max(y1, Y);
  });
  return { p, largeur, x0, y0, x1, y1 };
}

/** Le décor n'est pas indispensable : sans ces lignes, la neige les recouvre, la carte ne tombe pas en panne. */
type Brutes = { features?: { geometry?: { type: string; coordinates: [number, number][] }; properties?: Record<string, unknown> }[] };
const lignesGeojson = (adresse: string, largeur: (p: Record<string, unknown>) => number | undefined): Promise<Ligne[]> =>
  fetch(adresse).then((r) => (r.ok ? r.json() : null)).then((f: Brutes | null) => (f?.features ?? []).flatMap((x) => {
    const l = largeur(x.properties ?? {});
    return l && x.geometry?.type === 'LineString' && x.geometry.coordinates.length > 1 ? [ligne(x.geometry.coordinates, l)] : [];
  })).catch(() => []);
const lignesCodees = (adresse: string): Promise<Ligne[]> =>
  fetch(adresse).then((r) => (r.ok ? r.json() : null)).then((f: { origine: [number, number]; pas: number; largeurs: number[]; traces: number[][] } | null) => {
    if (!f || !Array.isArray(f.traces) || !Array.isArray(f.largeurs)) return [];
    return f.traces.map((v, k) => {
      const c: [number, number][] = [];
      let u = 0, w = 0;
      for (let j = 0; j < v.length; j += 2) { u += v[j]; w += v[j + 1]; c.push([f.origine[0] + u * f.pas, f.origine[1] + w * f.pas]); }
      return ligne(c, f.largeurs[k]);
    });
  }).catch(() => []);
/** Couloir déboisé sous une remontée (m) ; un téléphérique passe haut, au-dessus des arbres. */
const COULOIR_REMONTEE: Record<string, number> = { telesiege: 20, telecabine: 18, teleski: 10, funiculaire: 8, tapis: 6, autre: 8 };
const charges = new Map<string, Promise<Ligne[]>>();
const lignes = (cle: string, faire: () => Promise<Ligne[]>) => { let p = charges.get(cle); if (!p) { p = faire(); charges.set(cle, p); } return p; };
const chargerPistes = (a: string) => lignes('pistes', () => lignesGeojson(a, (p) => LARGEUR_PISTE[String(p.difficulte)]));
const chargerRemontees = (a: string) => lignes('remontees', () => lignesGeojson(a, (p) => COULOIR_REMONTEE[String(p.type)]));
const chargerRoutes = (a: string) => lignes('routes', () => lignesCodees(a));
const chargerChemins = (a: string) => lignes('chemins', () => lignesCodees(a));
/** Bâtiments : sur la photo d'été, leur toit et leur ombre passeraient pour des arbres. On les dégage, abords compris. */
const chargerBatiments = (a: string) => lignes('batiments', () =>
  fetch(a).then((r) => (r.ok ? r.json() : null)).then((f: { origine: [number, number]; pas: number; contours: number[][][] } | null) => {
    if (!f || !Array.isArray(f.contours)) return [];
    return f.contours.map((anneaux) => {
      const v = anneaux[0], c: [number, number][] = [];
      let u = 0, w = 0;
      for (let j = 0; j < v.length; j += 2) { u += v[j]; w += v[j + 1]; c.push([f.origine[0] + u * f.pas, f.origine[1] + w * f.pas]); }
      c.push(c[0]);
      return ligne(c, 12);   // le contour, tracé large : couvre le bâtiment et son ombre portée
    });
  }).catch(() => []));

/** Part de chaque pixel de la zone couverte par les lignes, bords adoucis sur `doux` mètres. */
function zoneLignes(lignes: Ligne[], z: number, x: number, y: number, m: number, doux: number): Float32Array {
  const n = 2 ** z, w = T * n, ox = x * T - MARGE, oy = y * T - MARGE;
  const marge = 60 / (m * w);   // une ligne large déborde de son emprise
  const ax = ox / w - marge, ay = oy / w - marge, bx = (ox + S) / w + marge, by = (oy + S) / w + marge;
  const part = new Float32Array(S * S);
  const utiles = lignes.filter((l) => !(l.x1 < ax || l.x0 > bx || l.y1 < ay || l.y0 > by));
  if (!utiles.length) return part;
  const toile = new OffscreenCanvas(S, S);
  const ctx = toile.getContext('2d', { willReadFrequently: true })!;
  ctx.strokeStyle = '#ff0000'; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  for (const l of utiles) {
    ctx.lineWidth = Math.max(1, l.largeur / m);
    ctx.beginPath();
    ctx.moveTo(l.p[0] * w - ox, l.p[1] * w - oy);
    for (let k = 2; k < l.p.length; k += 2) ctx.lineTo(l.p[k] * w - ox, l.p[k + 1] * w - oy);
    ctx.stroke();
  }
  const px = ctx.getImageData(0, 0, S, S).data;
  for (let i = 0; i < S * S; i++) part[i] = px[4 * i] / 255;
  return flou(part, S, S, borne(doux / m, 0.6, 8));
}

// ───────── messages ─────────

const annulees = new Set<number>();

portee.onmessage = async (e: MessageEvent<Demande>) => {
  const d = e.data;
  if ('annuler' in d) { annulees.add(d.annuler); return; }
  const { id, z, x, y, adresses } = d;
  try {
    const [photo, alt, foret, ombrePortee, lPistes, lRoutes, lChemins, lRemontees, lBatiments] = await Promise.all([
      zonePhoto(adresses, z, x, y), zoneRelief(adresses, z, x, y), zoneForet(adresses, z, x, y), ombre(adresses, z, x, y),
      chargerPistes(adresses.pistes), chargerRoutes(adresses.routes), chargerChemins(adresses.chemins), chargerRemontees(adresses.remontees), chargerBatiments(adresses.batiments),
    ]);
    if (annulees.delete(id)) return;   // la carte n'en veut plus : inutile de calculer
    const m = metresParPixel(z, y);
    const piste = zoneLignes(lPistes, z, x, y, m, 4), route = zoneLignes(lRoutes, z, x, y, m, 1.2);
    const chemin = zoneLignes(lChemins, z, x, y, m, 1.5), remontee = zoneLignes(lRemontees, z, x, y, m, 3), bati = zoneLignes(lBatiments, z, x, y, m, 2);
    const couloir = new Float32Array(piste.length);
    for (let i = 0; i < piste.length; i++) {
      piste[i] *= 0.9;
      couloir[i] = Math.max(piste[i], route[i], chemin[i], remontee[i], bati[i]);
    }
    const out = peindre({ photo, alt, foret, piste, route, couloir, ombre: ombrePortee, m });
    const image = await createImageBitmap(new ImageData(out as Uint8ClampedArray<ArrayBuffer>, T, T));
    portee.postMessage({ id, image } satisfies Reponse, [image]);
  } catch (err) {
    annulees.delete(id);
    portee.postMessage({ id, erreur: String(err instanceof Error ? err.message : err) } satisfies Reponse);
  }
};
