/**
 * Garde le site sur l'appareil (public/sw.js) : il s'ouvre vite en mauvais réseau, et sans réseau il montre les dernières
 * données reçues. Pas sur l'ordinateur (localhost) : tout y est déjà, et tout y change.
 */

/** Le nom du fichier de code porte son empreinte : il change à chaque nouvelle version. */
const VERSION = import.meta.url.split('/').pop() ?? '';
const COPIE = `pow-maxing ${VERSION}`;
/** Le temps que la carte finisse de se charger. */
const ATTENTE_MS = 8000;

export function garderCopie(): void {
  if (location.hostname === 'localhost' || !('serviceWorker' in navigator)) return;
  const sw = navigator.serviceWorker;
  addEventListener('load', async () => {
    try {
      await sw.register(`sw.js?v=${VERSION}`);
      if (!sw.controller) await new Promise((fini) => { sw.addEventListener('controllerchange', fini, { once: true }); });
      setTimeout(() => { void completer(); }, ATTENTE_MS);
    } catch {
      // Navigation privée, stockage refusé : le site marche sans copie.
    }
  });
}

/**
 * À la première visite, la page est chargée avant que la copie n'existe : on redemande ce que le navigateur vient de
 * recevoir (il l'a encore, rien ne se retélécharge). Puis les copies des anciennes versions ne servent plus.
 */
async function completer(): Promise<void> {
  const racine = new URL('./', location.href.split('#')[0]).href;
  const recus = performance.getEntriesByType('resource').map((r) => r.name).filter((u) => u.startsWith(racine) && !u.includes('/sw.js'));
  await Promise.allSettled([racine, ...new Set(recus)].map((u) => fetch(u, { cache: 'force-cache' })));
  if (!(await caches.match(racine, { cacheName: COPIE }))) return;
  for (const nom of await caches.keys()) if (nom.startsWith('pow-maxing ') && nom !== COPIE) await caches.delete(nom);
}
