/** Officiel (Météo-France) ou estimé (notre modèle) : toujours dit en toutes lettres, jamais par la couleur seule. */
export function Origine({ officiel, suppose = false }: { officiel: boolean; suppose?: boolean }) {
  if (suppose) {
    return <span className="prev-origine prev-origine--suppose" title="Bulletin absent ou périmé : on suppose au moins le niveau 3">Supposé</span>;
  }
  return officiel
    ? <span className="prev-origine prev-origine--officiel" title="Publié par Météo-France">Officiel</span>
    : <span className="prev-origine prev-origine--estime" title="Estimé par notre modèle, pas encore publié par Météo-France">Estimé</span>;
}
