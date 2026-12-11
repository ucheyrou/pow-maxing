// La copie du site sur l'appareil. GitHub fait tout retélécharger à chaque mise en ligne, six fois par jour, et le réseau
// est souvent mauvais en montagne.
//   - Ce qui porte une empreinte dans son adresse (code, polices, terrain) ne change jamais : la copie d'abord.
//   - La page et les données du jour : le réseau d'abord, la copie s'il ne répond pas. Le site dit alors qu'il n'y a pas
//     de réseau, et ne montre plus rien au-delà de 24 heures (src/donnees/chargement.ts).
// Une copie par version du code (`v`, le nom de son fichier principal) : src/copieLocale.ts efface les anciennes une fois
// la nouvelle complète.
const VERSION = new URL(location.href).searchParams.get('v');
const COPIE = `pow-maxing ${VERSION}`;
const FIXE = /^assets\/|^data\/statique\/.+\?v=/;
const DONNEES = /^data\/direct\//;
const PAGE = /^$|^index\.html/;
const PATIENCE_MS = 4000;            // pour la page, qui ne change presque jamais ; les données, elles, valent l'attente

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  const { request } = e;
  if (request.method !== 'GET' || !request.url.startsWith(self.registration.scope)) return;
  const chemin = request.url.slice(self.registration.scope.length).split('#')[0];
  if (FIXE.test(chemin)) e.respondWith(copieDAbord(e));
  else if (DONNEES.test(chemin)) e.respondWith(reseauDAbord(e, Infinity));
  else if (PAGE.test(chemin)) e.respondWith(reseauDAbord(e, PATIENCE_MS));
});

/** La copie de cette version, à défaut d'une autre : juste après un changement du code, la nouvelle n'est pas pleine. */
const enCopie = async (e) => (await caches.match(e.request, { cacheName: COPIE })) ?? caches.match(e.request);

async function garder(requete, reponse) {
  // Une page qui appelle un autre code que celui de cette copie s'ouvrirait vide, sans réseau.
  if ((reponse.headers.get('content-type') ?? '').includes('html') && !(await reponse.clone().text()).includes(VERSION)) return;
  await (await caches.open(COPIE)).put(requete, reponse);
}

async function duReseau(e) {
  const reponse = await fetch(e.request);
  if (reponse.ok) e.waitUntil(garder(e.request, reponse.clone()).catch(() => {}));   // appareil plein : tant pis
  return reponse;
}

async function copieDAbord(e) {
  // « reload » : la page a trouvé sa copie mauvaise, elle en veut une neuve.
  const copie = e.request.cache === 'reload' ? null : await enCopie(e);
  return copie ?? duReseau(e);
}

async function reseauDAbord(e, patience) {
  const reponse = duReseau(e);
  e.waitUntil(reponse.catch(() => {}));   // arrivée après la copie, elle servira la prochaine fois
  try {
    return await (patience === Infinity ? reponse : Promise.race([reponse, new Promise((_, trop) => { setTimeout(trop, patience); })]));
  } catch {
    const copie = await enCopie(e);
    if (!copie) return reponse;
    const entetes = new Headers(copie.headers);
    entetes.set('x-sans-reseau', 'oui');  // lu par src/donnees/chargement.ts
    return new Response(copie.body, { status: copie.status, statusText: copie.statusText, headers: entetes });
  }
}
