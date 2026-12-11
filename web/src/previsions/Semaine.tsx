import type { ReactNode } from 'react';
import { changer } from '../etat';
import { metres, orientationDepuisDegres, temperature } from '../donnees/format';
import { NiveauBera, ScoreNeige } from '../ui/Commun';
import type { IdStation } from '../types/contrats';
import type { Modele } from './calculs';
import { cap, jourParties, motConfiance } from './calculs';
import { CIEL, FlecheVent, IconeCiel } from './Icones';
import { Origine } from './Origine';
import { Manque } from './Section';

const NIV_NEIGE = 'haut';
const NIV_TEMP = 'milieu';

export function Semaine({ modele, station, jour, meilleurJour }: { modele: Modele; station: IdStation; jour: number; meilleurJour: number | null }) {
  const ms = modele.meteoStation(station);
  const altNeige = modele.idNiveau(station, NIV_NEIGE)?.alt;
  const altTemp = modele.idNiveau(station, NIV_TEMP)?.alt;
  const ci = (i: number) => modele.meteoJour(station, i);

  if (!modele.jours.length) return <Manque>Aucun jour à afficher : les fichiers de prévision manquent.</Manque>;

  const colonnes = modele.jours.map((date, i) => {
    const mj = ci(i);
    const b = modele.bilan(station, i);
    const niv = modele.niveau(i);
    return { i, date, mj, b, niv };
  });

  type Cellule = (c: (typeof colonnes)[number]) => ReactNode;
  const vide = <span className="prev-nd" title="Donnée indisponible">—<span className="sr"> non disponible</span></span>;

  const cielC: Cellule = ({ mj }) => mj
    ? <span className="prev-cell-ciel"><IconeCiel ciel={mj.ciel} /><span className="prev-petit">{CIEL[mj.ciel] ?? mj.ciel}</span></span>
    : vide;

  const neigeC: Cellule = ({ mj }) => {
    const n = mj?.neige_cm?.[NIV_NEIGE];
    if (!n) return vide;
    return (
      <span className="prev-cell-pile">
        <span className="prev-gros chiffre">{n.med >= 0.5 ? `${Math.round(n.med)} cm` : '0 cm'}</span>
        <span className="prev-petit">{n.max >= 1 ? `de ${Math.round(n.min)} à ${Math.round(n.max)}` : 'pas de chute'}</span>
      </span>
    );
  };

  const tempC: Cellule = ({ mj }) => mj?.t_min?.[NIV_TEMP] === undefined ? vide : (
    <span className="prev-cell-pile">
      <span className="prev-gros chiffre">{temperature(mj.t_max[NIV_TEMP])}</span>
      <span className="prev-petit">mini {temperature(mj.t_min[NIV_TEMP])}</span>
    </span>
  );

  const ventC: Cellule = ({ mj }) => !mj ? vide : (
    <span className="prev-cell-pile">
      <span className="prev-gros chiffre">
        {Math.round(mj.vent_kmh)} km/h <FlecheVent dir={mj.vent_dir} />
        <span className="prev-petit"> {orientationDepuisDegres(mj.vent_dir)}</span>
      </span>
      <span className="prev-petit">rafales {Math.round(mj.rafales_kmh)}</span>
    </span>
  );

  const limiteC: Cellule = ({ mj }) => !mj ? vide : mj.limite_pluie_neige === null
    ? <span className="prev-petit" title="Aucune limite pluie-neige indiquée par la prévision">pas de pluie</span>
    : <span className="prev-gros chiffre">{metres(mj.limite_pluie_neige)}</span>;

  const bera: Cellule = ({ niv }) => !niv ? vide : (
    <span className="prev-cell-pile">
      <span className="prev-ligne-fine">
        <NiveauBera niveau={niv.niveau} taille="s" />
        {niv.suppose && <span className="prev-petit">ou plus</span>}
      </span>
      <Origine officiel={niv.officiel} suppose={niv.suppose} />
    </span>
  );

  const noteC: Cellule = ({ b }) => b.moyenne === null ? vide : (
    <span className="prev-cell-pile">
      <ScoreNeige q={b.moyenne} />
      {b.faces.length > 0 && <span className="prev-petit">au mieux {Math.round(Math.max(...b.faces.map((l) => l.note)))}</span>}
    </span>
  );

  const confC: Cellule = ({ mj }) => !mj ? vide : (
    <span className="prev-cell-pile" title={`Confiance ${Math.round(mj.confiance)} sur 100 : baisse avec l'échéance et le désaccord des modèles`}>
      <span className="prev-confiance"><span style={{ width: `${Math.max(4, Math.min(100, mj.confiance))}%` }} /></span>
      <span className="prev-petit">{motConfiance(mj.confiance)}, {Math.round(mj.confiance)} %</span>
    </span>
  );

  const lignes: { cle: string; libelle: string; cell: Cellule }[] = [
    { cle: 'ciel', libelle: 'Ciel', cell: cielC },
    { cle: 'neige', libelle: `Neige à ${altNeige ? metres(altNeige) : 'haute altitude'}`, cell: neigeC },
    { cle: 'temp', libelle: `Maxi à ${altTemp ? metres(altTemp) : 'mi-altitude'}`, cell: tempC },
    { cle: 'vent', libelle: 'Vent en altitude', cell: ventC },
    { cle: 'limite', libelle: 'Limite pluie-neige', cell: limiteC },
    { cle: 'bera', libelle: 'Risque d\'avalanche', cell: bera },
    { cle: 'note', libelle: 'Note de neige moyenne', cell: noteC },
    { cle: 'conf', libelle: 'Confiance', cell: confC },
  ];

  const choisir = (i: number) => changer({ jour: i });

  return (
    <>
      {!ms && <Manque>La météo de cette station est indisponible : seuls le risque d'avalanche et les notes de neige sont affichés.</Manque>}
      {/* Grand écran : tableau jour × critère */}
      <div className="prev-sem prev-sem--table">
        <table className="prev-sem__t">
          <caption className="sr">Prévisions sur 7 jours. Choisir un jour dans l'en-tête pour voir où aller.</caption>
          <thead>
            <tr className="prev-sem__etiquettes">
              <td />
              {colonnes.map((c) => (
                <td key={c.date} className={c.i === meilleurJour ? 'prev-best' : undefined}>
                  {c.i === meilleurJour && <span className="prev-etiquette-best">Meilleur jour</span>}
                </td>
              ))}
            </tr>
            <tr>
              <th scope="col" className="sr">Critère</th>
              {colonnes.map((c) => {
                const p = jourParties(c.date);
                return (
                  <th scope="col" key={c.date} className={`prev-sem__col ${c.i === jour ? 'prev-sel' : ''} ${c.i === meilleurJour ? 'prev-best' : ''}`} aria-sort="none">
                    <button className="prev-sem__jour" aria-pressed={c.i === jour} onClick={() => choisir(c.i)}>
                      <span className="prev-sem__nom">{c.i === 0 ? "Aujourd'hui" : c.i === 1 ? 'Demain' : cap(p.semaine)}</span>
                      <span className="prev-sem__date chiffre">{c.i < 2 ? `${cap(p.semaine)} ${p.numero}` : p.numero}</span>
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {lignes.map((l) => (
              <tr key={l.cle}>
                <th scope="row" className="prev-sem__ligne">{l.libelle}</th>
                {colonnes.map((c) => (
                  <td key={c.date} className={`${c.i === jour ? 'prev-sel' : ''} ${c.i === meilleurJour ? 'prev-best' : ''}`} onClick={() => choisir(c.i)}>
                    {l.cell(c)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Téléphone : un bloc par jour */}
      <ul className="prev-sem prev-sem--liste">
        {colonnes.map((c) => {
          const p = jourParties(c.date);
          return (
            <li key={c.date}>
              <button className={`prev-sj ${c.i === jour ? 'prev-sel' : ''} ${c.i === meilleurJour ? 'prev-best' : ''}`} aria-pressed={c.i === jour} onClick={() => choisir(c.i)}>
                <span className="prev-sj__tete">
                  <span className="prev-sj__nom">{c.i === 0 ? "Aujourd'hui" : c.i === 1 ? 'Demain' : `${cap(p.semaine)} ${p.numero}`}</span>
                  {c.i === meilleurJour && <span className="prev-etiquette-best">Meilleur jour</span>}
                  <span className="prev-sj__ciel">{cielC(c)}</span>
                </span>
                <span className="prev-sj__grille">
                  {lignes.filter((l) => l.cle !== 'ciel').map((l) => (
                    <span key={l.cle} className="prev-sj__champ">
                      <span className="prev-sj__lib">{l.libelle}</span>
                      <span>{l.cell(c)}</span>
                    </span>
                  ))}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      <p className="prev-pied">
        Fourchette de neige : écart entre les modèles météo. Risque d'avalanche, de 1 à 5 : officiel pour les jours publiés par Météo-France, estimé par notre modèle au-delà.
      </p>
    </>
  );
}
