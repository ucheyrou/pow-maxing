import { TYPES_NEIGE } from '../types/contrats';
import { NEIGE, categorieDanger, couleurQualite, encreQualite } from '../donnees/format';
import { PastilleDanger, PuceNeige } from '../ui/Commun';

const QUALITES: { de: number; a: number; mot: string; mid: number }[] = [
  { de: 80, a: 100, mot: 'Excellente', mid: 90 },
  { de: 65, a: 79, mot: 'Très bonne', mid: 72 },
  { de: 50, a: 64, mot: 'Bonne', mid: 57 },
  { de: 35, a: 49, mot: 'Moyenne', mid: 42 },
  { de: 20, a: 34, mot: 'Médiocre', mid: 27 },
  { de: 0, a: 19, mot: 'Mauvaise', mid: 10 },
];
const DANGERS = [
  { de: 0, a: 19, mid: 10 }, { de: 20, a: 39, mid: 30 }, { de: 40, a: 59, mid: 50 }, { de: 60, a: 79, mid: 70 }, { de: 80, a: 100, mid: 90 },
];

export function Calcul() {
  return (
    <div className="meth-calcul">
      <p className="meth-chapo">
        Pour chaque face, le site calcule deux indices, de 0 à 100, toujours affichés séparément : la <strong>qualité de la neige</strong> (est-ce que ce sera bon à skier ?) donne la couleur de la face, le <strong>danger</strong> (est-ce que la pente peut partir ?) celle de sa bordure. Le <strong>classement</strong> suit la neige ; à note égale, la face la moins dangereuse passe devant. Les faces à l'accès engagé, fermé ou introuvable viennent après les autres. Aucune face n'est écartée pour son danger : il est affiché, à vous d'en juger sur place. La <strong>note d'une station</strong> est la moyenne de ses faces, au prorata de leur surface.
      </p>

      <div className="meth-deux">
        <section aria-labelledby="meth-q">
          <h3 id="meth-q" className="meth-h3">La qualité de la neige</h3>
          <p>Le modèle rejoue heure par heure la neige de surface de chaque face : neige tombée et tassée, soleil reçu selon l'orientation, la pente et les crêtes en face, température, vent, fonte et regel de la nuit. La hauteur totale vient de la simulation officielle du manteau de Météo-France.</p>
          <ul className="meth-pastilles">
            {QUALITES.map((q) => (
              <li key={q.mot}>
                <span className="meth-sw chiffre" style={{ background: couleurQualite(q.mid), color: encreQualite(q.mid) }}>{q.de} à {q.a}</span>
                <span>{q.mot}</span>
              </li>
            ))}
          </ul>
          <p className="meth-petit">Sous 30 cm de neige au sol, une face est déclarée « trop peu de neige ». La visibilité (jour blanc, vent violent) retire jusqu'à 15 points.</p>
          <h4 className="meth-h4">Les types de neige</h4>
          <dl className="meth-types">
            {TYPES_NEIGE.map((t) => (
              <div key={t}><dt><PuceNeige type={t} /></dt><dd>{NEIGE[t].phrase}</dd></div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="meth-d">
          <h3 id="meth-d" className="meth-h3">Le danger d'avalanche</h3>
          <p>On part du niveau du bulletin de Météo-France pour cette altitude, ce versant et ce moment de la journée, croisé avec la raideur de la face (la pente de ses 10 % les plus raides). C'est la méthode de réduction, celle des skieurs de randonnée. Quelques points distinguent ensuite les faces entre elles : neige accumulée sous le vent, neige récente, vieille poudre enfouie quand le bulletin signale une couche fragile, réchauffement de l'après-midi, pièges du terrain (barres, goulets), glacier. Chacun est écrit en clair dans le détail de la face.</p>
          <ul className="meth-pastilles">
            {DANGERS.map((d) => {
              const c = categorieDanger(d.mid);
              return <li key={d.mid}><PastilleDanger indice={d.mid} taille="s" /><span><strong>{c.nom}</strong>, indice {d.de} à {d.a}</span></li>;
            })}
          </ul>
          <p className="meth-petit">Le losange du bulletin (niveaux 1 à 5) et l'indice de la face (0 à 100) sont deux choses : le premier est officiel et vaut pour tout le massif, le second est notre estimation pour une face précise.</p>
          <h4 className="meth-h4">Garde-fous, toujours appliqués en dernier</h4>
          <ul className="meth-liste">
            <li>Le danger passe à « fort » au moins dès 40° par risque 2, dès 35° par risque 3, dès 30° par risque 4, et partout par risque 5. C'est la méthode de réduction élémentaire, appliquée dans les versants du bulletin.</li>
            <li>Chaque itinéraire signale ce qu'il a de dangereux : une pente au-dessus de la limite du jour, une face dangereuse qu'il traverse ou, dès le risque 3, sous laquelle il passe. Quand aucun accès simple n'existe, le site en propose un plus long, plus raide ou plus à pied, annoncé « engagé ».</li>
            <li>Dans la réserve naturelle du Plan de Tuéda, le ski hors piste est interdit, sauf à l'arête de Bois Marin : les autres faces n'ont ni note ni itinéraire.</li>
            <li>Bulletin absent ou périmé : on suppose au moins le niveau 3, et le danger affiché monte d'autant.</li>
            <li>Au-delà de la date du bulletin, le niveau est estimé à partir des chutes, du vent et de la douceur prévus, et marqué « estimé ».</li>
          </ul>
          <p className="meth-petit">Même faible, le danger n'est jamais nul : seul l'examen sur place compte.</p>
        </section>
      </div>

      <section className="meth-calcul" aria-labelledby="meth-p">
        <h3 id="meth-p" className="meth-h3">Les prévisions, de la semaine à la fin de l'hiver</h3>
        <ul className="meth-liste">
          <li><strong>Les quinze jours passés</strong> sont recalculés avec la météo qu'il a fait et l'épaisseur de neige de chaque jour.</li>
          <li><strong>Les sept premiers jours</strong>, aujourd'hui compris, sont la prévision détaillée, face par face.</li>
          <li><strong>Jusqu'au quinzième jour</strong>, c'est une tendance : le modèle de neige rejoue un par un des dizaines de scénarios, ceux des modèles européen et américain. Le site affiche leur moyenne, ce qu'en voient huit sur dix, et combien annoncent une vraie chute (10 cm ou plus dans la journée).</li>
          <li><strong>Plus loin</strong>, aucun jour n'est prévisible. Le site part de la neige habituelle, celle des trente derniers hivers simulée par Météo-France, et regarde deux indices : la prévision saisonnière européenne, comparée à sa propre normale, et les hivers où le Pacifique était dans le même état que cette année. Il ne dit « plutôt plus » ou « plutôt moins » que si l'un des deux est net et que l'autre ne le contredit pas.</li>
        </ul>
      </section>
    </div>
  );
}
