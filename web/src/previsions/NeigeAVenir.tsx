import { useMemo } from 'react';
import { metres } from '../donnees/format';
import type { IdNiveau, IdStation, MeteoStation } from '../types/contrats';
import type { Modele } from './calculs';
import { jourBref, jourComplet, nomJour } from './calculs';
import { COULEUR_NIVEAU, COULEURS_MODELES, ENCRE_2, FORMES_MODELES, GRILLE, ORDRE_NIVEAUX } from './couleurs';
import { Annonce, CleLegende, Infobulle, Legende, Marque, plafond, graduations, useCurseur, useLargeur } from './graphiques';
import type { LigneTip } from './graphiques';
import { Manque } from './Section';

const LIB_NIVEAU: Record<IdNiveau, string> = { haut: 'haut', milieu: 'milieu', bas: 'bas' };

/* ───────────── Chutes par jour, trois altitudes ───────────── */

function ChutesParJour({ ms, jours, jourSel }: { ms: MeteoStation; jours: string[]; jourSel: number }) {
  const [ref, largeur] = useLargeur();
  const n = jours.length;
  const g = { gauche: 38, droite: 8, haut: 4, titre: 18, panneau: 74, espace: 22, bas: 26 };
  const hauteur = g.haut + ORDRE_NIVEAUX.length * (g.titre + g.panneau + g.espace) - g.espace + g.bas;
  const bande = n ? (largeur - g.gauche - g.droite) / n : 0;
  const donnees = useMemo(() => jours.map((date) => ms.jours.find((j) => j.date === date) ?? null), [jours, ms]);
  // Un quart de marge en haut : le chiffre au-dessus de la plus haute barre ne touche pas le titre.
  const ymax = plafond(1.25 * Math.max(1, ...donnees.map((j) => Math.max(0, ...ORDRE_NIVEAUX.map((k) => j?.neige_cm?.[k]?.max ?? 0)))), 3);
  const ticks = graduations(0, ymax, 2);
  const indexDepuisX = (x: number) => (bande > 0 ? Math.max(0, Math.min(n - 1, Math.floor((x - g.gauche) / bande))) : null);
  const { i: actif, props } = useCurseur(n, indexDepuisX);

  const lignesTip = (i: number): LigneTip[] => ORDRE_NIVEAUX.map((k) => {
    const v = donnees[i]?.neige_cm?.[k];
    const alt = ms.niveaux.find((x) => x.id === k)?.alt;
    const pluie = donnees[i]?.pluie_mm?.[k] ?? 0;
    return {
      couleur: COULEUR_NIVEAU[k],
      valeur: v ? `${Math.round(v.med)} cm` : '—',
      etiquette: `${alt ? metres(alt) : LIB_NIVEAU[k]}${v ? `, de ${Math.round(v.min)} à ${Math.round(v.max)} cm` : ''}${pluie >= 0.5 ? `, pluie ${Math.round(pluie)} mm` : ''}`,
    };
  });

  return (
    <div className="prev-graphe" ref={ref}>
      {largeur > 0 && (
        <svg width={largeur} height={hauteur} role="group" aria-label="Chutes de neige par jour, aux trois altitudes. Flèches gauche et droite pour parcourir les jours." {...props} className="prev-svg">
          {actif !== null && <rect x={g.gauche + actif * bande} y={0} width={bande} height={hauteur - g.bas + 6} fill="#f2f6fa" />}
          {jourSel >= 0 && jourSel < n && <rect x={g.gauche + jourSel * bande} y={0} width={bande} height={hauteur - g.bas + 6} fill="#e3eefb" opacity="0.7" />}
          {ORDRE_NIVEAUX.map((k, p) => {
            const top = g.haut + p * (g.titre + g.panneau + g.espace) + g.titre;
            const y = (v: number) => top + g.panneau - (v / ymax) * g.panneau;
            const alt = ms.niveaux.find((x) => x.id === k)?.alt;
            return (
              <g key={k}>
                <text x={g.gauche} y={top - 6} className="prev-svg__titre">{alt ? metres(alt) : LIB_NIVEAU[k]}{' '}<tspan className="prev-svg__aux">({LIB_NIVEAU[k]})</tspan></text>
                {ticks.map((t) => (
                  <g key={t}>
                    <line x1={g.gauche} x2={largeur - g.droite} y1={y(t)} y2={y(t)} stroke={t === 0 ? '#c4d2de' : GRILLE} strokeWidth="1" />
                    <text x={g.gauche - 6} y={y(t) + 4} textAnchor="end" className="prev-svg__tick">{t}</text>
                  </g>
                ))}
                {donnees.map((j, i) => {
                  const v = j?.neige_cm?.[k];
                  if (!v) return null;
                  const cx = g.gauche + (i + 0.5) * bande;
                  const bw = Math.min(24, bande * 0.5);
                  const hb = (v.med / ymax) * g.panneau;
                  const r = Math.min(4, hb);
                  return (
                    <g key={i}>
                      {hb >= 0.5 && (
                        <path d={`M${cx - bw / 2} ${y(0)}V${y(v.med) + r}Q${cx - bw / 2} ${y(v.med)} ${cx - bw / 2 + r} ${y(v.med)}H${cx + bw / 2 - r}Q${cx + bw / 2} ${y(v.med)} ${cx + bw / 2} ${y(v.med) + r}V${y(0)}Z`} fill={COULEUR_NIVEAU[k]} />
                      )}
                      {v.max - v.min >= 0.5 && (
                        <>
                          <path d={`M${cx} ${y(v.min)}V${y(v.max)}M${cx - 4} ${y(v.max)}H${cx + 4}M${cx - 4} ${y(v.min)}H${cx + 4}`} stroke="#fff" strokeWidth="4" fill="none" />
                          <path d={`M${cx} ${y(v.min)}V${y(v.max)}M${cx - 4} ${y(v.max)}H${cx + 4}M${cx - 4} ${y(v.min)}H${cx + 4}`} stroke={ENCRE_2} strokeWidth="1.5" fill="none" />
                        </>
                      )}
                      {p === 0 && v.med >= 0.5 && <text x={cx} y={y(Math.max(v.max, v.med)) - 6} textAnchor="middle" className="prev-svg__val">{Math.round(v.med)}</text>}
                    </g>
                  );
                })}
              </g>
            );
          })}
          {jours.map((d, i) => (
            <text key={d} x={g.gauche + (i + 0.5) * bande} y={hauteur - 8} textAnchor="middle" className={`prev-svg__tick ${i === jourSel ? 'prev-svg__tick--sel' : ''}`}>
              {bande < 52 ? jourBref(d).replace(/^(\S{3})\S*\.?\s/, '$1 ') : jourBref(d)}
            </text>
          ))}
        </svg>
      )}
      {actif !== null && largeur > 0 && (
        <Infobulle x={g.gauche + (actif + 0.5) * bande} largeur={largeur} titre={jourComplet(jours[actif])} lignes={lignesTip(actif)} />
      )}
      <Annonce texte={actif === null ? '' : `${jourComplet(jours[actif])} : ${lignesTip(actif).map((l) => `${l.valeur}, ${l.etiquette}`).join(' ; ')}`} />
    </div>
  );
}

/* ───────────── Cumul par modèle ───────────── */

function CumulParModele({ ms, jours, niveauAlt }: { ms: MeteoStation; jours: string[]; niveauAlt: number | undefined }) {
  const [ref, largeur] = useLargeur();
  const n = jours.length;
  const g = { gauche: 38, droite: 8, haut: 18, bas: 28 };
  const hauteur = 210;
  const bande = n ? (largeur - g.gauche - g.droite) / n : 0;
  const maxi = Math.max(1, ...ms.modeles.flatMap((m) => m.cumul_cm.map((v) => (typeof v === 'number' ? v : 0))));
  const ymax = plafond(maxi, 4);
  const ticks = graduations(0, ymax, 4);
  const y = (v: number) => g.haut + (hauteur - g.haut - g.bas) * (1 - v / ymax);
  const x = (i: number) => g.gauche + (i + 0.5) * bande;
  const indexDepuisX = (px: number) => (bande > 0 ? Math.max(0, Math.min(n - 1, Math.floor((px - g.gauche) / bande))) : null);
  const { i: actif, props } = useCurseur(n, indexDepuisX);

  const tips = (i: number): LigneTip[] => ms.modeles.map((m, k) => ({
    couleur: COULEURS_MODELES[k % COULEURS_MODELES.length],
    etiquette: m.nom,
    valeur: typeof m.cumul_cm[i] === 'number' ? `${Math.round(m.cumul_cm[i] as number)} cm` : 'pas de prévision',
  }));

  return (
    <div className="prev-graphe" ref={ref}>
      <Legende>
        {ms.modeles.map((m, k) => (
          <CleLegende key={m.nom} couleur={COULEURS_MODELES[k % COULEURS_MODELES.length]} forme={FORMES_MODELES[k % FORMES_MODELES.length]} texte={m.nom} />
        ))}
      </Legende>
      {largeur > 0 && (
        <svg width={largeur} height={hauteur} role="group" aria-label={`Neige cumulée par modèle${niveauAlt ? ` à ${metres(niveauAlt)}` : ''}. Flèches gauche et droite pour parcourir les jours.`} {...props} className="prev-svg">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={g.gauche} x2={largeur - g.droite} y1={y(t)} y2={y(t)} stroke={t === 0 ? '#c4d2de' : GRILLE} strokeWidth="1" />
              <text x={g.gauche - 6} y={y(t) + 4} textAnchor="end" className="prev-svg__tick">{t}</text>
            </g>
          ))}
          <text x={g.gauche - 34} y={g.haut - 2} className="prev-svg__aux" aria-hidden="true">cm</text>
          {actif !== null && <line x1={x(actif)} x2={x(actif)} y1={g.haut} y2={hauteur - g.bas} stroke={ENCRE_2} strokeWidth="1" />}
          {ms.modeles.map((m, k) => {
            const c = COULEURS_MODELES[k % COULEURS_MODELES.length];
            const segments: string[] = [];
            let cur = '';
            m.cumul_cm.forEach((v, i) => {
              if (typeof v === 'number') cur += `${cur ? 'L' : 'M'}${x(i)} ${y(v)}`;
              else if (cur) { segments.push(cur); cur = ''; }
            });
            if (cur) segments.push(cur);
            return (
              <g key={m.nom}>
                {segments.map((d, s) => <path key={s} d={d} fill="none" stroke={c} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />)}
                {m.cumul_cm.map((v, i) => typeof v === 'number' ? <Marque key={i} forme={FORMES_MODELES[k % FORMES_MODELES.length]} x={x(i)} y={y(v)} couleur={c} r={actif === i ? 5 : 4} /> : null)}
              </g>
            );
          })}
          {jours.map((d, i) => (
            <text key={d} x={x(i)} y={hauteur - 9} textAnchor="middle" className="prev-svg__tick">
              {bande < 52 ? jourBref(d).replace(/^(\S{3})\S*\.?\s/, '$1 ') : jourBref(d)}
            </text>
          ))}
        </svg>
      )}
      {actif !== null && largeur > 0 && <Infobulle x={x(actif)} largeur={largeur} titre={`Cumul à la fin de ${nomJour(jours[actif], actif)}`} lignes={tips(actif)} />}
      <Annonce texte={actif === null ? '' : `Cumul à la fin de ${nomJour(jours[actif], actif)} : ${tips(actif).map((l) => `${l.etiquette} ${l.valeur}`).join(', ')}`} />
    </div>
  );
}

/** Une phrase qui traduit l'écart entre modèles à l'échéance la plus lointaine couverte par au moins trois d'entre eux. */
function phraseAccord(ms: MeteoStation, jours: string[]): string | null {
  const valeurs = (i: number) => ms.modeles.map((m) => m.cumul_cm[i]).filter((v): v is number => typeof v === 'number');
  for (const mini of [3, 2]) {
    for (let i = jours.length - 1; i >= 1; i--) {
      const v = valeurs(i);
      if (v.length < mini) continue;
      // Un modèle qui s'arrête avant donne un minimum : ce qu'il a déjà vu tomber compte.
      const vus = ms.modeles.flatMap((m) => Math.max(...m.cumul_cm.slice(0, i + 1).map((x) => x ?? -1))).filter((x) => x >= 0);
      const lo = Math.min(...v), hi = Math.max(...vus);
      const moy = v.reduce((a, b) => a + b, 0) / v.length;
      const echeance = `d'ici ${nomJour(jours[i], i)}`;
      if (hi < 3) return `Les modèles s'accordent : pas de chute notable ${echeance} (${vus.length} modèles).`;
      if (hi - lo <= Math.max(4, 0.3 * moy)) return `Les modèles s'accordent : environ ${Math.round(moy)} cm ${echeance} (${vus.length} modèles, de ${Math.round(lo)} à ${Math.round(hi)} cm).`;
      return `Prévision incertaine : de ${Math.round(lo)} à ${Math.round(hi)} cm ${echeance}, selon le modèle (${vus.length} modèles).`;
    }
  }
  return null;
}

export function NeigeAVenir({ modele, station, jour }: { modele: Modele; station: IdStation; jour: number }) {
  const ms = modele.meteoStation(station);
  const jours = modele.jours;
  if (!ms || !jours.length) return <Manque>La météo de cette station est indisponible : pas de prévision de neige à afficher.</Manque>;
  const milieu = modele.idNiveau(station, 'milieu');
  const phrase = phraseAccord(ms, jours);
  const portee = ms.modeles.map((m) => {
    let dernier = -1;
    m.cumul_cm.forEach((v, i) => { if (typeof v === 'number') dernier = i; });
    return `${m.nom} jusqu'à ${dernier >= 0 ? nomJour(jours[dernier], dernier) : 'aucune échéance'}`;
  });

  return (
    <div className="prev-duo">
      <div className="prev-bloc">
        <h3 className="prev-h3">Chutes par jour, aux trois altitudes</h3>
        <p className="prev-petit prev-legende-texte">Barre : valeur médiane des modèles. Trait : écart entre le plus faible et le plus fort. Même échelle pour les trois altitudes.</p>
        <ChutesParJour ms={ms} jours={jours} jourSel={jour} />
        <details className="prev-tableau">
          <summary>Afficher les valeurs en tableau</summary>
          <table>
            <thead><tr><th scope="col">Jour</th>{ORDRE_NIVEAUX.map((k) => <th scope="col" key={k}>{ms.niveaux.find((x) => x.id === k)?.alt ? metres(ms.niveaux.find((x) => x.id === k)!.alt) : k}</th>)}</tr></thead>
            <tbody>
              {jours.map((d) => {
                const j = ms.jours.find((x) => x.date === d);
                return (
                  <tr key={d}>
                    <th scope="row">{jourBref(d)}</th>
                    {ORDRE_NIVEAUX.map((k) => <td key={k}>{j ? `${Math.round(j.neige_cm[k].med)} cm (${Math.round(j.neige_cm[k].min)} à ${Math.round(j.neige_cm[k].max)})` : '—'}</td>)}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </details>
      </div>
      <div className="prev-bloc">
        <h3 className="prev-h3">Cumul par modèle{milieu ? `, à ${metres(milieu.alt)}` : ''}</h3>
        {phrase ? <p className="prev-accord">{phrase}</p> : <p className="prev-accord">Un seul modèle couvre ces jours : impossible de dire s'ils s'accordent.</p>}
        <CumulParModele ms={ms} jours={jours} niveauAlt={milieu?.alt} />
        <p className="prev-petit">Neige cumulée depuis aujourd'hui, en fin de journée. Chaque modèle s'arrête à son échéance : {portee.join(', ')}.</p>
        <details className="prev-tableau">
          <summary>Afficher les valeurs en tableau</summary>
          <table>
            <thead><tr><th scope="col">Jour</th>{ms.modeles.map((m) => <th scope="col" key={m.nom}>{m.nom}</th>)}</tr></thead>
            <tbody>
              {jours.map((d, i) => (
                <tr key={d}>
                  <th scope="row">{jourBref(d)}</th>
                  {ms.modeles.map((m) => <td key={m.nom}>{typeof m.cumul_cm[i] === 'number' ? `${Math.round(m.cumul_cm[i] as number)} cm` : '—'}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </div>
    </div>
  );
}
