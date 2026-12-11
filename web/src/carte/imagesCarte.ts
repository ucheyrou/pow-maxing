import { categorieDanger, couleurQualite, encreQualite } from '../donnees/format';

/** Images dessinées à la volée pour la carte. */
export const RATIO = 2;
const ENCRE = '#10263b';
const POLICE = '"Barlow Condensed", "Barlow", sans-serif';

function toile(l: number, h: number): CanvasRenderingContext2D {
  const c = document.createElement('canvas');
  c.width = l * RATIO;
  c.height = h * RATIO;
  const ctx = c.getContext('2d', { willReadFrequently: true })!;
  ctx.scale(RATIO, RATIO);
  return ctx;
}
const image = (ctx: CanvasRenderingContext2D) => ctx.getImageData(0, 0, ctx.canvas.width, ctx.canvas.height);

function texte(ctx: CanvasRenderingContext2D, t: string, x: number, y: number, px: number, couleur: string) {
  ctx.font = `700 ${px}px ${POLICE}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = couleur;
  ctx.fillText(t, x, y + px * 0.35);
}

/** Identifiants : `face|72|34` (note de neige 72, indice de danger 34, côte à côte), `interdit`, `vide` (pas de données). */
export function dessinerPastille(id: string): ImageData | null {
  const [genre, a, b] = id.split('|');
  if (genre === 'face') {
    const q = Number(a);
    const c = categorieDanger(Number(b));
    const [l, h] = [56, 30];
    const ctx = toile(l, h);
    ctx.shadowColor = 'rgb(16 38 59 / 45%)';
    ctx.shadowBlur = 3 * RATIO;
    ctx.shadowOffsetY = 1 * RATIO;
    ctx.fillStyle = '#fff';
    ctx.beginPath();
    ctx.roundRect(3, 3, l - 6, h - 6, 12);
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.fillStyle = couleurQualite(q);
    ctx.beginPath();
    ctx.roundRect(4.5, 4.5, 26, h - 9, [10.5, 3, 3, 10.5]);
    ctx.fill();
    texte(ctx, String(Math.round(q)), 18.5, h / 2, 17, encreQualite(q));
    ctx.beginPath();
    ctx.arc(l - 14.5, h / 2, 9, 0, 7);
    ctx.fillStyle = c.couleur;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = ENCRE;
    ctx.stroke();
    texte(ctx, String(c.rang), l - 14.5, h / 2, 14, c.encre);
    return image(ctx);
  }
  if (genre === 'interdit') {
    const ctx = toile(26, 26);
    ctx.beginPath();
    ctx.arc(13, 13, 10, 0, 7);
    ctx.fillStyle = '#fff';
    ctx.fill();
    ctx.lineWidth = 2.4;
    ctx.strokeStyle = '#46607a';
    ctx.moveTo(13 - 7, 13 + 7);
    ctx.lineTo(13 + 7, 13 - 7);
    ctx.stroke();
    return image(ctx);
  }
  if (genre === 'vide') {
    const ctx = toile(26, 26);
    ctx.beginPath();
    ctx.arc(13, 13, 10, 0, 7);
    ctx.fillStyle = '#fff';
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = '#6f8499';
    ctx.stroke();
    texte(ctx, '?', 13, 13, 14, '#46607a');
    return image(ctx);
  }
  if (genre === 'depart' || genre === 'arrivee') {
    const ctx = toile(22, 22);
    ctx.beginPath();
    ctx.arc(11, 11, 8, 0, 7);
    ctx.fillStyle = genre === 'depart' ? ENCRE : '#e0005c';
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = '#fff';
    ctx.stroke();
    return image(ctx);
  }
  if (genre === 'sommet') {
    const ctx = toile(12, 11);
    ctx.beginPath();
    ctx.moveTo(6, 1.5);
    ctx.lineTo(11, 9.5);
    ctx.lineTo(1, 9.5);
    ctx.closePath();
    ctx.fillStyle = ENCRE;
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = '#fff';
    ctx.stroke();
    return image(ctx);
  }
  return null;
}
