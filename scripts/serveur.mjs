// Sert le site et lance les mises à jour aux heures prévues. Aucune dépendance.
//
//   node scripts/serveur.mjs              http://localhost:8010
//   HOTE=0.0.0.0 node scripts/serveur.mjs  visible aussi depuis le téléphone, sur le même Wi-Fi
//   SANS_MAJ=1 node scripts/serveur.mjs    sert le site sans jamais lancer de mise à jour

import { spawn, spawnSync } from 'node:child_process';
import { createReadStream, existsSync } from 'node:fs';
import { readFile, stat } from 'node:fs/promises';
import { createServer } from 'node:http';
import { networkInterfaces } from 'node:os';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createGzip } from 'node:zlib';

const RACINE = join(dirname(fileURLToPath(import.meta.url)), '..');
const SITE = join(RACINE, 'web', 'dist');
// Les données sont lues dans public/ et non dans dist/ : elles changent sans reconstruire le site.
const DONNEES = join(RACINE, 'web', 'public', 'data');
const PIPELINE = join(RACINE, 'pipeline');
const PORT = Number(process.env.PORT ?? 8010);
const HOTE = process.env.HOTE ?? '127.0.0.1';

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.geojson': 'application/geo+json; charset=utf-8',
  '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff', '.webp': 'image/webp',
};
const COMPRESSIBLES = new Set(['.html', '.js', '.mjs', '.css', '.json', '.geojson', '.svg']);

const heureLocale = () => new Date().toLocaleString('fr-FR', { timeZone: 'Europe/Paris' });
const journal = (m) => console.log(`${heureLocale()}  ${m}`);

// ─────────────────────────────── site ───────────────────────────────

async function servir(req, res) {
  if (req.method !== 'GET' && req.method !== 'HEAD') return void res.writeHead(405).end();
  let chemin;
  try {
    chemin = decodeURIComponent(new URL(req.url, 'http://local').pathname);
  } catch {
    return void res.writeHead(400).end();
  }
  const [base, relatif] = chemin.startsWith('/data/') ? [DONNEES, chemin.slice(6)] : [SITE, chemin === '/' ? 'index.html' : chemin];
  const fichier = normalize(join(base, relatif));
  // Jamais hors du dossier servi, jamais de fichier caché.
  if (!fichier.startsWith(base + sep) || /(^|[/\\])\./.test(relatif)) return void res.writeHead(404).end();
  const infos = await stat(fichier).catch(() => null);
  if (!infos?.isFile()) return void res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' }).end('Introuvable');

  const ext = extname(fichier);
  const etiquette = `W/"${infos.size.toString(36)}-${Math.round(infos.mtimeMs).toString(36)}"`;
  const entetes = {
    'content-type': TYPES[ext] ?? 'application/octet-stream',
    'cache-control': chemin.startsWith('/assets/') ? 'public, max-age=31536000, immutable' : 'no-cache',
    etag: etiquette,
    'x-content-type-options': 'nosniff',
    vary: 'accept-encoding',
  };
  if (req.headers['if-none-match'] === etiquette) return void res.writeHead(304, entetes).end();
  const gzip = COMPRESSIBLES.has(ext) && /\bgzip\b/.test(req.headers['accept-encoding'] ?? '');
  if (gzip) entetes['content-encoding'] = 'gzip';
  else entetes['content-length'] = infos.size;
  res.writeHead(200, entetes);
  if (req.method === 'HEAD') return void res.end();
  const flux = createReadStream(fichier).on('error', () => res.destroy());
  (gzip ? flux.pipe(createGzip()) : flux).pipe(res);
}

// ─────────────────────────── mises à jour ───────────────────────────

/** Les heures vivent dans pipeline/powmax/config.py : on les lit là, on ne les recopie pas. */
function lireHeures() {
  const r = spawnSync('uv', ['run', '-q', 'python', '-c', 'import json;from powmax.config import HEURES_MAJ;print(json.dumps(HEURES_MAJ))'], { cwd: PIPELINE, encoding: 'utf8' });
  if (r.status !== 0) {
    journal(`Mises à jour désactivées : ${r.error?.code === 'ENOENT' ? 'uv est introuvable (https://docs.astral.sh/uv/)' : r.stderr?.trim().split('\n').pop()}`);
    return null;
  }
  return JSON.parse(r.stdout);
}

/** Date et heure à Paris, quel que soit le fuseau de l'ordinateur. */
function aParis(date) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).formatToParts(date).map((x) => [x.type, x.value]));
  return { jour: `${p.year}-${p.month}-${p.day}`, heure: `${p.hour}:${p.minute}`, mois: Number(p.month), quantieme: Number(p.day) };
}

/** Hors saison (16 mai – 31 octobre), une seule mise à jour par jour suffit. */
function heuresDuJour(heures, { mois, quantieme }) {
  const ete = (mois > 5 && mois < 11) || (mois === 5 && quantieme > 15);
  return ete ? heures.slice(0, 1) : heures;
}

/** Dernier rendez-vous passé, sous forme comparable ("2026-12-10 12:30"). */
function dernierRendezVous(heures, maintenant) {
  const ici = aParis(maintenant);
  const passees = heuresDuJour(heures, ici).filter((h) => h <= ici.heure);
  if (passees.length) return `${ici.jour} ${passees.at(-1)}`;
  const hier = aParis(new Date(maintenant.getTime() - 24 * 3600_000));
  return `${hier.jour} ${heuresDuJour(heures, hier).at(-1)}`;
}

async function datePublication() {
  try {
    const c = JSON.parse(await readFile(join(DONNEES, 'direct', 'conditions.json'), 'utf8'));
    if (c.maquette) return '';
    const p = aParis(new Date(c.genere_le));
    return `${p.jour} ${p.heure}`;
  } catch {
    return '';
  }
}

// Une mise à jour ratée (Wi-Fi pas encore revenu, source muette) se retente dix minutes plus tard, trois fois au plus.
const ESSAIS_MAX = 3;
const PAUSE_MS = 10 * 60_000;
let enCours = false;
let vise = '';
let essais = 0;
let pasAvant = 0;
function lancerMaj(rendezVous) {
  enCours = true;
  essais += 1;
  pasAvant = Date.now() + PAUSE_MS;
  journal(`Mise à jour (${rendezVous}${essais > 1 ? `, essai ${essais}` : ''})…`);
  const p = spawn('uv', ['run', '-q', 'python', '-m', 'powmax.maj'], { cwd: PIPELINE, stdio: 'inherit' });
  const delai = setTimeout(() => p.kill(), 10 * 60_000);
  const fin = (message) => {
    clearTimeout(delai);
    enCours = false;
    if (message) journal(message);
  };
  p.on('error', (e) => fin(`Mise à jour impossible : ${e.message}`));
  p.on('exit', (code) => fin(code === 0 ? null : `La mise à jour a échoué, le site garde les données précédentes. ${essais < ESSAIS_MAX ? 'Nouvel essai dans dix minutes.' : 'Prochain essai au rendez-vous suivant.'}`));
}

async function surveiller(heures) {
  // On compare à l'heure réelle au lieu de programmer un délai : après une mise en veille
  // de l'ordinateur, le rendez-vous manqué est rattrapé au réveil.
  if (enCours) return;
  const prevu = dernierRendezVous(heures, new Date());
  if (prevu !== vise) {
    vise = prevu;
    essais = 0;
    pasAvant = 0;
  }
  if (essais < ESSAIS_MAX && Date.now() >= pasAvant && (await datePublication()) < prevu) lancerMaj(prevu);
}

// ─────────────────────────────── départ ───────────────────────────────

if (!existsSync(join(SITE, 'index.html'))) {
  console.error('Le site n\'est pas construit. Lancez : npm start');
  process.exit(1);
}

const serveur = createServer((req, res) => {
  servir(req, res).catch(() => {
    if (!res.headersSent) res.writeHead(500);
    res.end();
  });
});
serveur.on('error', (e) => {
  console.error(e.code === 'EADDRINUSE' ? `Le port ${PORT} est déjà pris. Pow Maxing tourne peut-être déjà : http://localhost:${PORT}\nSinon : PORT=8011 npm start` : e.message);
  process.exit(1);
});
serveur.listen(PORT, HOTE, () => {
  journal(`Pow Maxing : http://localhost:${PORT}`);
  if (HOTE === '0.0.0.0') {
    for (const i of Object.values(networkInterfaces()).flat()) if (i.family === 'IPv4' && !i.internal) journal(`Depuis le téléphone (même Wi-Fi) : http://${i.address}:${PORT}`);
  }
  if (process.env.SANS_MAJ) return;
  const heures = lireHeures();
  if (!heures) return;
  journal(`Mises à jour à ${heures.join(', ')} (heure de Paris), tant que cette fenêtre reste ouverte.`);
  surveiller(heures);
  setInterval(() => surveiller(heures), 30_000);
});
