import { useRef, type ReactNode } from 'react';
import type { Donnees } from '../donnees/chargement';
import { NiveauBera, PastilleDanger, ScoreNeige } from '../ui/Commun';
import { NEIGE, categorieDanger, couleurQualite, distance, duree, encreQualite, metres, motQualite, nomOrientation, nomStation, orientationDepuisDegres, temperature } from '../donnees/format';
import { changer } from '../etat';
import type { Face, JourFace, OptionAcces } from '../types/contrats';
import { Acces } from './Acces';
import { altitudes, bulletinFiable, dateParis, heureConseillee, instant, nomJour, texteFerme, vuesFaces, type Calendrier, type Instant, type OptionVue, type VueFace } from './donneesCarte';
import { IcAlerte, IcRetour } from './Icones';

interface Props {
  donnees: Donnees;
  v: VueFace;
  t: Instant;
  cal: Calendrier;
  options: OptionVue[] | null;
  indiceOption: number;
  choisirOption: (i: number) => void;
  dist: number | null;
  survolerDist: (d: number | null) => void;
  changerTemps: (j: number, h: number) => void;
  voirTrace: (o: OptionAcces) => void;
  fermer: () => void;
}
const COMPOSANTES: { cle: keyof JourFace['composantes']; nom: string; aide: string }[] = [
  { cle: 'fraicheur', nom: 'Fraîcheur', aide: 'neige tombée récemment' },
  { cle: 'conservation', nom: 'Conservation', aide: 'restée froide, à l\'abri du soleil' },
  { cle: 'vent', nom: 'Vent', aide: 'peu travaillée par le vent' },
  { cle: 'fond', nom: 'Fond', aide: 'épaisseur du manteau' },
  { cle: 'visibilite', nom: 'Visibilité', aide: 'temps clair' },
];

function Entete({ face, fermer }: { face: Face; fermer: () => void }) {
  return (
    <header className="fiche__tete">
      <button className="fiche__retour" onClick={fermer}><IcRetour /> Toutes les faces</button>
      <h2>{face.nom}</h2>
      <p className="fiche__ou">{nomStation(face.station)}, versant {nomOrientation(face.orientation)}, {altitudes(face)}. Pente {Math.round(face.pente_moy)}°, jusqu'à {Math.round(face.pente_max)}°.{face.glacier ? ' Terrain glaciaire.' : ''}</p>
      {face.zone_protegee && !face.interdite && <p className="fiche__protegee">Zone protégée : {face.zone_protegee}</p>}
    </header>
  );
}

/** Face où la loi interdit le hors-piste : on le dit, et rien d'autre. Ni note, ni horaire, ni chemin. */
function FicheInterdite({ donnees, v, fermer }: Props) {
  const zone = donnees.zones?.features.find((z) => z.properties.nom === v.face.interdite)?.properties;
  return (
    <article className="fiche">
      <Entete face={v.face} fermer={fermer} />
      <p className="cx-alerte cx-alerte--rouge"><IcAlerte /><span><b>Ski hors piste interdit : {v.face.interdite}.</b> Seuls les itinéraires antérieurs à la réserve, comme les pistes, y sont permis. Nous n'affichons donc ni note ni itinéraire.</span></p>
      {zone && <p className="fiche__resume"><a href={zone.source} target="_blank" rel="noopener noreferrer">Lire le texte officiel</a></p>}
    </article>
  );
}

export function Fiche(p: Props) {
  return p.v.statut === 'interdite' ? <FicheInterdite {...p} /> : <FicheFace {...p} />;
}

function FicheFace(p: Props) {
  const { donnees, v, t } = p;
  const { face, jour } = v;
  const refAcces = useRef<HTMLElement>(null);
  const fiable = bulletinFiable(donnees);
  const acces = p.options?.[p.indiceOption] ?? p.options?.[0];
  const heure = heureConseillee(donnees, v, t.jour, p.cal.heures.length);
  const situations = (donnees.bulletin?.situations ?? []).map((s) => s.libelle.toLowerCase());

  return (
    <article className="fiche">
      <Entete face={face} fermer={p.fermer} />

      <div className="verdict">
        <div>
          <span className="verdict__titre">Neige</span>
          {v.q === null ? <span className="verdict__inconnu">?</span> : <ScoreNeige q={v.q} taille="l" />}
          <span className="verdict__texte"><b>{v.q === null ? 'Inconnue' : motQualite(v.q)}</b>{v.n && <span>{NEIGE[v.n].nom}</span>}</span>
        </div>
        <div>
          <span className="verdict__titre">Danger</span>
          {v.d === null ? <span className="verdict__inconnu">?</span> : <PastilleDanger indice={v.d} taille="l" />}
          <span className="verdict__texte"><b>{v.d === null ? 'Inconnu' : categorieDanger(v.d).nom}</b>{v.d !== null && <span>{Math.round(v.d)} sur 100</span>}</span>
        </div>
      </div>

      {v.statut === 'inconnue' && <p className="cx-alerte"><IcAlerte /><span><b>Pas de conditions pour cette face à ce créneau.</b> Il nous manque la note de neige ou le danger.</span></p>}
      {v.statut === 'non_skiable' && <p className="cx-alerte"><IcAlerte /><span>Pas assez de neige pour skier cette face.</span></p>}
      {jour?.resume && <p className="fiche__resume">{jour.resume}</p>}

      {acces && (
        <button className="fiche__yaller" onClick={() => refAcces.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>
          <b>Y aller</b>
          <span>{acces.fermees.length ? texteFerme(acces.fermees[0]) : `${duree(acces.option.duree_min)}, ${distance(acces.option.distance_m)}, ${metres(acces.option.montee_a_pied_m)} à pied`}</span>
        </button>
      )}

      <Section titre="Quand y aller">
        {jour && v.statut !== 'non_skiable' && <p className="fiche__quand">{nomJour(t.date)}, {heure === null ? "toutes les heures se valent." : <>le mieux est vers <b>{heure} h</b>.</>}</p>}
        <Frises {...p} />
      </Section>

      {jour && (
        <Section titre="Pourquoi cette neige">
          <ul className="barres">
            {COMPOSANTES.map(({ cle, nom, aide }) => {
              const x = jour.composantes?.[cle];
              return x === undefined ? null : (
                <li key={cle} title={`${nom} : ${aide}`}>
                  <span>{nom}</span><span className="barres__fond"><i style={{ width: `${Math.min(100, Math.max(2, x))}%` }} /></span><span className="chiffre">{Math.round(x)}</span>
                </li>
              );
            })}
          </ul>
          <dl className="mesures">
            <Mesure nom="Neige fraîche en 24 h" val={cm(jour.fraiche_24h_cm)} />
            <Mesure nom="Neige fraîche en 72 h" val={cm(jour.fraiche_72h_cm)} />
            <Mesure nom="Épaisseur au sol" val={cm(jour.epaisseur_cm)} />
            <Mesure nom="Température" val={jour.t_min == null ? null : `${temperature(jour.t_min)} à ${temperature(jour.t_max)}`} />
            <Mesure nom="Vent" val={jour.vent_kmh == null ? null : `${Math.round(jour.vent_kmh)} km/h${jour.vent_dir == null ? '' : ` de ${nomOrientation(orientationDepuisDegres(jour.vent_dir))}`}`} />
            <Mesure nom="Rafales" val={jour.rafales_kmh == null ? null : `${Math.round(jour.rafales_kmh)} km/h`} />
            <Mesure nom="Soleil sur la face" val={jour.soleil_h == null ? null : `${String(Math.round(jour.soleil_h * 10) / 10).replace('.', ',')} h`} />
          </dl>
        </Section>
      )}

      {jour && (
        <Section titre="Pourquoi ce danger">
          <div className="officiel">
            <NiveauBera niveau={v.niveau ?? jour.niveau_bera} />
            <p>{!fiable
              ? <><b>Supposé</b> : risque {v.niveau} sur 5, par prudence, faute de bulletin d'avalanche à jour.</>
              : jour.bera_officiel
                ? <><b>Officiel</b> : risque {jour.niveau_bera} sur 5 pour cette face, d'après Météo-France.</>
                : <><b>Estimé</b> : risque {jour.niveau_bera} sur 5, calculé par notre modèle et non par Météo-France.</>}</p>
          </div>
          {fiable && jour.bera_officiel && situations.length > 0 && (
            <p>Météo-France signale : <b>{situations.join(', ')}</b>. <button className="cx-lien-bouton" onClick={() => changer({ onglet: 'methode' })}>Lire le bulletin</button></p>
          )}
          {v.limite !== null && (
            <p>Limite du jour sur cette face : <b>{v.limite > 0 ? `pas de pente de ${v.limite}° ou plus` : 'aucune pente raide'}</b> (méthode de réduction).{v.limite > 0 && face.pente_max >= v.limite && ` La face a des passages jusqu'à ${Math.round(face.pente_max)}°.`}</p>
          )}
          {/* Bulletin échu depuis le calcul : ce détail n'explique plus le danger affiché, relevé par prudence. */}
          {(fiable || !jour.bera_officiel) && jour.facteurs?.length > 0 && (
            <ul className="facteurs">
              {jour.facteurs.map((f, i) => (
                <li key={i} className={f.effet > 0 ? 'facteurs__plus' : f.effet < 0 ? 'facteurs__moins' : ''}>
                  <span className="chiffre">{f.effet > 0 ? '+' : f.effet < 0 ? '−' : ''}{Math.abs(Math.round(f.effet))}</span><span>{f.texte}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="liste__note">Les points s'ajoutent à un indice sur 100, estimé par notre modèle.{jour.confiance != null && ` Confiance dans cette prévision : ${Math.round(jour.confiance)} %.`}</p>
        </Section>
      )}

      <section className="fiche__section" ref={refAcces}>
        <h3>Y aller</h3>
        <Acces face={face} options={p.options} indice={p.indiceOption} choisir={p.choisirOption} releve={donnees.domaine?.releve_le ?? null} aujourdhui={t.date === dateParis()}
          dist={p.dist} survoler={p.survolerDist} voirTrace={p.voirTrace} />
      </section>
      <p className="fiche__rappel">Cette carte aide à choisir, elle ne remplace pas l'évaluation sur place. Détecteur, pelle, sonde, et jamais seul. Secours : 112.</p>
    </article>
  );
}

const cm = (x: number | null | undefined): string | null => (x == null ? null : `${Math.round(x)} cm`);
const Section = ({ titre, children }: { titre: string; children: ReactNode }) => <section className="fiche__section"><h3>{titre}</h3>{children}</section>;
const Mesure = ({ nom, val }: { nom: string; val: string | null }) => <div><dt>{nom}</dt><dd>{val ?? 'Inconnu'}</dd></div>;

function Frises({ donnees, v, t, cal, changerTemps }: Props) {
  if (!donnees.conditions?.faces?.[v.face.id]) return <p className="cx-vide">Pas de prévision pour cette face.</p>;
  const au = (j: number, h: number): VueFace => vuesFaces(donnees, instant(cal, j, h), cal.heures.length).find((x) => x.face.id === v.face.id) ?? v;
  const jours = cal.jours.map((date, j) => {
    const creneaux = cal.heures.map((_, h) => au(j, h));
    const q = creneaux.reduce<number | null>((m, x) => (x.q === null ? m : Math.max(m ?? 0, x.q)), null);
    const d = creneaux.reduce<number | null>((m, x) => (x.d === null ? m : Math.max(m ?? 0, x.d)), null);
    return { date, q, d };
  });
  return (
    <>
      <div className="frise frise--heures" role="group" aria-label={`Créneaux, ${nomJour(t.date)}`}>
        {cal.heures.map((h, i) => {
          const x = au(t.jour, i);
          return <CaseFrise key={h} titre={`${h} h`} q={x.q} d={x.d} active={i === t.heure} choisir={() => changerTemps(t.jour, i)} />;
        })}
      </div>
      <div className="frise frise--jours" role="group" aria-label="Les 7 jours">
        {jours.map((x, j) => <CaseFrise key={x.date} titre={nomJour(x.date).replace("Aujourd'hui", 'Auj.')} q={x.q} d={x.d} active={j === t.jour} choisir={() => changerTemps(j, t.heure)} />)}
      </div>
      <p className="liste__note">Pour chaque jour : la meilleure note de neige et le plus fort danger.</p>
    </>
  );
}
function CaseFrise({ titre, q, d, active, choisir }: { titre: string; q: number | null; d: number | null; active: boolean; choisir: () => void }) {
  return (
    <button className="frise__case" aria-pressed={active} onClick={choisir}>
      <span className="frise__titre">{titre}</span>
      {q === null
        ? <span className="frise__note frise__note--vide">?</span>
        : <span className="frise__note chiffre" style={{ background: couleurQualite(q), color: encreQualite(q) }}>{Math.round(q)}</span>}
      {d === null ? <span className="frise__vide">?</span> : <PastilleDanger indice={d} taille="s" />}
    </button>
  );
}
