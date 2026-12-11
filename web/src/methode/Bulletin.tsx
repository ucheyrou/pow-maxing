import { useState } from 'react';
import type { Donnees } from '../donnees/chargement';
import { ORIENTATIONS, categorieBera, heure, jourLong, metres, nomOrientation } from '../donnees/format';
import { NiveauBera } from '../ui/Commun';
import { Origine } from '../previsions/Origine';
import { cap, jourParties } from '../previsions/calculs';
import type { Bulletin, BulletinJour, Orientation } from '../types/contrats';

function RoseVersants({ orientations, niveau }: { orientations: Orientation[]; niveau: number }) {
  const c = categorieBera(niveau);
  const pt = (deg: number, r: number) => `${50 + r * Math.sin((deg * Math.PI) / 180)},${50 - r * Math.cos((deg * Math.PI) / 180)}`;
  const lettres: [string, number][] = [['N', 0], ['E', 90], ['S', 180], ['O', 270]];
  const phrase = !orientations.length ? 'Aucun versant signalé'
    : orientations.length === ORIENTATIONS.length ? 'Tous les versants sont concernés'
      : `Versants les plus dangereux : ${orientations.map(nomOrientation).join(', ')}`;
  return (
    <figure className="meth-rose">
      <svg viewBox="0 0 100 100" width="132" height="132" role="img" aria-label={phrase}>
        {ORIENTATIONS.map((o, i) => {
          const a = i * 45;
          const actif = orientations.includes(o);
          return (
            <path key={o} d={`M50,50 L${pt(a - 22.5, 36)} A36,36 0 0 1 ${pt(a + 22.5, 36)} Z`} fill={actif ? c.couleur : '#f2f6fa'} stroke="#10263b" strokeWidth={actif ? 1.6 : 0.8} strokeLinejoin="round" />
          );
        })}
        {lettres.map(([l, a]) => <text key={l} x={50 + 45 * Math.sin((a * Math.PI) / 180)} y={50 - 45 * Math.cos((a * Math.PI) / 180) + 3.5} textAnchor="middle" fontSize="10" fontWeight="600" fill="#46607a">{l}</text>)}
      </svg>
      <figcaption className="meth-petit">
        {phrase}.
      </figcaption>
    </figure>
  );
}

function libellePalier(p: BulletinJour['paliers'][number]): string {
  if (p.de !== null && p.a !== null) return `De ${metres(p.de)} à ${metres(p.a)}`;
  if (p.de !== null) return `Au-dessus de ${metres(p.de)}`;
  if (p.a !== null) return `Sous ${metres(p.a)}`;
  return 'Toutes altitudes';
}

/** Neige fraîche du bulletin : les jours secs tiennent en une ligne. */
function NeigeFraiche({ jours }: { jours: Bulletin['neige_fraiche'] }) {
  const tombee = jours.filter((n) => n.max_cm > 0);
  const secs = jours.length - tombee.length;
  return (
    <>
      {tombee.map((n) => <li key={n.date}>Neige fraîche {n.prevu ? 'attendue ' : ''}le {jourLong(n.date)} : {n.min_cm === n.max_cm ? n.max_cm : `de ${n.min_cm} à ${n.max_cm}`} cm.</li>)}
      {secs > 0 && <li>{secs === 1 ? 'Un jour' : `${secs} jours`} sans neige fraîche parmi les {jours.length} jours cités.</li>}
    </>
  );
}

const ETAT: Record<Bulletin['etat'], string> = { a_jour: 'À jour', perime: 'Périmé', absent: 'Absent' };

export function BulletinBloc({ donnees, jourInitial }: { donnees: Donnees; jourInitial: number }) {
  const b = donnees.bulletin;
  const [choix, setChoix] = useState(jourInitial);
  if (!b) {
    return (
      <p className="meth-manque" role="note">
        Le bulletin avalanche n'a pas pu être chargé. Tant qu'il manque, le danger est supposé au moins de niveau 3 (marqué).
      </p>
    );
  }
  const frais = b.etat === 'a_jour';
  const jour = b.jours[Math.min(choix, b.jours.length - 1)] ?? null;
  const textes: [string, string | null][] = [
    ['Résumé', b.textes?.resume ?? null],
    ['Stabilité du manteau', b.textes?.stabilite ?? null],
    ['Qualité de la neige', b.textes?.qualite ?? null],
    ['Tendance', b.textes?.tendance ?? null],
  ];
  const aDesTextes = textes.some(([, t]) => t);
  const emis = b.emis_le ? `${jourLong(b.emis_le.slice(0, 10))} à ${heure(b.emis_le)}` : null;

  return (
    <div className="meth-bulletin">
      {!frais && (
        <p className="meth-alerte" role="alert">
          Bulletin {b.etat === 'perime' ? 'périmé' : 'absent'} : le danger affiché est supposé au moins de niveau 3 (marqué). Les chiffres ci-dessous sont les derniers connus, à ne pas prendre pour l'état actuel.
        </p>
      )}
      <dl className="meth-faits">
        <div><dt>Massif</dt><dd>{b.massif}</dd></div>
        <div><dt>État</dt><dd><span className={`meth-etat meth-etat--${b.etat}`}>{ETAT[b.etat]}</span></dd></div>
        <div><dt>Émis</dt><dd>{emis ?? 'date inconnue'}</dd></div>
        {b.valide_jusqu_a && <div><dt>Valable jusqu'au</dt><dd>{jourLong(b.valide_jusqu_a.slice(0, 10))} à {heure(b.valide_jusqu_a)}</dd></div>}
        <div><dt>Source</dt><dd>{b.source}</dd></div>
      </dl>
      <p><a className="meth-lien" href={b.url} target="_blank" rel="noreferrer">Lire le bulletin complet sur le site de Météo-France</a></p>

      <div className="meth-choix" role="group" aria-label="Jour du bulletin">
        {b.jours.map((j, i) => {
          const p = jourParties(j.date);
          return (
            <button key={j.date} className="meth-chip" aria-pressed={i === choix} onClick={() => setChoix(i)}>
              {i === 0 ? 'Auj.' : i === 1 ? 'Dem.' : `${cap(p.semaine)} ${p.numero}`}
              <span className="meth-chip__o">{j.officiel && frais ? 'officiel' : 'estimé'}</span>
            </button>
          );
        })}
      </div>

      {jour && (
        <div className="meth-jour">
          <div className="meth-jour__niveaux">
            <h3 className="meth-h3">
              {cap(jourLong(jour.date))} <Origine officiel={jour.officiel && frais} suppose={!frais} />
            </h3>
            {!jour.officiel && <p className="meth-petit">Jour non couvert par le bulletin officiel : niveaux estimés par notre modèle à partir du dernier bulletin et de la météo prévue.</p>}
            <table className="meth-table">
              <caption className="sr">Niveau de risque d'avalanche par altitude et demi-journée</caption>
              <thead><tr><th scope="col">Altitude</th><th scope="col">Matin</th><th scope="col">Après-midi</th></tr></thead>
              <tbody>
                {jour.paliers.length === 0 && <tr><td colSpan={3} className="meth-petit">Pas de détail par altitude dans le bulletin.</td></tr>}
                {[...jour.paliers].sort((a, b) => (b.de ?? -1) - (a.de ?? -1)).map((p, k) => (
                  <tr key={k}>
                    <th scope="row">{libellePalier(p)}</th>
                    {[p.matin, p.apres_midi].map((n, m) => (
                      <td key={m}><span className="meth-niv"><NiveauBera niveau={n} /><span>{n} sur 5, {categorieBera(n).nom.toLowerCase()}</span></span></td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            {jour.commentaire && <p className="meth-citation-ligne">{jour.commentaire}</p>}
          </div>
          <RoseVersants orientations={jour.orientations ?? []} niveau={jour.niveau_max} />
        </div>
      )}

      {b.situations?.length > 0 && (
        <div>
          <h3 className="meth-h3">Situations avalancheuses typiques</h3>
          <ul className="meth-liste">{b.situations.map((s) => <li key={s.code}>{s.libelle}<span className="meth-petit"> (type {s.code})</span></li>)}</ul>
        </div>
      )}

      <div className="meth-textes">
        <h3 className="meth-h3">Textes de Météo-France</h3>
        {aDesTextes ? (
          <>
            <p className="meth-petit">Cités tels que publiés{emis ? `, bulletin émis le ${emis}` : ''}. Nous ne les reformulons pas.</p>
            {textes.filter(([, t]) => t).map(([titre, t]) => (
              <figure key={titre} className="meth-citation">
                <figcaption>{titre}</figcaption>
                <blockquote>{t}</blockquote>
              </figure>
            ))}
          </>
        ) : <p className="meth-manque">Le bulletin ne contient pas de texte pour le moment.</p>}
      </div>

      {(b.enneigement?.length > 0 || b.limite_skiable || b.neige_fraiche?.length > 0) && (
        <>
          {b.complements_du && <p className="meth-petit">Les chiffres qui suivent viennent du bulletin complet du {jourLong(b.complements_du)}, le dernier mis à disposition. Les textes ci-dessus sont plus récents : en cas d'écart, fiez-vous à eux.</p>}
          <div className="meth-enneigement">
            {b.enneigement?.length > 0 && (
              <div>
                <h3 className="meth-h3">Enneigement</h3>
                <table className="meth-table">
                  <thead><tr><th scope="col">Altitude</th><th scope="col">Versants nord</th><th scope="col">Versants sud</th></tr></thead>
                  <tbody>{b.enneigement.map((e) => <tr key={e.alt}><th scope="row">{metres(e.alt)}</th><td>{e.nord_cm} cm</td><td>{e.sud_cm} cm</td></tr>)}</tbody>
                </table>
              </div>
            )}
            <ul className="meth-liste">
              {b.limite_skiable && <li>Limite du skiable : {metres(b.limite_skiable.nord)} au nord, {metres(b.limite_skiable.sud)} au sud.</li>}
              <NeigeFraiche jours={b.neige_fraiche ?? []} />
            </ul>
          </div>
        </>
      )}
    </div>
  );
}
