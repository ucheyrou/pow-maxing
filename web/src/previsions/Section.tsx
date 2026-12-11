import type { ReactNode } from 'react';

export function Section({ id, titre, intro, actions, children }: { id: string; titre: string; intro?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="prev-section" aria-labelledby={`${id}-t`}>
      <header className="prev-section__tete">
        <div className="prev-section__titres">
          <h2 id={`${id}-t`} className="prev-h2">{titre}</h2>
          {intro && <p className="prev-intro">{intro}</p>}
        </div>
        {actions && <div className="prev-section__actions">{actions}</div>}
      </header>
      {children}
    </section>
  );
}

/** Message franc quand une donnée manque : on le dit, on n'invente rien. */
export function Manque({ children }: { children: ReactNode }) {
  return <p className="prev-manque" role="note">{children}</p>;
}
