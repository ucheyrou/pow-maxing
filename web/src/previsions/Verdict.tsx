import { changer } from '../etat';
import { nomStation } from '../donnees/format';
import { NiveauBera, PastilleDanger, ScoreNeige } from '../ui/Commun';
import type { Modele } from './calculs';
import { cap, jourComplet } from './calculs';
import type { Verdict } from './calculVerdict';
import { Origine } from './Origine';

export function VerdictBloc({ verdict, modele }: { verdict: Verdict; modele: Modele }) {
  const m = verdict.meilleur;
  const face = m ? modele.bilan(m.station, m.i).faces[0] ?? null : null;
  const niveau = m ? modele.niveau(m.i) : null;
  return (
    <section className="prev-verdict" aria-labelledby="prev-verdict-t">
      <h2 id="prev-verdict-t" className="sr">Le verdict</h2>
      <p className="prev-verdict__titre">{verdict.titre}</p>
      {verdict.detail && <p className="prev-verdict__detail">{verdict.detail}</p>}
      {m && (
        <dl className="prev-faits">
          <div><dt>Meilleur jour</dt><dd>{cap(jourComplet(modele.jours[m.i]))}</dd></div>
          <div><dt>Meilleure station</dt><dd className="prev-faits__ligne">{nomStation(m.station)} <ScoreNeige q={m.moyenne} taille="s" /></dd></div>
          {face && (
            <div>
              <dt>Sa meilleure face : neige, danger</dt>
              <dd className="prev-faits__ligne">{face.face.nom} <span className="prev-faits__puces"><ScoreNeige q={face.note} taille="s" />{face.d !== null && <PastilleDanger indice={face.d} taille="s" />}</span></dd>
            </div>
          )}
          {niveau && (
            <div>
              <dt>Risque d'avalanche</dt>
              <dd className="prev-faits__ligne"><NiveauBera niveau={niveau.niveau} taille="s" /><Origine officiel={niveau.officiel} suppose={niveau.suppose} /></dd>
            </div>
          )}
        </dl>
      )}
      {m && (
        <div className="prev-verdict__actions">
          <button className="prev-bouton" onClick={() => changer({ jour: m.i })}>Voir ce jour</button>
          <button className="prev-bouton prev-bouton--plein" onClick={() => changer({ onglet: 'carte', jour: m.i, station: m.station, face: null })}>Voir sur la carte</button>
        </div>
      )}
      {verdict.notes.length > 0 && (
        <ul className="prev-notes">
          {verdict.notes.map((n, k) => (
            <li key={k} className={`prev-note prev-note--${n.ton}`}>{n.texte}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
