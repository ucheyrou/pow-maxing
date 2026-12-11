import { Component, type ReactNode } from 'react';

/** Si un onglet plante, les autres restent utilisables et l'utilisateur sait où trouver l'essentiel. */
export class Filet extends Component<{ children: ReactNode }, { erreur: boolean }> {
  state = { erreur: false };
  static getDerivedStateFromError() {
    return { erreur: true };
  }
  render() {
    if (!this.state.erreur) return this.props.children;
    return (
      <p className="app__attente" role="alert">
        <span>Cette page ne peut pas s'afficher. Rechargez-la, et en attendant fiez-vous au <a href="https://meteofrance.com/meteo-montagne/alpes-du-nord/risques-avalanche">bulletin avalanche de Météo-France</a>.</span>
      </p>
    );
  }
}
