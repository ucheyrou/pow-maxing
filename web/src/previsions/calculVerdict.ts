import type { IdStation } from '../types/contrats';
import { STATIONS, aStation, nomStation } from '../donnees/format';
import type { MeilleurJour, Modele } from './calculs';
import { cap, liste, meilleurJour, nomJour, jourComplet, parisParties } from './calculs';

export interface NoteVerdict { ton: 'info' | 'alerte'; texte: string }
export interface Verdict {
  titre: string;
  detail: string;
  notes: NoteVerdict[];
  meilleur: MeilleurJour | null;
  /** jour d'où part la comparaison, et jour comparé */
  ref: number;
}

/** Neige attendue la nuit qui précède le jour i (de 18 h la veille à 8 h), niveau haut, si l'horaire la couvre. */
function neigeNuit(m: Modele, station: IdStation, i: number): number | null {
  const h = m.meteoStation(station)?.horaire;
  if (!h?.temps?.length || !h.neige_cm?.haut || i < 1) return null;
  const veille = m.jours[i - 1];
  const jour = m.jours[i];
  let somme = 0, n = 0;
  h.temps.forEach((t, k) => {
    const p = parisParties(t);
    if ((p.date === veille && p.heure >= 18) || (p.date === jour && p.heure < 8)) {
      const v = h.neige_cm.haut[k];
      if (typeof v === 'number') { somme += v; n++; }
    }
  });
  return n >= 8 ? somme : null;
}

function raisonsDuJour(m: Modele, s: IdStation, i: number): string[] {
  const mj = m.meteoJour(s, i);
  const jf = m.bilan(s, i).faces[0]?.jf;
  const r: string[] = [];
  const neigeFraiche = Math.max(jf?.fraiche_24h_cm ?? 0, mj?.neige_cm?.haut?.med ?? 0);
  if (neigeFraiche >= 5) r.push(`${Math.round(neigeFraiche)} cm de neige fraîche`);
  const tmax = mj?.t_max?.haut ?? jf?.t_max;
  if (typeof tmax === 'number' && tmax <= -6) r.push('froid');
  const vent = mj?.vent_kmh ?? jf?.vent_kmh;
  if (typeof vent === 'number') {
    if (vent <= 20) r.push('peu de vent');
    else if (vent >= 45) r.push('vent soutenu');
  }
  const n = m.niveau(i);
  if (n && !n.suppose && n.niveau <= 2) r.push(`danger limité, niveau ${n.niveau}`);
  return r.slice(0, 3);
}

function raisonsDeLEcart(m: Modele, station: IdStation, next: number, ref: number, mieux: boolean): string[] {
  const a = m.meteoJour(station, next);
  const b = m.meteoJour(station, ref);
  const r: string[] = [];
  const nuit = neigeNuit(m, station, next);
  const cmNext = a?.neige_cm?.haut?.med ?? 0;
  const cmRef = b?.neige_cm?.haut?.med ?? 0;
  if (mieux) {
    if (nuit !== null && nuit >= 3) r.push(`${Math.round(nuit)} cm attendus cette nuit`);
    else if (cmNext - cmRef >= 4) r.push(`${Math.round(cmNext)} cm de neige attendus en altitude`);
  } else if (cmRef - cmNext >= 4) {
    r.push(`moins de neige fraîche (${Math.round(cmNext)} cm contre ${Math.round(cmRef)} cm)`);
  }
  if (a && b) {
    const dv = b.vent_kmh - a.vent_kmh;
    if (mieux && dv >= 10) r.push(`moins de vent (${Math.round(a.vent_kmh)} contre ${Math.round(b.vent_kmh)} km/h)`);
    if (!mieux && dv <= -10) r.push(`plus de vent (${Math.round(a.vent_kmh)} contre ${Math.round(b.vent_kmh)} km/h)`);
    const dt = b.t_max.haut - a.t_max.haut;
    if (mieux && dt >= 3) r.push('plus froid, neige mieux conservée');
    if (!mieux && dt <= -3) r.push('plus doux, neige moins bien conservée');
  }
  const na = m.niveau(next);
  const nb = m.niveau(ref);
  if (na && nb) {
    if (mieux && na.niveau < nb.niveau) r.push(`danger plus bas (niveau ${na.niveau} contre ${nb.niveau})`);
    if (!mieux && na.niveau > nb.niveau) r.push(`danger plus élevé (niveau ${na.niveau} contre ${nb.niveau})`);
  }
  return r.slice(0, 3);
}

/** En dessous de cet écart entre deux notes moyennes, les deux jours se valent. */
const ECART_MOYENNE = 4;

/** Le verdict : une ou deux phrases calculées, avec les nuances de confiance et de danger. */
export function calculerVerdict(m: Modele): Verdict {
  const n = m.jours.length;
  const vide: Verdict = { titre: '', detail: '', notes: [], meilleur: null, ref: 0 };
  if (n === 0) {
    return { ...vide, titre: 'Les prévisions ne sont pas disponibles.', detail: 'Aucun fichier de prévision ou de conditions n\'a pu être lu. Rien n\'est affiché plutôt que des valeurs inventées.' };
  }

  const soir = new Date().getHours() >= 17;
  const ref = soir && n > 2 ? 1 : 0;
  const next = ref + 1;
  const stats = m.jours.map((_, i) => m.stats(i));
  const aDesFaces = stats.some((s) => s.meilleure);
  const notes: NoteVerdict[] = [];

  if (!aDesFaces) {
    const plus = stats.filter((s) => s.neige).sort((a, b) => b.neige!.cm - a.neige!.cm)[0];
    return {
      ...vide,
      titre: 'Des données manquent : impossible de noter la neige.',
      detail: plus?.neige && plus.neige.cm >= 3
        ? `D'après la météo seule, la plus forte chute est attendue ${nomJour(plus.date, plus.i)} : ${Math.round(plus.neige.cm)} cm en altitude ${aStation(plus.neige.station)}.`
        : 'La météo seule ne laisse pas attendre de chute notable.',
    };
  }

  // On ne regarde que les jours encore skiables.
  const meilleur = meilleurJour(m, STATIONS.map((s) => s.id), ref);
  const sRef = stats[ref];
  const sNext = stats[next];

  let titre: string;
  if (!meilleur) {
    titre = 'Pas de note de neige pour les jours à venir.';
  } else if (sRef?.meilleure && sNext?.meilleure) {
    const diff = sNext.meilleure.moyenne - sRef.meilleure.moyenne;
    const jN = cap(nomJour(sNext.date, next));
    const jR = nomJour(sRef.date, ref);
    if (diff >= ECART_MOYENNE) {
      const r = raisonsDeLEcart(m, sNext.meilleure.station, next, ref, true);
      titre = `${jN} sera meilleur${r.length ? ` : ${liste(r)}` : ''}.`;
    } else if (diff <= -ECART_MOYENNE) {
      const r = raisonsDeLEcart(m, sNext.meilleure.station, next, ref, false);
      titre = `${jN} sera moins bon ${/^[aeiouy]/i.test(jR) ? "qu'" : 'que '}${jR}${r.length ? ` : ${liste(r)}` : ''}.`;
    } else {
      titre = `${jN} ressemblera à ${jR} : la neige ne change pas vraiment.`;
    }
  } else {
    titre = `${cap(nomJour(m.jours[meilleur.i], meilleur.i))} sera le meilleur jour.`;
  }

  let detail = '';
  if (meilleur) {
    const r = raisonsDuJour(m, meilleur.station, meilleur.i);
    const date = m.jours[meilleur.i];
    const jour = meilleur.i === ref || meilleur.i === next ? nomJour(date, meilleur.i) : jourComplet(date);
    detail = `${cap(jour)} est le meilleur jour de la semaine, et ${nomStation(meilleur.station)} la meilleure station : neige notée ${Math.round(meilleur.moyenne)} sur 100 en moyenne${r.length ? ` (${liste(r)})` : ''}.`;

    const mj = m.meteoJour(meilleur.station, meilleur.i);
    if (mj && mj.confiance < 40) notes.push({ ton: 'alerte', texte: `Prévision très incertaine à cette échéance (confiance ${Math.round(mj.confiance)} %) : à reconsulter les jours précédents.` });
    else if (mj && mj.confiance < 65) notes.push({ ton: 'info', texte: `Confiance moyenne à cette échéance (${Math.round(mj.confiance)} %) : la prévision peut encore bouger.` });
    if (!m.niveau(meilleur.i)?.officiel) notes.push({ ton: 'info', texte: `Danger estimé par notre modèle ce jour-là, pas encore officiel : le bulletin de Météo-France peut le corriger.` });
  }

  return { titre, detail, notes, meilleur, ref };
}
