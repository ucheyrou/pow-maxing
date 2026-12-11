import { useEffect, useState } from 'react';
import { dateParis } from './carte/donneesCarte';
import { IcAlerte } from './carte/Icones';
import { CarteOnglet } from './carte/CarteOnglet';
import { useDonnees, type Donnees } from './donnees/chargement';
import { categorieBera, heure, ilYA, jourLong, jourParisDe } from './donnees/format';
import { changer, useEtat, type Onglet } from './etat';
import { MethodeOnglet } from './methode/MethodeOnglet';
import { PrevisionsOnglet } from './previsions/PrevisionsOnglet';
import { NiveauBera } from './ui/Commun';
import { Filet } from './ui/Filet';
import './App.css';

const ONGLETS: { id: Onglet; nom: string; suite?: string }[] = [
  { id: 'carte', nom: 'Carte' }, { id: 'previsions', nom: 'Prévisions' }, { id: 'methode', nom: 'Méthode', suite: ' et sources' },
];
/** Au-delà, une mise à jour au moins a été manquée (le plus long trou normal est de 9 h 15, la nuit). */
const VIEUX_MS = 10 * 3_600_000;

export function App() {
  const { onglet } = useEtat();
  const { donnees } = useDonnees();
  // La carte coûte cher à démarrer : une fois vue, elle reste en mémoire.
  const [carteVue, setCarteVue] = useState(onglet === 'carte');
  useEffect(() => { if (onglet === 'carte') setCarteVue(true); }, [onglet]);
  // Rafraîchit « il y a 25 min » et les bandeaux.
  const [, battre] = useState(0);
  useEffect(() => { const i = setInterval(() => battre((n) => n + 1), 60_000); return () => clearInterval(i); }, []);

  return (
    <div className="app">
      <header className="app__entete">
        <h1 className="app__marque">
          <svg viewBox="0 0 32 26" width="32" height="26" aria-hidden="true"><path d="M1 25 12 3l6.5 13L22 10l9 15z" fill="#fff" /><path d="M12 3l3.6 7.2-3 2.6-2.4-2-2.6 1z" fill="#84b3e6" /></svg>
          <span>Pow Maxing</span>
        </h1>
        <nav className="app__onglets" aria-label="Onglets">
          {ONGLETS.map((o) => (
            <button key={o.id} aria-current={o.id === onglet ? 'page' : undefined} onClick={() => changer({ onglet: o.id })}>{o.nom}{o.suite && <span className="app__long">{o.suite}</span>}</button>
          ))}
        </nav>
        {donnees && <Etat donnees={donnees} />}
      </header>
      {donnees && <Bandeaux donnees={donnees} />}
      <main className="app__corps">
        {!donnees ? <p className="app__attente">Chargement des conditions…</p> : (
          <>
            {(carteVue || onglet === 'carte') && <div className="app__onglet app__onglet--carte" hidden={onglet !== 'carte'}><Filet><CarteOnglet donnees={donnees} /></Filet></div>}
            {onglet === 'previsions' && <div className="app__onglet"><Filet><PrevisionsOnglet donnees={donnees} /></Filet></div>}
            {onglet === 'methode' && <div className="app__onglet"><Filet><MethodeOnglet donnees={donnees} /></Filet></div>}
          </>
        )}
      </main>
    </div>
  );
}

function Etat({ donnees }: { donnees: Donnees }) {
  const { bulletin, conditions, sources } = donnees;
  const jour = bulletin?.jours?.find((j) => j.date === dateParis());
  const fiable = bulletin?.etat === 'a_jour' && jour;
  // Sans bulletin à jour, on suppose au moins 3 : jamais un niveau plus rassurant.
  const niveau = fiable ? jour.niveau_max : Math.max(3, jour?.niveau_max ?? 3);
  const pannes = sources?.filter((s) => s.etat !== 'ok') ?? [];
  const mot = pannes.some((s) => s.etat === 'erreur') ? 'en panne' : pannes.length > 1 ? 'incomplètes' : 'incomplète';
  const alerte = sources === null ? 'État des sources inconnu' : pannes.length ? `${pannes.length} source${pannes.length > 1 ? 's' : ''} ${mot}` : null;
  const vieux = conditions ? Date.now() - Date.parse(conditions.genere_le) > VIEUX_MS : false;
  return (
    <div className="app__droite">
      <div className="app__risque">
        <NiveauBera niveau={niveau} />
        <span><b>Avalanche : {categorieBera(niveau).nom.toLowerCase()}</b><small>{fiable ? (jour.officiel ? "Aujourd'hui, officiel" : "Aujourd'hui, estimé") : 'Niveau supposé'}</small></span>
      </div>
      <div className={`app__maj${vieux ? ' app__maj--vieux' : ''}`}>
        <span>{conditions ? <span title={`À ${heure(conditions.genere_le)}`}>Mis à jour {ilYA(conditions.genere_le)}</span> : 'Conditions indisponibles'}</span>
        {alerte && <button className="app__panne" title={pannes.map((s) => s.nom).join(', ') || alerte} aria-label={alerte} onClick={() => changer({ onglet: 'methode' })}><IcAlerte taille={20} /><span>{alerte}</span></button>}
      </div>
    </div>
  );
}

function Bandeaux({ donnees }: { donnees: Donnees }) {
  const { bulletin, conditions, perimees, faces, acces, sansReseau } = donnees;
  return (
    <>
      {sansReseau && <p className="app__bandeau" role="status"><IcAlerte taille={18} />Pas de réseau{conditions && ` : données calculées ${ilYA(conditions.genere_le)}`}</p>}
      {conditions?.maquette && <p className="app__bandeau" role="status"><IcAlerte taille={18} />Données de démonstration, ne pas utiliser pour skier</p>}
      {bulletin?.etat !== 'a_jour' && <p className="app__bandeau app__bandeau--alerte" role="alert"><IcAlerte taille={18} />Bulletin avalanche non à jour : danger relevé par prudence</p>}
      {(!faces || !acces) && <p className="app__bandeau app__bandeau--alerte" role="alert"><IcAlerte taille={18} />{faces ? 'Itinéraires indisponibles' : 'Carte des faces indisponible'}</p>}
      {!conditions && <p className="app__bandeau app__bandeau--alerte" role="alert"><IcAlerte taille={18} />{perimees ? `Conditions trop anciennes (${jourLong(jourParisDe(perimees))} à ${heure(perimees)})` : 'Conditions de neige indisponibles'}</p>}
    </>
  );
}
