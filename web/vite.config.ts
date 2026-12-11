import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

/** Empreinte du terrain : tant qu'elle ne change pas, les navigateurs gardent leur copie (voir chargement.ts). */
function empreinteTerrain(): string {
  const dossier = new URL('./public/data/statique/', import.meta.url);
  const h = createHash('sha256');
  for (const nom of readdirSync(dossier).sort()) h.update(nom).update(readFileSync(new URL(nom, dossier)));
  return h.digest('hex').slice(0, 10);
}

export default defineConfig({
  plugins: [react()],
  base: './',
  define: { __TERRAIN__: JSON.stringify(empreinteTerrain()) },
  build: { target: 'es2022', chunkSizeWarningLimit: 1800 },
});
