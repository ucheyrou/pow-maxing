import { useMemo, useState } from 'react';
import type { Donnees } from '../donnees/chargement';
import { Boussole, PastilleDanger, ScoreNeige } from '../ui/Commun';
import { NEIGE, STATIONS, categorieDanger, jourParis, metres, motQualite, nomStation, temperature } from '../donnees/format';
import type { IdStation } from '../types/contrats';
import { altitudes, bulletinFiable, calendrier, dateParis, heureConseillee, moyennesStations, nomCiel, nomJour, obstacleAcces, optionsAcces, rangAcces, tempsAuCreneau, type Classement, type Instant, type VueFace } from './donneesCarte';
import { IcChevron, IcCiel } from './Icones';
import { Rose } from './Rose';
import { duree } from '../donnees/format';

interface Props {
  donnees: Donnees;
  station: IdStation | 'toutes';
  t: Instant;
  vues: VueFace[];
  classement: Classement;
  survolee: string | null;
  choisirStation: (s: IdStation | 'toutes') => void;
  choisirFace: (id: string) => void;
  survoler: (id: string | null) => void;
}
const VISIBLES = 8;

export function Liste(p: Props) {
  const { donnees, station, t, classement } = p;
  const [tout, setTout] = useState(false);
  const { meilleures } = classement;
  const montrees = tout ? meilleures : meilleures.slice(0, VISIBLES);

  return (
    <div className="liste">
      <header className="liste__tete">
        <label className="liste__station">
          <span className="sr">Station</span>
          <select value={station} onChange={(e) => p.choisirStation(e.target.value as IdStation | 'toutes')}>
            <option value="toutes">Les 3 Vallées</option>
            {STATIONS.map((s) => <option key={s.id} value={s.id}>{s.nom}</option>)}
          </select>
          <IcChevron taille={24} />
        </label>
        <EtatStation donnees={donnees} station={station} t={t} />
      </header>

      <MeilleureStation vues={p.vues} station={station} choisir={p.choisirStation} />

      <section className="liste__bloc" aria-labelledby="titre-meilleures">
        <div className="liste__titre">
          <div>
            <h2 id="titre-meilleures">Meilleures faces</h2>
            <p className="liste__sous">{nomJour(t.date)} à {t.h} h, la meilleure neige d'abord</p>
            <p className="liste__sous">Estimations, à vérifier sur place</p>
          </div>
          {meilleures.length > 0 && <div className="liste__colonnes" aria-hidden="true"><span>Neige</span><span>Danger</span></div>}
        </div>
        {meilleures.length > 0
          ? <ol>{montrees.map((v, i) => (
            <LigneFace key={v.face.id} v={v} rang={i + 1} avecStation={station === 'toutes'} survolee={p.survolee === v.face.id} choisir={p.choisirFace} survoler={p.survoler}
              detail={i === 0 ? detailPremiere(donnees, v, p.vues, t.jour) : null} />
          ))}</ol>
          : <p className="cx-vide">{messageVide(donnees, classement)}</p>}
        {meilleures.length > VISIBLES && (
          <button className="cx-lien-bouton" onClick={() => setTout(!tout)}>{tout ? 'Réduire la liste' : `Voir les ${meilleures.length - VISIBLES} autres faces`}</button>
        )}
        {meilleures.some((v) => rangAcces(v) === 0) && meilleures.some((v) => rangAcces(v) > 0) && (
          <p className="liste__note">En fin de liste : les faces à l'accès engagé, fermé ou introuvable.</p>
        )}
        {classement.nonSkiables > 0 && meilleures.length > 0 && (
          <p className="liste__note">{classement.nonSkiables === 1 ? "1 autre face n'a pas assez de neige." : `${classement.nonSkiables} autres faces n'ont pas assez de neige.`}</p>
        )}
        {classement.inconnues > 0 && meilleures.length > 0 && (
          <p className="liste__note">{classement.inconnues === 1 ? '1 face sans données' : `${classement.inconnues} faces sans données`} à ce créneau : non {classement.inconnues === 1 ? 'classée' : 'classées'}.</p>
        )}
        {classement.interdites.length > 0 && (
          <p className="liste__note">{classement.interdites.length === 1 ? "1 face n'est pas classée" : `${classement.interdites.length} faces ne sont pas classées`} : le ski hors piste y est interdit ({[...new Set(classement.interdites.map((v) => v.face.interdite))].join(', ')}).</p>
        )}
      </section>

      <section className="liste__bloc" aria-labelledby="titre-rose">
        <h2 id="titre-rose">Rose des neiges</h2>
        <p className="liste__sous">Quelle neige, à quelle altitude, dans quel versant</p>
        <Rose grille={donnees.grille} station={station} t={t} fiable={bulletinFiable(donnees)} />
      </section>
    </div>
  );
}

function messageVide(d: Donnees, c: Classement): string {
  if (!d.faces) return 'La liste des faces ne se charge pas. Rechargez la page dans quelques minutes.';
  if (!d.conditions) return 'Les conditions de neige ne sont pas disponibles : impossible de classer les faces.';
  if (c.nonSkiables > 0) return "Il n'y a pas assez de neige hors piste.";
  return 'Pas de conditions de neige à ce créneau.';
}

/** Où la neige est la meilleure dans l'ensemble : la moyenne de toutes les faces de chaque station. */
function MeilleureStation({ vues, station, choisir }: { vues: VueFace[]; station: IdStation | 'toutes'; choisir: (s: IdStation | 'toutes') => void }) {
  const moyennes = useMemo(() => moyennesStations(vues), [vues]);
  if (moyennes.length < 2) return null;
  // Deux stations que l'affichage ne départage pas sont à égalité.
  const premieres = moyennes.filter((m) => Math.round(m.q) === Math.round(moyennes[0].q));
  return (
    <section className="liste__bloc liste__bloc--stations" aria-labelledby="titre-stations">
      <h2 id="titre-stations">{premieres.length > 1 ? 'Meilleures stations' : 'Meilleure station'} : {premieres.map((m) => nomStation(m.station)).join(' et ')}</h2>
      <p className="liste__sous">Note de neige moyenne, toutes faces confondues</p>
      <div className="moyennes">
        {moyennes.map((m) => (
          <button key={m.station} className="moyenne" aria-pressed={m.station === station} onClick={() => choisir(m.station === station ? 'toutes' : m.station)}>
            <ScoreNeige q={m.q} />
            <span>{nomStation(m.station)}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

function detailPremiere(d: Donnees, v: VueFace, vues: VueFace[], jour: number): string | null {
  const heure = heureConseillee(d, v, jour, calendrier(d).heures.length);
  const acces = optionsAcces(d, v.face.id, vues)?.[0];
  const bouts = [
    heure !== null ? `Le mieux à ${heure} h` : null,
    acces && !v.ferme ? `${duree(acces.option.duree_min)} pour y aller` : null,
    acces && !v.ferme ? (acces.option.montee_a_pied_m > 0 ? `dont ${metres(acces.option.montee_a_pied_m)} de montée à pied` : 'sans montée à pied') : null,
  ].filter(Boolean);
  const phrase = bouts.join(', ');
  return phrase ? `${phrase[0].toUpperCase()}${phrase.slice(1)}` : null;
}

function LigneFace({ v, rang, avecStation, survolee, detail, choisir, survoler }: {
  v: VueFace; rang: number; avecStation: boolean; survolee: boolean; detail: string | null;
  choisir: (id: string) => void; survoler: (id: string | null) => void;
}) {
  const { face } = v;
  const obstacle = obstacleAcces(v);
  return (
    <li className={`face${survolee ? ' face--survol' : ''}${rang === 1 ? ' face--premiere' : ''}`}>
      <button className="face__bouton" onClick={() => choisir(face.id)} onMouseEnter={() => survoler(face.id)} onMouseLeave={() => survoler(null)} onFocus={() => survoler(face.id)} onBlur={() => survoler(null)}>
        <span className="face__rang chiffre">{rang}</span>
        <span className="face__texte">
          <span className="face__nom">{face.nom}</span>
          <span className="face__infos">{avecStation ? `${nomStation(face.station)}, ` : ''}{altitudes(face)}</span>
          <span className="face__infos face__neige"><Boussole orientation={face.orientation} taille={18} /> {v.n ? NEIGE[v.n].nom : 'Neige inconnue'}</span>
          {obstacle && <span className="face__detail face__detail--ferme">{obstacle}</span>}
          {detail && <span className="face__detail">{detail}</span>}
        </span>
        <span className="face__mesures">
          {v.q === null ? <span className="face__inconnu">?</span> : <ScoreNeige q={v.q} />}
          {v.d === null ? <span className="face__inconnu">?</span> : <PastilleDanger indice={v.d} />}
        </span>
        <span className="sr">{v.q !== null ? `neige ${motQualite(v.q).toLowerCase()}` : ''} {v.d !== null ? `danger ${categorieDanger(v.d).nom.toLowerCase()}` : ''}</span>
      </button>
    </li>
  );
}

/** Pour quel jour valent les ouvertures annoncées : le lendemain d'un relevé de fin de journée, sinon le jour même. */
function jourAnnonce(releve: string | null): string {
  if (!releve) return '';
  const d = new Date(releve);
  const soir = Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Paris', hour: '2-digit', hourCycle: 'h23' }).format(d)) >= 15;
  const jour = dateParis(new Date(d.getTime() + (soir ? 86_400_000 : 0)));
  return jour === jourParis() ? " aujourd'hui" : jour === jourParis(1) ? ' demain' : ` ${nomJour(jour).toLowerCase()}`;
}

function EtatStation({ donnees, station, t }: { donnees: Donnees; station: IdStation | 'toutes'; t: Instant }) {
  const ids = station === 'toutes' ? STATIONS.map((s) => s.id) : [station];
  const etats = ids.map((id) => donnees.domaine?.stations?.[id]).filter((s) => s != null);
  const ouvertes = etats.reduce((s, e) => s + (e.remontees?.ouvertes ?? 0), 0);
  const total = etats.reduce((s, e) => s + (e.remontees?.total ?? 0), 0);
  const prevues = etats.reduce((s, e) => s + (e.remontees?.prevues ?? 0), 0);
  // Le soir, les stations annoncent le lendemain : « 0 ouverte » ferait croire que tout est fermé.
  const annonce = prevues > ouvertes;
  const quand = jourAnnonce(donnees.domaine?.releve_le ?? null);
  const plage = (vals: number[]) => (vals.length === 0 ? null : Math.min(...vals) === Math.max(...vals) ? `${vals[0]} cm` : `${Math.min(...vals)} à ${Math.max(...vals)} cm`);
  const bas = plage(etats.map((e) => e.neige_bas?.cm).filter((x) => x != null));
  const haut = plage(etats.map((e) => e.neige_haut?.cm).filter((x) => x != null));
  const temps = tempsAuCreneau(donnees, station === 'toutes' ? 'meribel' : station, t);
  return (
    <dl className="etat">
      <div><dt>{annonce ? 'Remontées' : 'Remontées ouvertes'}</dt><dd>{total > 0 ? <><b className="chiffre">{annonce ? prevues : ouvertes}</b> {annonce ? `prévues${quand} ` : ''}sur {total}</> : 'Inconnu'}</dd></div>
      <div><dt>Neige en bas, en haut</dt><dd>{bas || haut ? <><b className="chiffre">{bas ?? '?'}</b>, <b className="chiffre">{haut ?? '?'}</b></> : 'Inconnu'}</dd></div>
      <div className="etat__temps">
        <dt>{nomJour(t.date)}{temps?.precis === false ? '' : ` à ${t.h} h`}{station === 'toutes' ? ', à Méribel' : ''}</dt>
        <dd>{temps ? <><IcCiel ciel={temps.ciel} /> {nomCiel(temps.ciel)}{temps.t !== null && `, ${temperature(temps.t)}`}{temps.t !== null && temps.alt !== null && ` à ${metres(temps.alt)}`}{temps.vent !== null && `, vent ${Math.round(temps.vent)} km/h`}</> : 'Météo indisponible'}</dd>
      </div>
    </dl>
  );
}
