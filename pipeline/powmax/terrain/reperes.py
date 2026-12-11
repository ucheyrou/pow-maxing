"""Étiquettes de la carte : stations, sommets, cols, lacs, glaciers."""
from __future__ import annotations

from ..config import STATIONS
from .commun import VERS_WGS, collection, coords6, ecrire_json, entite, majuscule
from .noms import charger_lieux

# Toujours lisibles : ce qui permet de se situer d'un coup d'œil.
RANG_1 = {"la Saulire", "Mont Vallon", "Cime Caron", "Aiguille de Péclet", "Pointe de la Masse", "Aiguille du Fruit", "Pointe du Bouchet", "Tougnète"}
RANG_2 = {"la Vizelle", "Croix des Verdons", "Rocher de la Loze", "Col de la Loze", "Roc Merlet", "Col de Chanrossa", "Creux Noirs", "Roc de Fer", "Roc des 3 Marches",
          "Roc de Tougne", "Mont de la Chambre", "Mont de Péclet", "Mont du Borgne", "Pointe de Thorens", "Boismint", "Col de Thorens", "Col de la Montée du Fond",
          "Glacier de Gébroulaz", "Lac du Lou", "Aiguille du Bouchet", "Col de Rosaël", "Dent du Villard", "Mont Bréquin", "Pointe Rénod",
          "Signal d'Ariondaz", "Lac de Tuéda"}
EMPRISE_DOMAINE = (6.465, 45.225, 6.685, 45.435)


def ecrire(relief) -> int:
    x0, y0, x1, y1 = EMPRISE_DOMAINE
    candidats = []
    for q in charger_lieux(relief):
        lon, lat = VERS_WGS(q.x, q.y)
        connu = q.nom in RANG_1 or q.nom in RANG_2
        if not (x0 < lon < x1 and y0 < lat < y1):
            continue
        genre = {"sommet": "sommet", "rocher": "sommet", "crete": "sommet", "col": "col", "lac": "lac", "glacier": "glacier", "lieudit": "sommet"}.get(q.genre)
        if q.nom.startswith("Col "):
            genre = "col"
        if genre is None or (q.genre in ("rocher", "crete", "lieudit") and not connu):
            continue
        if not connu and q.z < {"sommet": 2350, "col": 2400, "lac": 1900, "glacier": 0}[genre]:
            continue
        rang = 1 if q.nom in RANG_1 else 2 if connu else 3
        candidats.append((rang, -(q.z + (300 if genre == "sommet" else 0)), q, genre, lon, lat))
    candidats.sort(key=lambda t: t[:2])
    sortie, poses, vus = [], [], set()
    for s in STATIONS:
        sortie.append(entite({"type": "Point", "coordinates": coords6(s.depart[:2])}, dict(nom=s.nom, type="station", alt=s.depart[2], rang=1)))
        vus.add(s.nom)
    for rang, _, q, genre, lon, lat in candidats:
        if len(sortie) >= 115 or q.nom in vus:
            continue
        if rang == 3 and any((q.x - x) ** 2 + (q.y - y) ** 2 < 420**2 for x, y in poses):
            continue
        vus.add(q.nom)
        poses.append((q.x, q.y))
        sortie.append(entite({"type": "Point", "coordinates": coords6((lon, lat))}, dict(nom=majuscule(q.nom.removeprefix("la ").removeprefix("le ")), type=genre, alt=round(q.z), rang=rang)))
    ecrire_json("reperes.geojson", collection(sortie))
    return len(sortie)
