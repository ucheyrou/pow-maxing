export function Limites() {
  return (
    <div className="meth-limites">
      <ul className="meth-liste meth-liste--gros">
        <li><strong>C'est un modèle, pas une observation.</strong> La neige de chaque face est calculée à partir de prévisions et d'une simulation. Personne n'est allé la mesurer ce matin.</li>
        <li><strong>Les itinéraires sont calculés, pas vérifiés.</strong> Chaque tracé porte la mention « tracé calculé, non vérifié sur le terrain ». Les remontées et pistes ouvertes viennent des relevés des stations, qui peuvent avoir du retard.</li>
        <li><strong>Au-delà du bulletin, le danger est estimé.</strong> Seuls les jours couverts par Météo-France sont officiels. Les autres sont notre estimation, de moins en moins fiable chaque jour, et repérés comme tels.</li>
        <li><strong>Plus c'est loin, moins c'est fiable.</strong> Après une semaine, la neige annoncée est une tendance, avec sa fourchette. Après quinze jours, ce n'est plus une prévision.</li>
        <li><strong>La structure fine du manteau neigeux est inconnue.</strong> Couche fragile enfouie, plaque locale, corniche, neige transportée par le vent sur une seule pente : aucun modèle ne les voit toutes.</li>
        <li><strong>Le terrain est numérique.</strong> Pentes et orientations viennent d'un modèle d'altitude : un passage plus raide, un couloir étroit ou une barre peuvent ne pas y apparaître. Une face notée douce peut aussi cacher des poches raides : les tracés les contournent, restez-y.</li>
        <li><strong>Le fond « Hiver simulé » n'est pas une photo d'hiver.</strong> C'est la photo aérienne de l'IGN, prise l'été, repeinte : un lendemain de chute de neige par beau temps, avec de la neige fraîche partout au-dessus de 1 200 m, jusque sur les rochers et la cime des arbres, sauf sur les pentes de plus de 54° environ (davantage dans les couloirs, moins sur les éperons), sur les bosses que le vent balaie et, plus bas, sur les versants au soleil ; arbres repérés un à un sur la photo, avec la neige dans les clairières, les chemins et les couloirs des remontées ; routes des villages déneigées ; ombres des crêtes et des arbres sous un soleil de janvier. Rochers, couloirs et chemins sont ceux de la photo, mais l'enneigement est celui d'un lendemain de chute imaginé, jamais celui du jour. Comparé à une vraie photo d'hiver de Val Thorens, il place bien les barres rocheuses ; les plaques soufflées, elles, changent d'un hiver à l'autre.</li>
        <li><strong>Aucune face n'est exempte de danger.</strong> Le site montre toutes les faces, même les plus dangereuses : le choix se fait sur place, avec le bulletin et ses propres observations.</li>
      </ul>
      <div className="meth-secours">
        <h3 className="meth-h3">Équipement et secours</h3>
        <p>Hors piste, on porte un détecteur de victimes d'avalanche (DVA), une pelle et une sonde, on sait s'en servir, et on ne part pas seul.</p>
        <p>
          En cas d'accident en montagne : <a className="meth-urgence" href="tel:112">112</a>.
        </p>
      </div>
    </div>
  );
}
