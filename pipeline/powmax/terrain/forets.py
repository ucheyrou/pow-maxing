"""Contour des forêts (BD TOPO de l'IGN) pour le fond « Hiver simulé » : la neige s'y voit entre les arbres seulement.

    uv run python -m powmax.terrain.forets

Coordonnées entières, en écarts d'un point au suivant : le fichier pèse le tiers d'un GeoJSON, et il n'est chargé
que si l'on choisit ce fond.
"""
from __future__ import annotations

import shapely
from shapely.geometry import shape

from ..config import EMPRISE
from .commun import ecrire_json, lire_entites

PAS = 2e-5            # degré par unité : 1,6 m en longitude, 2,2 m en latitude
SIMPLIFICATION = 4e-5  # environ 3 m, invisible sous la photo aux zooms où l'on regarde
FERMEES = ("Forêt fermée", "Bois")


def anneau(coords, origine, pas: float = PAS) -> list[int]:
    """Premier point en unités depuis l'origine, puis écarts au point précédent. Le point de fermeture est omis."""
    pts = [(round((x - origine[0]) / pas), round((y - origine[1]) / pas)) for x, y in coords[:-1]]
    sortie = list(pts[0])
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        if (bx, by) != (ax, ay):
            sortie += [bx - ax, by - ay]
    return sortie


def construire(entites: list[dict] | None = None) -> dict:
    entites = lire_entites("ign_foret.json") if entites is None else entites
    origine = (EMPRISE[0], EMPRISE[1])
    sortie: dict[str, list] = {"fermees": [], "ouvertes": []}
    for f in entites:
        if not f.get("geometry"):
            continue
        g = shapely.force_2d(shape(f["geometry"])).simplify(SIMPLIFICATION)
        cle = "fermees" if f["properties"]["nature"].startswith(FERMEES) else "ouvertes"
        for p in getattr(g, "geoms", [g]):
            if p.is_empty or p.geom_type != "Polygon":
                continue
            exterieur = anneau(p.exterior.coords, origine)
            if len(exterieur) < 6:      # moins de trois points distincts une fois arrondi
                continue
            trous = [t for t in (anneau(r.coords, origine) for r in p.interiors) if len(t) >= 6]
            sortie[cle].append([exterieur, *trous])
    return {"origine": list(origine), "pas": PAS, **sortie}


def ecrire() -> int:
    forets = construire()
    ecrire_json("forets.json", forets)
    return len(forets["fermees"]) + len(forets["ouvertes"])


if __name__ == "__main__":
    print(f"{ecrire()} forêts")
