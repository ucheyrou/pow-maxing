import { DEGRADE_QUALITE, categorieDanger } from '../donnees/format';
import type { Couches, Fond } from './moteur';
import { IcCouches, IcFermer } from './Icones';

const FONDS: { id: Fond; nom: string }[] = [
  { id: 'hiver', nom: 'Hiver' }, { id: 'hiver-simule', nom: 'Hiver simulé' }, { id: 'photo', nom: 'Photo aérienne' }, { id: 'plan', nom: 'Plan IGN' },
];
const COUCHES: { id: keyof Couches; nom: string; aide: string }[] = [
  { id: 'faces', nom: 'Faces', aide: 'Neige et danger, face par face' },
  { id: 'neige', nom: 'Neige partout', aide: 'Estimation pour tout le domaine' },
  { id: 'danger', nom: 'Danger partout', aide: 'Estimation selon la pente et le versant' },
  { id: 'pentes', nom: 'Pentes de plus de 30°', aide: 'IGN' },
  { id: 'rando', nom: 'Ski de randonnée', aide: 'Itinéraires IGN' },
  { id: 'pistes', nom: 'Pistes et remontées', aide: 'Pointillé gris : remontée fermée' },
];

export function Commandes(p: {
  ouvert: boolean; ouvrir: (oui: boolean) => void; fond: Fond; changerFond: (f: Fond) => void;
  couches: Couches; basculer: (c: keyof Couches) => void; relief: boolean; changerRelief: (oui: boolean) => void; surcoucheAbsente: boolean;
}) {
  return (
    <>
      <div className="outils">
        <button className="outils__bouton" aria-label="Couches" aria-expanded={p.ouvert} aria-controls="panneau-couches" onClick={() => p.ouvrir(!p.ouvert)}><IcCouches /><span>Couches</span></button>
        <button className="outils__bouton" aria-label={p.relief ? 'Passer en 2D' : 'Passer en relief'} onClick={() => p.changerRelief(!p.relief)}><b className="chiffre">{p.relief ? '2D' : '3D'}</b></button>
      </div>
      {p.ouvert && (
        <div className="couches" id="panneau-couches">
          <div className="couches__tete"><h2>Fond et couches</h2><button aria-label="Fermer" onClick={() => p.ouvrir(false)}><IcFermer /></button></div>
          <div className="couches__fonds" role="radiogroup" aria-label="Fond de carte">
            {FONDS.map((f) => <button key={f.id} role="radio" aria-checked={p.fond === f.id} onClick={() => p.changerFond(f.id)}>{f.nom}</button>)}
          </div>
          <ul>
            {COUCHES.map((c) => (
              <li key={c.id}><label>
                <input type="checkbox" checked={p.couches[c.id]} onChange={() => p.basculer(c.id)} />
                <span><b>{c.nom}</b><span>{c.aide}</span></span>
              </label></li>
            ))}
          </ul>
          {p.surcoucheAbsente && <p className="couches__panne">Cette couche n'est pas disponible pour ce créneau : il manque des données.</p>}
          <div className="couches__legende"><Legende /></div>
        </div>
      )}
    </>
  );
}

export function Legende() {
  return (
    <dl className="legende">
      <div><dt>Couleur : neige</dt><dd><span className="legende__rampe" aria-hidden="true" style={{ background: DEGRADE_QUALITE }} /><span>mauvaise à excellente</span></dd></div>
      <div><dt>Bordure : danger</dt><dd><span className="legende__dangers" aria-hidden="true">{[10, 30, 50, 70, 90].map((d) => { const c = categorieDanger(d); return <i key={d} className="chiffre" style={{ background: c.couleur, color: c.encre }}>{c.rang}</i>; })}</span><span>faible à très fort</span></dd></div>
    </dl>
  );
}
