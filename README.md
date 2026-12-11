# Pow Maxing

Quelles faces skier aujourd'hui dans les 3 Vallées, avec quel danger, et par où y aller.

**Le site : https://ucheyrou.github.io/pow-maxing/**

Une carte 3D de Courchevel, Méribel, Les Menuires, Val Thorens et Orelle. Chaque face porte une note de neige sur 100 et un danger d'avalanche de 1 à 5. On clique : pourquoi elle est bonne, à quelle heure, et comment y aller. Un second onglet donne les prévisions, des quinze prochains jours à la tendance de l'hiver.

## À savoir

C'est une aide à la décision, calculée par un modèle. Elle ne remplace ni le [bulletin avalanche de Météo-France](https://meteofrance.com/meteo-montagne/alpes-du-nord/risques-avalanche), ni l'observation sur place. Les itinéraires sont calculés, non vérifiés sur le terrain. Hors-piste : DVA, pelle, sonde, jamais seul. Secours : 112.

## Comment il se met à jour

[`.github/workflows/maj.yml`](.github/workflows/maj.yml) refait les données six fois par jour et remet le site en ligne. Il le fait aussi à chaque changement du code, une fois les tests passés. Le site construit part sur la branche `gh-pages`, que GitHub Pages sert ; le workflow relit ensuite le site public et passe au rouge s'il n'y trouve pas les nouvelles données.

GitHub lance ses passages programmés en retard, ou pas du tout : un service extérieur réveille aussi le workflow aux mêmes heures. Le premier arrivé fait la mise à jour, les suivants voient qu'elle est faite et s'arrêtent ([`pipeline/powmax/reveil.py`](pipeline/powmax/reveil.py)).

GitHub arrête les mises à jour programmées d'un dépôt resté 60 jours sans changement. On les relance dans l'onglet **Actions > Mise à jour > Enable workflow**.

## Le lancer sur son ordinateur

Il faut [Node](https://nodejs.org) 22 ou plus récent, et [uv](https://docs.astral.sh/uv/).

```bash
npm run installer   # la première fois
npm start           # http://localhost:8010, mis à jour six fois par jour tant que la fenêtre reste ouverte
npm test
```

Sur Mac, double-cliquer sur **Lancer Pow Maxing.command** suffit. Pour le voir sur son téléphone, même Wi-Fi : `HOTE=0.0.0.0 npm start`.

## Ce qu'il contient

| Dossier | Rôle |
|---|---|
| `pipeline/` | Python : collecte des données, modèle de neige et de danger, itinéraires, contrôle avant publication |
| `web/` | React et MapLibre : la carte, les prévisions, la méthode |
| `web/public/data/statique/` | le terrain, calculé une fois : faces, pistes, remontées, itinéraires |
| `donnees/` | données fixes et échantillons pour les tests |
| `docs/CONTRATS.md` | le format de ce qui circule entre les modules |

## Données

Météo-France (bulletin avalanche, S2M, postes nivologiques, AROME, ARPEGE ; Licence Ouverte), DWD, ECMWF, GFS et autres modèles par [Open-Meteo](https://open-meteo.com) (CC BY 4.0), NOAA, [IGN](https://geoservices.ign.fr) (Licence Ouverte), [OpenStreetMap](https://www.openstreetmap.org/copyright) et [OpenSkiMap](https://openskimap.org) (ODbL), [Camptocamp](https://www.camptocamp.org) (CC BY-SA), [Mapterhorn](https://mapterhorn.com), site officiel des 3 Vallées.
