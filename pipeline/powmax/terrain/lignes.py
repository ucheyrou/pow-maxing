"""Remontées mécaniques et pistes (OpenSkiMap)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from shapely.geometry import LineString, shape

from .commun import collection, coords6, ecrire_json, en_l93, entite, lire_entites
from .relief import Relief

TYPES = {"gondola": "telecabine", "cable_car": "telepherique", "chair_lift": "telesiege", "platter": "teleski",
         "drag_lift": "teleski", "t-bar": "teleski", "j-bar": "teleski", "funicular": "funiculaire", "magic_carpet": "tapis"}
VITESSE = {"telecabine": 5.0, "telepherique": 8.0, "telesiege": 4.0, "teleski": 3.2, "funiculaire": 7.0, "tapis": 0.7, "autre": 2.0}
ATTENTE = {"telecabine": 4, "telepherique": 8, "telesiege": 4, "teleski": 2, "funiculaire": 6, "tapis": 1, "autre": 2}
DIFFICULTE = {"novice": "verte", "easy": "bleue", "intermediate": "rouge", "advanced": "noire", "expert": "noire", "freeride": "freeride"}


@dataclass
class Ligne:
    props: dict
    coords: list          # [lon, lat]
    l93: LineString


def _station(p: dict, coords) -> str:
    n, l = p.get("ski_area_names") or "", p.get("localities") or ""
    if "Courchevel" in n and "Méribel" not in n:
        return "courchevel"
    if "Courchevel" in n:
        return "courchevel" if "La Perriere" in l else "meribel"
    if "Orelle" in l and "Saint-Martin" not in l:
        return "orelle"
    if n.startswith("Orelle"):
        return "orelle"
    if "Val Thorens" in n:
        return "valthorens"
    if "nuires" in n:
        return "menuires"
    return "meribel"


def _lire(nom: str):
    for f in lire_entites(nom):
        if "Les Trois Vallées" not in (f["properties"].get("ski_area_names") or ""):
            continue
        g = shape(f["geometry"])
        if g.geom_type.startswith("Multi"):
            g = max(g.geoms, key=lambda x: x.length)
        yield f["properties"], [list(c[:2]) for c in g.coords]


def lire(relief: Relief) -> tuple[list[Ligne], list[Ligne]]:
    remontees, pistes = [], []
    for p, c in _lire("osk_lifts_linestring.geojson"):
        a, b = relief.alt(*c[0]), relief.alt(*c[-1])
        if a is None or b is None or p.get("status") == "disused":
            continue
        if a > b:
            c.reverse(); a, b = b, a
        l93 = LineString(en_l93(np.array(c)))
        longueur = float(np.hypot(l93.length, b - a))
        t = TYPES.get(p["lift_type"], "autre")
        duree = p.get("duration_sec") or p.get("duration")
        duree = float(duree) / 60 if duree else longueur / VITESSE[t] / 60
        remontees.append(Ligne(dict(
            id=p["feature_id"][:10], nom=p.get("name") or ("Tapis" if t == "tapis" else "Remontée"), type=t, station=_station(p, c),
            alt_bas=round(a), alt_haut=round(b), longueur_m=round(longueur), duree_min=round(duree + ATTENTE[t], 1)), c, l93))
    for p, c in _lire("osk_runs_linestring.geojson"):
        if "downhill" not in (p.get("uses") or ""):
            continue
        alts = [relief.alt(*q) for q in c]
        if None in alts or len(c) < 2:
            continue
        if alts[0] < alts[-1]:
            c.reverse(); alts.reverse()
        l93 = LineString(en_l93(np.array(c)))
        pistes.append(Ligne(dict(
            id=p["feature_id"][:10], nom=p.get("name"), difficulte=DIFFICULTE.get(p.get("difficulty"), "inconnue"),
            station=_station(p, c), alt_haut=round(alts[0]), alt_bas=round(alts[-1]), longueur_m=round(l93.length)), c, l93))
    return remontees, pistes


def ecrire(remontees: list[Ligne], pistes: list[Ligne]) -> None:
    for nom, lignes in (("remontees.geojson", remontees), ("pistes.geojson", pistes)):
        ecrire_json(nom, collection([
            entite({"type": "LineString", "coordinates": [coords6(q) for q in x.coords]}, x.props) for x in lignes]))
