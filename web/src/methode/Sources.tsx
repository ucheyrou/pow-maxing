import type { Donnees } from '../donnees/chargement';
import { heure, ilYA, jourLong } from '../donnees/format';
import type { EtatSource } from '../types/contrats';

const ETAT: Record<EtatSource['etat'], string> = { ok: 'À jour', degrade: 'Dégradée', erreur: 'En panne' };
const SYMBOLE: Record<EtatSource['etat'], string> = { ok: '●', degrade: '▲', erreur: '■' };

const MISES_A_JOUR: { h: string; quoi: string; pourquoi: string }[] = [
  { h: '05 h 45', quoi: 'Simulation du manteau, premier modèle de la nuit', pourquoi: 'La simulation officielle du manteau est publiée vers 4 h 30, et le modèle AROME vient de tourner sur la nuit.' },
  { h: '07 h 45', quoi: 'Postes de mesure de neige, bulletins du matin', pourquoi: 'Avant l\'ouverture des remontées, pour savoir ce qui est réellement tombé et mesuré.' },
  { h: '09 h 30', quoi: 'Remontées et pistes ouvertes', pourquoi: 'Les stations publient leur ouverture réelle à ce moment.' },
  { h: '12 h 30', quoi: 'Réchauffement constaté, nouvel AROME', pourquoi: 'Pour corriger la prévision de l\'après-midi avec ce qui s\'est passé le matin.' },
  { h: '16 h 45', quoi: 'Nouveau bulletin avalanche', pourquoi: 'Météo-France le publie vers 16 h : le lendemain devient officiel.' },
  { h: '20 h 30', quoi: 'Dernières prévisions de la journée', pourquoi: 'Pour préparer le lendemain avec les dernières données.' },
];

/** Une date sans heure (simulation S2M) s'affiche sans heure, au lieu d'un « 01 h 00 » inventé par le fuseau. */
const date = (iso: string | null) => (!iso ? 'inconnue' : iso.length <= 10 ? jourLong(iso) : `${jourLong(iso.slice(0, 10))}, ${heure(iso)}`);

export function Sources({ donnees }: { donnees: Donnees }) {
  const s = donnees.sources;
  const genere = donnees.conditions?.genere_le ?? donnees.meteo?.genere_le ?? null;
  const prochaine = donnees.conditions?.prochaine_maj ?? null;
  return (
    <div className="meth-sources">
      {s ? (
        <div className="meth-defile">
          <table className="meth-table meth-table--sources">
            <caption className="sr">Sources de données, rôle, état et date de la dernière donnée</caption>
            <thead><tr><th scope="col">Source</th><th scope="col">Rôle</th><th scope="col">État</th><th scope="col">Donnée du</th><th scope="col">Récupérée</th></tr></thead>
            <tbody>
              {s.map((x) => (
                <tr key={x.id}>
                  <th scope="row" data-label="Source">{x.url ? <a className="meth-lien" href={x.url} target="_blank" rel="noreferrer">{x.nom}</a> : x.nom}</th>
                  <td data-label="Rôle">{x.role}</td>
                  <td data-label="État">
                    <span className={`meth-etat meth-etat--${x.etat}`}><span aria-hidden="true">{SYMBOLE[x.etat]}</span> {ETAT[x.etat]}</span>
                    {x.detail && <span className="meth-petit meth-detail"> {x.detail}</span>}
                  </td>
                  <td data-label="Donnée du">{date(x.date_donnee)}{x.date_donnee && <span className="meth-petit"> ({ilYA(x.date_donnee)})</span>}</td>
                  <td data-label="Récupérée">{x.recupere_le ? ilYA(x.recupere_le) : 'jamais'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="meth-manque" role="note">L'état des sources n'a pas pu être chargé (fichier sources.json absent). On ne peut donc pas dire si les données sont fraîches.</p>
      )}
      <p className="meth-petit">
        {genere ? `Dernier calcul : ${date(genere)}.` : 'Date du dernier calcul inconnue.'}{prochaine ? ` Prochain calcul prévu : ${date(prochaine)}.` : ''}
      </p>

      <h3 className="meth-h3">Six mises à jour par jour</h3>
      <div className="meth-defile">
        <table className="meth-table meth-table--maj">
          <thead><tr><th scope="col">Heure</th><th scope="col">Ce qui est mis à jour</th><th scope="col">Pourquoi à ce moment</th></tr></thead>
          <tbody>
            {MISES_A_JOUR.map((m) => (
              <tr key={m.h}>
                <th scope="row" data-label="Heure" className="chiffre">{m.h}</th>
                <td data-label="Mise à jour">{m.quoi}</td>
                <td data-label="Pourquoi">{m.pourquoi}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="meth-petit">Heures de Paris, à quelques minutes près.</p>

      <h3 className="meth-h3">Crédits</h3>
      <p>
        Neige, avalanches et météo : Météo-France (Licence Ouverte), <a className="meth-lien" href="https://open-meteo.com" target="_blank" rel="noreferrer">Open-Meteo</a> (CC BY 4.0), NOAA et le site des 3 Vallées.
        Carte : <a className="meth-lien" href="https://geoservices.ign.fr" target="_blank" rel="noreferrer">IGN</a> (Licence Ouverte), <a className="meth-lien" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> et <a className="meth-lien" href="https://openskimap.org" target="_blank" rel="noreferrer">OpenSkiMap</a> (ODbL), <a className="meth-lien" href="https://mapterhorn.com" target="_blank" rel="noreferrer">Mapterhorn</a>. Le fond « Hiver simulé » est calculé dans votre navigateur à partir de la photo aérienne et des forêts de l'IGN, et du relief Mapterhorn. Les bâtiments en relief, les routes et les chemins viennent de la BD TOPO de l'IGN, les pistes et les remontées d'OpenSkiMap.
        Itinéraires de randonnée : <a className="meth-lien" href="https://www.camptocamp.org" target="_blank" rel="noreferrer">Camptocamp</a> (CC BY-SA).
      </p>
      <p className="meth-petit">Site personnel et gratuit, sans publicité ni mesure d'audience. Hébergeur : GitHub, Inc., 88 Colin P. Kelly Jr. Street, San Francisco, CA 94107, États-Unis.</p>
    </div>
  );
}
