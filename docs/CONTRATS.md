# Contrats entre modules

Les sorties lues par le site sont typées dans `web/src/types/contrats.ts`. Ce document décrit ce qui circule **à l'intérieur du pipeline** : points d'entrée et fichiers de `donnees/cache/`.

## Points d'entrée

| Commande | Fonction | Propriétaire | Écrit |
|---|---|---|---|
| `python -m powmax.terrain` | `powmax.terrain.construire()` | cartographe | `data/statique/` faces, remontees, pistes, reperes, zones, terrain |
| `python -m powmax.itineraires` | `powmax.itineraires.construire()` | guide | `data/statique/acces.json` |
| `python -m powmax.sources` | `powmax.sources.collecter()` | collecteur | `donnees/cache/*.json`, `data/direct/domaine.json`, `data/direct/sources.json` |
| `python -m powmax.modele` | `powmax.modele.calculer()` | nivologue | `data/direct/` conditions, grille, meteo, bulletin |

`powmax.maj` (coordinateur) enchaîne sources → modèle → validation → publication. Le modèle écrit dans un dossier d'essai (`donnees/cache/.essai-…`) ; ses fichiers ne remplacent ceux de `data/direct/` que si la validation passe. Sinon, une ligne `calcul` en erreur s'ajoute à `sources.json`, et la collecte suivante l'efface.

Toute écriture JSON se fait dans un fichier temporaire puis par renommage : le site ne doit jamais lire un fichier à moitié écrit.

## Identifiants

`id` d'une remontée ou d'une piste = les **10 premiers caractères du `feature_id`** OpenSkiMap. Cartographe, guide et collecteur l'utilisent tous : c'est ce qui permet de rapprocher l'état « ouvert » d'une remontée et son tracé.

## donnees/cache/meteo.json

```jsonc
{
  "recupere_le": "2026-12-10T12:30:00+01:00",
  "temps": ["2026-11-10T00:00", …],      // heures locales Paris, J−30 00:00 → J+6 23:00, communes à tous les points
  "maintenant": 732,                     // index de l'heure courante dans temps
  "points": [                            // 15 : 5 stations × 3 niveaux
    {
      "station": "courchevel", "niveau": "bas", "alt": 1800, "lon": 6.635, "lat": 45.393,
      "serie": {                         // meilleure série, SANS TROU (AROME, puis ICON-D2, ARPEGE, ICON-EU, ECMWF)
        "t": [], "hr": [], "precip_mm": [], "vent_kmh": [], "rafales_kmh": [], "vent_dir": [],
        "nebulosite": [], "dni": [], "diffus": [], "global": [], "vent700_kmh": [], "dir700": [],
        "t700": [], "z700": [], "t850": [], "z850": [],   // °C et altitude (m) de l'air libre : seuls à voir les inversions
        "iso0": []                       // SEULE série qui peut contenir des null : mesurée par un modèle ou absente, jamais calculée
      },
      "modeles": {                       // pour l'incertitude ; null hors échéance
        "AROME": { "t": [], "precip_mm": [] }, "ARPEGE": {…}, "ICON": {…}, "ECMWF": {…}
      }
    }
  ]
}
```
Les précipitations sont en eau (mm). Le découpage neige/pluie est l'affaire du modèle.

**« Sans trou » ne veut pas dire « inventé ».** On enchaîne des modèles réels ; on ne comble jamais avec une formule (CLAUDE.md, règle 8). `t` aux niveaux bas, milieu et haut vient du paramètre `elevation` d'Open-Meteo, qui applique un gradient fixe : ces trois séries ne montrent donc **jamais** une inversion. Pour la température en altitude, se fier à `t700`/`z700` et `t850`/`z850`.

## donnees/cache/bera.json

```jsonc
{
  "etat": "a_jour" | "perime" | "absent",
  "source": "Météo-France (flux EAWS)", "url": "…", "emis_le": "…", "debut": "…", "fin": "…",
  "jours": { "2026-12-10": { "niveau_max": 3, "orientations": ["N", …], "commentaire": null,
             "paliers": [ {"de": null, "a": 2200, "matin": 2, "apres_midi": 3}, {"de": 2200, "a": null, "matin": 2, "apres_midi": 3} ] } },
  "textes": { "resume": null, "stabilite": "…", "qualite": "…", "tendance": null },
  "situations": [ {"code": 2, "libelle": "Neige ventée"} ],
  "xml": { "date": "2026-12-08", "altitude_coupure": 2200, "niveau_j2": 2, "commentaire_j2": "…",
           "neige_fraiche": [{"date","min_cm","max_cm"}], "enneigement": [{"alt","nord_cm","sud_cm"}],
           "limite_skiable": {"nord": 1300, "sud": 1500}, "historique": [{"date","niveau"}] } | null
}
```
`a_jour` : un bulletin couvre maintenant. `perime` : le dernier ne couvre plus l'instant présent. `absent` : rien depuis 72 h.

## donnees/cache/s2m.json

```jsonc
{
  "date": "2026-12-09", "altitudes": [1200, 1500, …, 3600], "orientations": ["N", …], "pentes": [20, 40],
  "hauteur_cm": { "20": { "2100": { "N": 63, "NE": 59, … } }, "40": { … } },
  "plat_cm": { "2100": 51 },
  "historique_plat_cm": { "2400": [ {"date": "2026-11-10", "cm": 22}, … ] }   // 30 jours
}
```

## donnees/cache/postes.json

```jsonc
{ "valthorens": { "nom": "Val Thorens", "alt": 2283, "mesures": [ {"date": "2026-12-09T08:12:00Z", "hauteur_cm": 55, "fraiche_cm": 0, "t": -5.5} ] } }
```
Mesures des 30 derniers jours, de la plus ancienne à la plus récente, unités déjà converties.

## data/direct/domaine.json et sources.json

Écrits par le collecteur, directement au format `Domaine` et `EtatSource[]` de `contrats.ts`. Toute remontée ou piste non rapprochée vaut `inconnu`, jamais `ferme`.
