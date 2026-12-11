import { useEffect, useMemo, useRef } from 'react';
import type { Donnees } from '../donnees/chargement';
import { changer, useEtat } from '../etat';
import { STATIONS, aStation, heure, ilYA, nomStation } from '../donnees/format';
import type { IdStation } from '../types/contrats';
import { cap, construireModele, jourComplet, jourParties, meilleurJour } from './calculs';
import { calculerVerdict } from './calculVerdict';
import { Comparer } from './Comparer';
import { FriseNeige } from './Frise';
import { Heures72 } from './Heures72';
import { NeigeAVenir } from './NeigeAVenir';
import { OuAller } from './OuAller';
import { Section } from './Section';
import { Semaine } from './Semaine';
import { TendanceHiver } from './Tendance';
import { VerdictBloc } from './Verdict';
import './previsions.css';

function Avertissements({ donnees }: { donnees: Donnees }) {
  const a: { ton: 'alerte' | 'info'; texte: string }[] = [];
  if (donnees.conditions?.maquette) a.push({ ton: 'alerte', texte: 'Données de démonstration : ces chiffres ne sont pas de vraies prévisions et ne doivent pas servir à décider.' });
  if (!donnees.conditions) a.push({ ton: 'alerte', texte: 'Notes de neige et danger par face indisponibles.' });
  if (!donnees.faces) a.push({ ton: 'alerte', texte: 'Carte des faces indisponible : impossible de noter la neige.' });
  if (!donnees.acces) a.push({ ton: 'alerte', texte: 'Itinéraires indisponibles : le classement ne sait pas quelles faces sont accessibles.' });
  if (!donnees.meteo) a.push({ ton: 'alerte', texte: 'Prévisions météo indisponibles : seuls les notes de neige et le risque d\'avalanche sont affichés.' });
  if (!donnees.bulletin) a.push({ ton: 'alerte', texte: 'Bulletin avalanche indisponible : le danger est supposé au moins de niveau 3 (marqué).' });
  else if (donnees.bulletin.etat !== 'a_jour') a.push({ ton: 'alerte', texte: `Bulletin avalanche ${donnees.bulletin.etat === 'perime' ? 'périmé' : 'absent'} : le danger est supposé au moins de niveau 3 (marqué).` });
  (donnees.sources ?? []).filter((s) => s.etat !== 'ok').forEach((s) => a.push({ ton: s.etat === 'erreur' ? 'alerte' : 'info', texte: `Source ${s.etat === 'erreur' ? 'en panne' : 'dégradée'} : ${s.nom} (${s.role.toLowerCase()}).${s.detail ? ` ${cap(s.detail)}` : ''}` }));
  if (!a.length) return null;
  return <ul className="prev-avertissements">{a.map((x, k) => <li key={k} className={`prev-note prev-note--${x.ton}`}>{x.texte}</li>)}</ul>;
}

function ChoixStation({ station }: { station: IdStation }) {
  const ref = useRef<HTMLDivElement | null>(null);
  // Sur un téléphone, la liste défile : la station choisie doit rester visible.
  useEffect(() => {
    const el = ref.current;
    const choisie = el?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (el && choisie) el.scrollLeft = choisie.offsetLeft - (el.clientWidth - choisie.offsetWidth) / 2;
  }, [station]);
  return (
    <div className="prev-choix" role="group" aria-label="Station" ref={ref}>
      {STATIONS.map((s) => (
        <button key={s.id} className="prev-chip" aria-pressed={s.id === station} onClick={() => changer({ station: s.id })}>{s.nom}</button>
      ))}
    </div>
  );
}

export function PrevisionsOnglet({ donnees }: { donnees: Donnees }) {
  const etat = useEtat();
  const modele = useMemo(() => construireModele(donnees), [donnees]);
  const verdict = useMemo(() => calculerVerdict(modele), [modele]);
  const nJ = modele.jours.length;
  const jour = Math.max(0, Math.min(etat.jour, Math.max(0, nJ - 1)));

  const stationAuto: IdStation =
    verdict.meilleur?.station ?? STATIONS.find((s) => modele.meteoStation(s.id))?.id ?? STATIONS[0].id;
  const station: IdStation = etat.station !== 'toutes' ? etat.station : stationAuto;

  // Meilleur jour pour la station choisie, parmi les jours encore à venir.
  const meilleur = useMemo(() => meilleurJour(modele, [station], verdict.ref), [modele, station, verdict]);

  const genere = donnees.conditions?.genere_le ?? donnees.meteo?.genere_le ?? null;
  const prochaine = donnees.conditions?.prochaine_maj ?? null;

  const choixStation = <ChoixStation station={station} />;
  const choixJour = (
    <div className="prev-choix" role="group" aria-label="Jour">
      {modele.jours.map((d, i) => {
        const p = jourParties(d);
        return (
          <button key={d} className="prev-chip prev-chip--jour" aria-pressed={i === jour} onClick={() => changer({ jour: i })}>
            {i === 0 ? 'Auj.' : i === 1 ? 'Dem.' : `${cap(p.semaine)} ${p.numero}`}
          </button>
        );
      })}
    </div>
  );

  return (
    <main className="prev">
      <div className="prev-page">
        <header className="prev-entete">
          <h1 className="prev-h1">Prévisions</h1>
          {genere && (
            <p className="prev-petit">
              Calculées à {heure(genere)} ({ilYA(genere)}){prochaine ? `, prochaine mise à jour à ${heure(prochaine)}` : ''}.
            </p>
          )}
        </header>
        <Avertissements donnees={donnees} />

        <Section
          id="prev-frise"
          titre={`La neige ${aStation(station)}, jour par jour`}
          intro="15 jours passés, 15 jours à venir. Choisissez un jour pour le détail."
          actions={choixStation}
        >
          <FriseNeige frise={donnees.frise} station={station} />
        </Section>

        <VerdictBloc verdict={verdict} modele={modele} />

        <Section id="prev-comparer" titre="La meilleure station" intro="La neige de chaque station dans son ensemble : la note moyenne de toutes ses faces, jour par jour.">
          <Comparer modele={modele} station={station} jour={jour} />
        </Section>

        <Section
          id="prev-semaine"
          titre={`La semaine ${aStation(station)}`}
          intro="Cliquez sur un jour pour voir où aller ce jour-là."
          actions={choixStation}
        >
          <Semaine modele={modele} station={station} jour={jour} meilleurJour={meilleur?.i ?? null} />
        </Section>

        <Section
          id="prev-ou"
          titre={`Où aller ${modele.jours[jour] ? jourComplet(modele.jours[jour]) : ''}`}
          intro="Les trois faces de chaque station où la neige sera la meilleure. Celles où l'on sait aller passent en premier."
          actions={choixJour}
        >
          <OuAller modele={modele} jour={jour} />
        </Section>

        <Section
          id="prev-neige"
          titre={`Neige à venir, ${nomStation(station)}`}
          intro="Combien tombera-t-il, et les modèles sont-ils d'accord ?"
          actions={choixStation}
        >
          <NeigeAVenir modele={modele} station={station} jour={jour} />
        </Section>

        <Section id="prev-72" titre={`Les 72 prochaines heures, ${nomStation(station)}`} intro="Quatre graphiques sur le même axe horaire. Survolez ou parcourez avec les flèches pour lire les valeurs.">
          <Heures72 modele={modele} station={station} />
        </Section>

        <Section
          id="prev-tendance"
          titre="Plus loin, la tendance de l'hiver"
          intro="Au-delà de quinze jours, personne ne peut annoncer un jour de neige. Voici de quel côté penche la suite, et ce qui joue."
        >
          <TendanceHiver tendance={donnees.tendance} />
        </Section>
      </div>
    </main>
  );
}
