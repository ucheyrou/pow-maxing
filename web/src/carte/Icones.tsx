import type { ReactNode } from 'react';
import type { Ciel } from '../types/contrats';

/** Icônes maison, trait de 1,75 px sur une grille de 24. */
function Trace({ children, taille = 22 }: { children: ReactNode; taille?: number }) {
  return (
    <svg className="icone" viewBox="0 0 24 24" width={taille} height={taille} fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}
type P = { taille?: number };
export const IcCouches = (p: P) => <Trace {...p}><path d="M12 3.5 21 8.5l-9 5-9-5z" /><path d="m4.5 12.7 7.5 4.2 7.5-4.2M4.5 16.6l7.5 4.2 7.5-4.2" /></Trace>;
export const IcFermer = (p: P) => <Trace {...p}><path d="m6 6 12 12M18 6 6 18" /></Trace>;
export const IcRetour = (p: P) => <Trace {...p}><path d="M15 5 8 12l7 7" /></Trace>;
export const IcChevron = (p: P) => <Trace {...p}><path d="m6 9 6 6 6-6" /></Trace>;
export const IcGauche = (p: P) => <Trace {...p}><path d="m14.5 6-6 6 6 6" /></Trace>;
export const IcDroite = (p: P) => <Trace {...p}><path d="m9.5 6 6 6-6 6" /></Trace>;
export const IcAlerte = (p: P) => <Trace {...p}><path d="M12 3.8 21.5 20h-19z" /><path d="M12 10v4.5M12 17.3v.1" /></Trace>;
export const IcTelecharger = (p: P) => <Trace {...p}><path d="M12 4v11M7.5 11 12 15.5 16.5 11M4.5 19.5h15" /></Trace>;
export const IcLien = (p: P) => <Trace {...p}><path d="M13.5 4.5h6v6M19.5 4.5 11 13M17 14v5.5H4.5V7H10" /></Trace>;
export const IcRemontee = (p: P) => <Trace {...p}><path d="M3 6.5 21 3.5M12 5v5M6.5 10h11v7.5a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2zM6.5 14.5h11" /></Trace>;
export const IcViser = (p: P) => <Trace {...p}><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" /></Trace>;

const NUAGE = 'M7.2 16.5a3.7 3.7 0 0 1-.2-7.4 5 5 0 0 1 9.5-.7 4 4 0 0 1 .6 8z';
const SOLEIL = 'M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4';
export function IcCiel({ ciel, taille = 22 }: { ciel: Ciel; taille?: number }) {
  switch (ciel) {
    case 'soleil': return <Trace taille={taille}><circle cx="12" cy="12" r="4" /><path d={SOLEIL} /></Trace>;
    case 'voile': return <Trace taille={taille}><circle cx="12" cy="9.5" r="3.6" /><path d="M12 2.2v1.2M4.7 9.5h1.2M18.1 9.5h1.2M6.8 4.3l.9.9M17.2 4.3l-.9.9M4 16.5h16M7 20h10" /></Trace>;
    case 'variable': return <Trace taille={taille}><path d="M8.5 3v1.4M3 8.5h1.4M4.6 4.6l1 1M12.4 4.6l-1 1" /><path d="M5.8 10.4A3.3 3.3 0 0 1 11.6 7" /><path d="M9 19.5a3.2 3.2 0 0 1-.1-6.4 4.4 4.4 0 0 1 8.3-.6 3.5 3.5 0 0 1 .6 7z" /></Trace>;
    case 'neige': return <Trace taille={taille}><path d={NUAGE} /><path d="M8.5 20v.1M12 21.5v.1M15.5 20v.1" strokeWidth="2.6" /></Trace>;
    case 'neige_forte': return <Trace taille={taille}><path d={NUAGE} /><path d="M7.5 19.3v.1M12 19.3v.1M16.5 19.3v.1M9.7 22v.1M14.3 22v.1" strokeWidth="2.6" /></Trace>;
    case 'pluie': return <Trace taille={taille}><path d={NUAGE} /><path d="m8.5 19-1 2.5M12.5 19l-1 2.5M16.5 19l-1 2.5" /></Trace>;
    case 'orage': return <Trace taille={taille}><path d={NUAGE} /><path d="m12.5 17.5-2 3h3l-1.5 2.5" /></Trace>;
    default: return <Trace taille={taille}><path d={NUAGE} transform="translate(0 1.5)" /></Trace>;
  }
}
