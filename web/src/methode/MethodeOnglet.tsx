import type { ReactNode } from 'react';
import type { Donnees } from '../donnees/chargement';
import { useEtat } from '../etat';
import { BulletinBloc } from './Bulletin';
import { Calcul } from './Calcul';
import { Limites } from './Limites';
import { Sources } from './Sources';
import './methode.css';

function Bloc({ id, titre, children }: { id: string; titre: string; children: ReactNode }) {
  return (
    <section id={`meth-${id}`} className="meth-section" aria-labelledby={`meth-${id}-t`}>
      <h2 id={`meth-${id}-t`} className="meth-h2">{titre}</h2>
      {children}
    </section>
  );
}

const PARTIES = [
  { id: 'bulletin', titre: 'Bulletin avalanche' },
  { id: 'calcul', titre: 'Comment c\'est calculé' },
  { id: 'limites', titre: 'Ce que ce site ne sait pas' },
  { id: 'sources', titre: 'Sources' },
];

export function MethodeOnglet({ donnees }: { donnees: Donnees }) {
  const etat = useEtat();
  return (
    <main className="meth">
      <div className="meth-page">
        <header className="meth-entete">
          <h1 className="meth-h1">Méthode et sources</h1>
          <p className="meth-intro">D'où viennent les chiffres, comment ils sont calculés, et ce qu'il ne faut pas leur demander.</p>
          <nav className="meth-nav" aria-label="Parties de la page">
            {PARTIES.map((p) => (
              <button key={p.id} className="meth-chip" onClick={() => document.getElementById(`meth-${p.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>{p.titre}</button>
            ))}
          </nav>
        </header>
        {donnees.conditions?.maquette && (
          <p className="meth-alerte" role="note">Données de démonstration : les chiffres du bulletin et des sources ci-dessous sont des exemples.</p>
        )}
        <Bloc id="bulletin" titre="Bulletin avalanche"><BulletinBloc donnees={donnees} jourInitial={etat.jour} /></Bloc>
        <Bloc id="calcul" titre="Comment c'est calculé"><Calcul /></Bloc>
        <Bloc id="limites" titre="Ce que ce site ne sait pas"><Limites /></Bloc>
        <Bloc id="sources" titre="Sources"><Sources donnees={donnees} /></Bloc>
      </div>
    </main>
  );
}
