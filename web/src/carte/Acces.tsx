import { useId, useMemo, type PointerEvent } from 'react';
import type { EtatOuverture, Face, OptionAcces } from '../types/contrats';
import { distance, duree, heure, jourLong, jourParis, jourParisDe, metres } from '../donnees/format';
import { TYPE_SEGMENT, estFermee, gpx, pointNoir, telecharger, texteFerme, type OptionVue } from './donneesCarte';
import { IcAlerte, IcLien, IcRemontee, IcTelecharger, IcViser } from './Icones';

const ETAT: Record<EtatOuverture, string> = { ouvert: 'Ouverte', ferme: 'Fermée', prevision: 'Ouverture prévue', hors_saison: 'Fermée, hors saison', inconnu: 'État inconnu' };

interface Props {
  face: Face;
  options: OptionVue[] | null;
  indice: number;
  choisir: (i: number) => void;
  releve: string | null;
  aujourdhui: boolean;
  dist: number | null;
  survoler: (d: number | null) => void;
  voirTrace: (o: OptionAcces) => void;
}

export function Acces({ face, options, indice, choisir, releve, aujourdhui, dist, survoler, voirTrace }: Props) {
  if (!options) return <p className="cx-vide">L'accès à cette face n'est pas renseigné.</p>;
  if (!options.length) return <p className="cx-vide">Nous n'avons trouvé aucun chemin praticable depuis les remontées : trop loin, trop raide, trop de montée à pied, ou une descente coupée par des barres rocheuses.</p>;
  const vue = options[Math.min(indice, options.length - 1)];
  const o = vue.option;
  // La mention « non vérifié » vient du type de tracé, pas du fichier : elle ne peut pas manquer.
  const avert = [...(o.origine === 'calcule' ? ['Tracé calculé, non vérifié sur le terrain.'] : []), ...(o.avertissements ?? []).filter((a) => !a.startsWith('Tracé calculé'))];
  return (
    <div className="acces">
      {options.length > 1 && (
        <div className="acces__options" role="radiogroup" aria-label="Choix de l'accès">
          {options.map((x, i) => (
            <button key={x.option.id} role="radio" aria-checked={x === vue} onClick={() => choisir(i)}>
              <span className="acces__nom">{x.option.titre}</span>
              <span>{x.fermees.length ? <b className="acces__ferme">{texteFerme(x.fermees[0])}</b> : <>{duree(x.option.duree_min)}, {metres(x.option.montee_a_pied_m)} à pied{pointNoir(x) && `, ${pointNoir(x)}`}</>}</span>
            </button>
          ))}
        </div>
      )}
      {options.length === 1 && <h4 className="acces__titre">{o.titre}</h4>}
      {pointNoir(vue) && (
        <div className="cx-alerte"><IcAlerte />
          <div>
            <b>À évaluer sur place</b>
            <ul className="acces__points">
              {o.engage && <li>Accès engagé, le seul trouvé : plus long, plus raide ou plus à pied que d'habitude.</li>}
              {vue.raide !== null && <li>Pente de {Math.round(vue.raide)}° hors piste, au-dessus de la limite du jour.</li>}
              {vue.exposees.length > 0 && <li>Traverse une pente dangereuse : {vue.exposees.join(', ')}.</li>}
              {vue.dessous.length > 0 && <li>Passe sous une pente dangereuse : {vue.dessous.join(', ')}.</li>}
            </ul>
          </div>
        </div>
      )}
      {vue.fermees.length > 0 && (
        <p className="cx-alerte cx-alerte--rouge"><IcAlerte /> <span><b>{vue.fermees.map((l, i) => (i ? `${texteFerme(l)[0].toLowerCase()}${texteFerme(l).slice(1)}` : texteFerme(l))).join(', ')}.</b> {aujourdhui ? 'Cet accès ne fonctionne pas pour le moment.' : 'Ne comptez sur cet accès que si l\'ouverture est annoncée.'}</span></p>
      )}

      <dl className="acces__chiffres">
        <div><dt>Durée</dt><dd className="chiffre">{duree(o.duree_min)}</dd></div>
        <div><dt>Distance</dt><dd className="chiffre">{distance(o.distance_m)}</dd></div>
        <div><dt>À pied</dt><dd className="chiffre">{metres(o.montee_a_pied_m)}</dd></div>
        {o.pente_max_approche > 0 && <div><dt>Pente à l'approche</dt><dd className="chiffre">{Math.round(o.pente_max_approche)}°</dd></div>}
        {o.pente_max_descente > 0 && <div><dt>Pente à la descente</dt><dd className="chiffre">{Math.round(o.pente_max_descente)}°</dd></div>}
      </dl>

      <Profil o={o} dist={dist} survoler={survoler} />

      {o.etapes?.length > 0 && <ol className="acces__etapes">{o.etapes.map((e, i) => <li key={i}>{e}</li>)}</ol>}

      {vue.remontees.length > 0 && (
        <>
          <ul className="acces__remontees">
            {vue.remontees.map((r) => (
              <li key={r.id}><IcRemontee taille={20} /><span>{r.nom}</span><b className={estFermee(r.etat) ? 'acces__ferme' : r.etat === 'ouvert' ? 'acces__ouvert' : ''}>{ETAT[r.etat]}</b></li>
            ))}
          </ul>
          <p className="liste__note">{releve ? `État des remontées relevé ${jourParisDe(releve) === jourParis() ? "aujourd'hui" : jourLong(jourParisDe(releve))} à ${heure(releve)}${aujourdhui ? '' : ', il peut changer d\'ici là'}.` : "L'état des remontées n'est pas disponible."}</p>
        </>
      )}

      {avert.length > 0 && (
        <ul className="acces__avert">{avert.map((a) => <li key={a}><IcAlerte taille={20} /><span>{a}</span></li>)}</ul>
      )}
      {o.origine !== 'calcule' && (
        <p className="acces__origine"><b>Itinéraire documenté</b>{o.source && <> par <a href={o.source.url} target="_blank" rel="noopener noreferrer">{o.source.nom}</a></>}.</p>
      )}
      <div className="acces__actions">
        <button className="cx-bouton" onClick={() => voirTrace(o)}><IcViser taille={20} /> Voir le trajet</button>
        <button className="cx-bouton" onClick={() => telecharger(`${face.id}.gpx`, gpx(face, o))}><IcTelecharger taille={20} /> Fichier GPX</button>
      </div>
      {face.c2c?.length > 0 && (
        <ul className="acces__liens">
          {face.c2c.map((l) => <li key={l.id}><a href={l.url} target="_blank" rel="noopener noreferrer"><IcLien taille={18} /><span>{l.titre}{l.cotation ? `, ${l.cotation}` : ''} <small>sur Camptocamp</small></span></a></li>)}
        </ul>
      )}
    </div>
  );
}

const L = 352;
const H = 132;
const [X0, X1, Y0, Y1] = [40, L - 8, 12, H - 22];

/** Profil d'altitude, une couleur par type de tronçon, lié au tracé de la carte. */
function Profil({ o, dist, survoler }: { o: OptionAcces; dist: number | null; survoler: (d: number | null) => void }) {
  const cle = useId();
  const p = o.profil ?? [];
  const g = useMemo(() => {
    if (p.length < 2) return null;
    const total = p[p.length - 1][0] || 1;
    const alts = p.map((x) => x[1]);
    const [bas, haut] = [Math.floor(Math.min(...alts) / 100) * 100, Math.ceil(Math.max(...alts) / 100) * 100];
    const x = (d: number) => X0 + (d / total) * (X1 - X0);
    const y = (a: number) => Y1 - ((a - bas) / Math.max(1, haut - bas)) * (Y1 - Y0);
    const troncons: { seg: number; d: string }[] = [];
    p.forEach(([d, a, seg], i) => {
      const dernier = troncons[troncons.length - 1];
      const pt = `${x(d).toFixed(1)},${y(a).toFixed(1)}`;
      if (dernier?.seg === seg) dernier.d += ` L${pt}`;
      else troncons.push({ seg, d: i > 0 ? `M${x(p[i - 1][0]).toFixed(1)},${y(p[i - 1][1]).toFixed(1)} L${pt}` : `M${pt}` });
    });
    const aire = `M${X0},${Y1} ${p.map(([d, a]) => `L${x(d).toFixed(1)},${y(a).toFixed(1)}`).join(' ')} L${X1},${Y1} Z`;
    return { total, bas, haut, x, y, troncons, aire };
  }, [p]);
  if (!g) return null;
  const types = [...new Set(o.segments.map((s) => s.type))];
  let altVisee: number | null = null;
  if (dist !== null) {
    const i = Math.max(1, p.findIndex((x) => x[0] >= dist));
    const [a, b] = [p[i - 1], p[i]];
    if (a && b) altVisee = a[1] + (b[1] - a[1]) * (b[0] > a[0] ? Math.min(1, Math.max(0, (dist - a[0]) / (b[0] - a[0]))) : 0);
  }
  const viser = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * L;
    survoler(Math.min(g.total, Math.max(0, ((px - X0) / (X1 - X0)) * g.total)));
  };
  const couleur = (seg: number) => TYPE_SEGMENT[o.segments[seg]?.type]?.couleur ?? '#10263b';
  return (
    <figure className="profil">
      <svg viewBox={`0 0 ${L} ${H}`} onPointerMove={viser} onPointerDown={viser} onPointerLeave={() => survoler(null)} role="img" aria-label={`Profil d'altitude du trajet, de ${metres(p[0][1])} à ${metres(p[p.length - 1][1])}, point haut ${metres(Math.max(...p.map((x) => x[1])))}`}>
        {[g.bas, (g.bas + g.haut) / 2, g.haut].map((a) => (
          <g key={a}><line x1={X0} x2={X1} y1={g.y(a)} y2={g.y(a)} className="profil__grille" /><text x={X0 - 6} y={g.y(a) + 4} className="profil__texte" textAnchor="end">{Math.round(a)}</text></g>
        ))}
        <path d={g.aire} className="profil__aire" />
        {g.troncons.map((t, i) => (
          <path key={`${cle}${i}`} d={t.d} fill="none" stroke={couleur(t.seg)} strokeWidth="3" strokeLinejoin="round" strokeDasharray={o.segments[t.seg]?.type === 'remontee' ? '5 3' : undefined} />
        ))}
        <text x={X0} y={H - 6} className="profil__texte">0</text>
        <text x={X1} y={H - 6} className="profil__texte" textAnchor="end">{distance(g.total)}</text>
        {dist !== null && altVisee !== null && (
          <g>
            <line x1={g.x(dist)} x2={g.x(dist)} y1={Y0} y2={Y1} className="profil__curseur" />
            <circle cx={g.x(dist)} cy={g.y(altVisee)} r="5" className="profil__point" />
            <text x={Math.min(X1 - 60, Math.max(X0 + 60, g.x(dist)))} y={H - 6} textAnchor="middle" className="profil__texte profil__texte--fort">{metres(altVisee)} à {distance(dist)}</text>
          </g>
        )}
      </svg>
      <figcaption>{types.map((t) => <span key={t}><i className={t === 'remontee' ? 'tiret' : ''} style={{ color: TYPE_SEGMENT[t].couleur }} />{TYPE_SEGMENT[t].nom}</span>)}</figcaption>
    </figure>
  );
}
