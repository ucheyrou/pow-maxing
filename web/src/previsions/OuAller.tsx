import { changer } from '../etat';
import { STATIONS, nomStation } from '../donnees/format';
import { Boussole, PastilleDanger, PuceNeige, ScoreNeige } from '../ui/Commun';
import { metres } from '../donnees/format';
import type { LigneFace, Modele } from './calculs';
import { Origine } from './Origine';
import { Manque } from './Section';

function LigneFaceItem({ l, jour }: { l: LigneFace; jour: number }) {
  const { face, jf } = l;
  return (
    <li className="prev-face">
      <div className="prev-face__haut">
        {face.orientation ? <Boussole orientation={face.orientation} /> : null}
        <div className="prev-face__id">
          <span className="prev-face__nom">{face.nom}</span>
          {(face.alt !== null || face.pente !== null) && (
            <span className="prev-petit">
              {face.alt !== null && metres(face.alt)}{face.alt !== null && face.pente !== null && ', '}{face.pente !== null && `pente ${Math.round(face.pente)}°`}
            </span>
          )}
        </div>
        <span className="prev-face__note"><ScoreNeige q={l.note} /></span>
      </div>
      <div className="prev-face__bas">
        {l.type ? <PuceNeige type={l.type} /> : <span className="prev-petit">type de neige inconnu</span>}
        {l.d !== null ? <PastilleDanger indice={l.d} taille="s" avecNom /> : <span className="prev-petit">danger inconnu</span>}
        <span className="prev-petit">
          bulletin {jf.niveau_bera} sur 5 <Origine officiel={jf.bera_officiel} />
        </span>
        {l.heureConseillee !== null && <span className="prev-petit">meilleure heure vers {l.heureConseillee} h</span>}
        {l.obstacle && <span className="prev-petit prev-ferme">{l.obstacle}</span>}
      </div>
      <button className="prev-lien" onClick={() => changer({ onglet: 'carte', jour, station: face.station, face: face.id })}>
        Voir sur la carte<span className="sr"> : {face.nom}</span>
      </button>
    </li>
  );
}

export function OuAller({ modele, jour }: { modele: Modele; jour: number }) {
  if (!modele.jours.length || STATIONS.every((s) => modele.bilan(s.id, jour).total === 0)) {
    return <Manque>Les conditions de neige manquent pour ce jour.</Manque>;
  }
  const bilans = STATIONS.map((s) => modele.bilan(s.id, jour)).sort((a, b) => (b.moyenne ?? -1) - (a.moyenne ?? -1));
  return (
    <div className="prev-ou">
      {bilans.map((b) => {
        const top = b.faces.slice(0, 3);
        return (
          <section key={b.station} className="prev-ou__station" aria-labelledby={`prev-ou-${b.station}`}>
            <div className="prev-ou__tete">
              <h3 id={`prev-ou-${b.station}`} className="prev-h3">{nomStation(b.station)}</h3>
              {b.moyenne !== null && <span className="prev-petit prev-ou__moyenne">neige moyenne <ScoreNeige q={b.moyenne} taille="s" /></span>}
            </div>
            {top.length === 0 ? (
              <p className="prev-aucune-face">{b.total === 0 ? 'Pas de calcul pour cette station ce jour-là.' : 'Pas assez de neige hors piste ce jour-là.'}</p>
            ) : (
              <ol className="prev-faces">
                {top.map((l) => <LigneFaceItem key={l.face.id} l={l} jour={jour} />)}
              </ol>
            )}
            {b.nbManquantes > 0 && (
              <p className="prev-petit">{b.nbManquantes} {b.nbManquantes > 1 ? 'faces' : 'face'} de la station sans prévision dans les données.</p>
            )}
          </section>
        );
      })}
    </div>
  );
}
