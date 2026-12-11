import type { Ciel } from '../types/contrats';

export const CIEL: Record<Ciel, string> = {
  soleil: 'Soleil', voile: 'Voilé', variable: 'Variable', couvert: 'Couvert',
  neige: 'Neige', neige_forte: 'Neige forte', pluie: 'Pluie', orage: 'Orage',
};

const NUAGE = 'M7.5 15.5h9a3.5 3.5 0 0 0 .4-6.98A5 5 0 0 0 7.3 7.6 4 4 0 0 0 7.5 15.5z';
const RAYONS = [0, 45, 90, 135, 180, 225, 270, 315];

function Soleil({ cx, cy, r, rayons = 5.4, fin = 7.4 }: { cx: number; cy: number; r: number; rayons?: number; fin?: number }) {
  return (
    <>
      <circle cx={cx} cy={cy} r={r} />
      {RAYONS.map((a) => {
        const x = Math.sin((a * Math.PI) / 180);
        const y = -Math.cos((a * Math.PI) / 180);
        return <line key={a} x1={cx + x * rayons} y1={cy + y * rayons} x2={cx + x * fin} y2={cy + y * fin} />;
      })}
    </>
  );
}

/** Pictogramme du ciel : traits fins, la couleur vient du texte, le mot est toujours à côté. */
export function IconeCiel({ ciel, taille = 26 }: { ciel: Ciel | null | undefined; taille?: number }) {
  return (
    <svg className="prev-icone" viewBox="0 0 24 24" width={taille} height={taille} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ciel === 'soleil' && <Soleil cx={12} cy={12} r={3.8} />}
      {ciel === 'voile' && (
        <>
          <Soleil cx={12} cy={10} r={3.3} rayons={4.8} fin={6.6} />
          <line x1="4" y1="19" x2="20" y2="19" />
          <line x1="7" y1="15.8" x2="17" y2="15.8" opacity="0.7" />
        </>
      )}
      {ciel === 'variable' && (
        <>
          <circle cx="9" cy="8.5" r="2.8" />
          <line x1="9" y1="2.6" x2="9" y2="3.8" /><line x1="3.1" y1="8.5" x2="4.3" y2="8.5" />
          <line x1="4.8" y1="4.3" x2="5.7" y2="5.2" /><line x1="13.2" y1="4.3" x2="12.3" y2="5.2" />
          <path d="M8 20h9.2a3.3 3.3 0 0 0 .4-6.6A4.8 4.8 0 0 0 8.4 12.6 3.700 3.700 0 0 0 8 20z" />
        </>
      )}
      {ciel === 'couvert' && <path d={NUAGE} transform="translate(0 2)" />}
      {(ciel === 'neige' || ciel === 'neige_forte') && (
        <>
          <path d={NUAGE} transform="translate(0 -2.500)" />
          <circle cx="8.500" cy="18.500" r="0.700" fill="currentColor" />
          <circle cx="12" cy="20.500" r="0.700" fill="currentColor" />
          <circle cx="15.500" cy="18.500" r="0.700" fill="currentColor" />
          {ciel === 'neige_forte' && (
            <>
              <circle cx="10.200" cy="22" r="0.700" fill="currentColor" />
              <circle cx="13.800" cy="22" r="0.700" fill="currentColor" />
              <circle cx="12" cy="17" r="0.700" fill="currentColor" />
            </>
          )}
        </>
      )}
      {ciel === 'pluie' && (
        <>
          <path d={NUAGE} transform="translate(0 -2.500)" />
          <line x1="9" y1="17.500" x2="8" y2="20.500" /><line x1="12.500" y1="17.500" x2="11.500" y2="20.500" /><line x1="16" y1="17.500" x2="15" y2="20.500" />
        </>
      )}
      {ciel === 'orage' && (
        <>
          <path d={NUAGE} transform="translate(0 -2.500)" />
          <path d="M12.800 14.500 10.500 18.500h3l-1.800 3.500" />
        </>
      )}
      {!ciel && <line x1="7" y1="12" x2="17" y2="12" opacity="0.5" />}
    </svg>
  );
}

/** Flèche de vent : pointe dans le sens où le vent souffle (dir = d'où il vient). */
export function FlecheVent({ dir, taille = 14 }: { dir: number; taille?: number }) {
  return (
    <svg className="prev-fleche" viewBox="0 0 16 16" width={taille} height={taille} aria-hidden="true" style={{ transform: `rotate(${dir + 180}deg)` }}>
      <path d="M8 1.500 12.500 13 8 10.500 3.500 13z" fill="currentColor" />
    </svg>
  );
}
