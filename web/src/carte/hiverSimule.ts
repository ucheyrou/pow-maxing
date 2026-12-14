import { addProtocol } from 'maplibre-gl';
import { adresseStatique } from '../donnees/chargement';
import type { Demande, Reponse } from './hiverCalcul';
import { DEM_TUILES, HIVER_SIMULE, ORTHO_TUILES } from './styleCarte';

/**
 * Fond « Hiver simulé » : la photo aérienne de l'IGN (prise l'été) repeinte en plein hiver, dalle par dalle, dans le
 * navigateur. Le calcul (hiverModele.ts, réglages dans `MODELE`) tourne dans des travailleurs (hiverCalcul.ts) : la
 * carte reste fluide. Une dalle va toujours au même travailleur que ses voisines (blocs de 4 × 4), qui partagent photos et relief.
 */
/** Deux à quatre travailleurs, selon le processeur : un écran fin demande quatre fois plus de dalles. */
const NB = Math.min(4, Math.max(2, (navigator.hardwareConcurrency ?? 4) - 2));
let travailleurs: Worker[] | null = null;
const attentes = new Map<number, { ok: (b: ImageBitmap) => void; ko: (e: Error) => void }>();
let suivant = 0;

function travailleur(x: number, y: number): Worker {
  if (!travailleurs) {
    travailleurs = Array.from({ length: NB }, () => {
      const w = new Worker(new URL('./hiverCalcul.ts', import.meta.url), { type: 'module' });
      w.onmessage = (e: MessageEvent<Reponse>) => {
        const r = e.data, a = attentes.get(r.id);
        if (!a) { if ('image' in r) r.image.close(); return; }
        attentes.delete(r.id);
        if ('image' in r) a.ok(r.image); else a.ko(new Error(r.erreur));
      };
      return w;
    });
  }
  return travailleurs[((x >> 2) + (y >> 2)) % NB];
}

/** Une dalle repeinte. Abandonnée par la carte : le travailleur ne la calcule pas. */
export function dalle(z: number, x: number, y: number, signal?: AbortSignal): Promise<ImageBitmap> {
  const id = ++suivant, w = travailleur(x, y);
  return new Promise((ok, ko) => {
    attentes.set(id, { ok, ko });
    signal?.addEventListener('abort', () => {
      if (!attentes.delete(id)) return;
      w.postMessage({ annuler: id } satisfies Demande);
      ko(new DOMException('abandonnée', 'AbortError'));
    }, { once: true });
    const adresses = { photo: ORTHO_TUILES, relief: DEM_TUILES, forets: adresseStatique('forets.json'), pistes: adresseStatique('pistes.geojson'), routes: adresseStatique('routes.json'),
      chemins: adresseStatique('chemins.json'), remontees: adresseStatique('remontees.geojson'), batiments: adresseStatique('batiments.json') };
    w.postMessage({ id, z, x, y, adresses } satisfies Demande);
  });
}

let installe = false;
/** À appeler une fois, avant d'ajouter la source : `hiver-simule://{z}/{x}/{y}`. */
export function installerHiverSimule(): void {
  if (installe) return;
  installe = true;
  addProtocol(HIVER_SIMULE, async (params, abandon) => {
    const [z, x, y] = params.url.slice(HIVER_SIMULE.length + 3).split('/').map(Number);
    return { data: await dalle(z, x, y, abandon.signal) };
  });
  // En développement : pour comparer deux dalles voisines (aucune couture ne doit se voir).
  if (import.meta.env.DEV) (globalThis as unknown as { __hiverDalle: typeof dalle }).__hiverDalle = dalle;
}
