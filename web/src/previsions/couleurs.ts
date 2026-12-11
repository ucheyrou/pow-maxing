import type { IdNiveau } from '../types/contrats';

/**
 * Couleurs des graphiques, validées avec le script du skill dataviz (fond blanc).
 *  - altitudes : une seule teinte, du clair (bas) au foncé (haut), rampe ordinale validée ;
 *  - modèles météo : quatre teintes catégorielles dans l'ordre fixe, plus une forme de marqueur pour chaque.
 * Un texte n'est jamais écrit dans ces couleurs : seul le trait ou la clé qui l'accompagne les porte.
 */
export const COULEUR_NIVEAU: Record<IdNiveau, string> = { bas: '#84b9f3', milieu: '#2370cd', haut: '#0e3d7e' };
export const ORDRE_NIVEAUX: IdNiveau[] = ['haut', 'milieu', 'bas'];

export const COULEURS_MODELES = ['#257de0', '#f47230', '#00b894', '#f2a600'];
export const FORMES_MODELES = ['rond', 'carre', 'losange', 'triangle'] as const;

export const ENCRE = '#10263b';
export const ENCRE_2 = '#46607a';
export const GRILLE = '#e6edf4';
export const AXE = '#d5dfe8';
