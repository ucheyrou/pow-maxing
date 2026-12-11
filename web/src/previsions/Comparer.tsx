import { changer } from '../etat';
import { DEGRADE_QUALITE, STATIONS, couleurQualite, encreQualite, motQualite, nomStation } from '../donnees/format';
import type { IdStation } from '../types/contrats';
import type { Modele } from './calculs';
import { cap, jourParties } from './calculs';
import { Manque } from './Section';

/** La neige de chaque station dans son ensemble, jour par jour. */
export function Comparer({ modele, station, jour }: { modele: Modele; station: IdStation; jour: number }) {
  if (!modele.jours.length) return <Manque>Rien à comparer : aucun fichier de prévision n'est disponible.</Manque>;
  const cases = STATIONS.map((s) => modele.jours.map((_, i) => {
    const { moyenne } = modele.bilan(s.id, i);
    return { moyenne, neige: modele.meteoJour(s.id, i)?.neige_cm?.haut?.med ?? null };
  }));
  const aucune = cases.every((l) => l.every((c) => c.moyenne === null));
  const sommets = modele.jours.map((_, i) => modele.stats(i).meilleure?.moyenne ?? null);

  return (
    <>
      {aucune && <Manque>Les notes de neige sont indisponibles : seules les chutes prévues sont affichées.</Manque>}
      <div className="prev-comp">
        <table className="prev-comp__t">
          <caption className="sr">Note de neige moyenne et neige prévue en altitude, par station et par jour.</caption>
          <thead>
            <tr>
              <td />
              {modele.jours.map((d, i) => {
                const p = jourParties(d);
                return (
                  <th scope="col" key={d} className={i === jour ? 'prev-sel' : undefined}>
                    <button className="prev-comp__jour" aria-pressed={i === jour} onClick={() => changer({ jour: i })}>
                      <span>{i === 0 ? 'Auj.' : i === 1 ? 'Dem.' : cap(p.semaine)}</span>
                      <span className="chiffre">{p.numero}</span>
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {STATIONS.map((s, si) => (
              <tr key={s.id}>
                <th scope="row" className={s.id === station ? 'prev-sel' : undefined}>
                  <button className="prev-comp__station" aria-pressed={s.id === station} onClick={() => changer({ station: s.id })}>{nomStation(s.id)}</button>
                </th>
                {cases[si].map((c, i) => {
                  const snow = c.neige !== null ? `${Math.round(c.neige)} cm` : '';
                  // L'arrondi affiché fait foi : deux stations à la même note sont premières ensemble.
                  const premiere = c.moyenne !== null && sommets[i] !== null && Math.round(c.moyenne) === Math.round(sommets[i]);
                  const label = `${nomStation(s.id)}, jour ${i + 1} : ${c.moyenne !== null ? `note moyenne ${Math.round(c.moyenne)}, ${motQualite(c.moyenne).toLowerCase()}${premiere ? ', la meilleure station du jour' : ''}` : 'pas de calcul'}${snow ? `, ${snow} de neige prévus` : ''}`;
                  return (
                    <td key={i} className={i === jour ? 'prev-sel' : undefined}>
                      <button
                        className={`prev-comp__case ${c.moyenne !== null ? '' : 'prev-comp__case--vide'} ${premiere ? 'prev-comp__case--best' : ''}`}
                        style={c.moyenne !== null ? { background: couleurQualite(c.moyenne), color: encreQualite(c.moyenne) } : undefined}
                        aria-label={label}
                        title={label}
                        onClick={() => changer({ jour: i, station: s.id })}
                      >
                        <span className="prev-comp__note chiffre">{c.moyenne !== null ? Math.round(c.moyenne) : '–'}</span>
                        <span className="prev-comp__neige">{c.neige !== null ? (c.neige >= 0.5 ? `${Math.round(c.neige)} cm` : '0 cm') : ''}</span>
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="prev-comp__legende">
        <ul>
          <li><span className="prev-petit">Neige mauvaise</span><span className="prev-comp__degrade" style={{ background: DEGRADE_QUALITE }} aria-hidden="true" /><span className="prev-petit">excellente</span></li>
          <li><span className="prev-comp__sw prev-comp__sw--best" /><span className="prev-petit">meilleure station du jour</span></li>
        </ul>
        <span className="prev-petit">Sous la note : neige prévue en altitude (valeur médiane).</span>
      </div>
    </>
  );
}
