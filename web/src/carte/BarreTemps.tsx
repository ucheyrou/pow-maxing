import type { Ciel } from '../types/contrats';
import { couleurQualite, encreQualite } from '../donnees/format';
import { nomCiel, nomJour, type Calendrier, type Instant } from './donneesCarte';
import { IcCiel, IcDroite, IcGauche } from './Icones';

export interface ResumeJour { date: string; ciel: Ciel | null; note: number | null }

/** Choix du jour puis de l'heure : recolore la carte, la liste et la rose d'un coup. */
export function BarreTemps({ cal, t, resumes, changer }: { cal: Calendrier; t: Instant; resumes: ResumeJour[]; changer: (j: number, h: number) => void }) {
  return (
    <div className="temps" role="group" aria-label="Jour et heure">
      <div className="temps__pas">
        <button aria-label="Jour précédent" disabled={t.jour === 0} onClick={() => changer(t.jour - 1, t.heure)}><IcGauche /></button>
        <span>{nomJour(t.date)}</span>
        <button aria-label="Jour suivant" disabled={t.jour >= cal.jours.length - 1} onClick={() => changer(t.jour + 1, t.heure)}><IcDroite /></button>
      </div>
      <div className="temps__jours">
        {cal.jours.map((date, j) => {
          const r = resumes[j];
          return (
            <button key={date} aria-pressed={j === t.jour} onClick={() => changer(j, t.heure)}
              title={[nomJour(date), r?.ciel && nomCiel(r.ciel), r?.note != null ? `meilleure face notée ${Math.round(r.note)}` : 'pas de note de neige'].filter(Boolean).join(', ')}>
              <span className="temps__nom">{nomJour(date)}</span>
              <span className="temps__resume">
                {r?.ciel && <IcCiel ciel={r.ciel} taille={18} />}
                {r?.note != null ? <span className="temps__note chiffre" style={{ background: couleurQualite(r.note), color: encreQualite(r.note) }}>{Math.round(r.note)}</span> : <span className="temps__note temps__note--rien" aria-hidden="true">–</span>}
              </span>
            </button>
          );
        })}
      </div>
      <div className="temps__heures">
        {cal.heures.map((h, i) => <button key={h} className="chiffre" aria-pressed={i === t.heure} onClick={() => changer(t.jour, i)}>{h} h</button>)}
      </div>
    </div>
  );
}
