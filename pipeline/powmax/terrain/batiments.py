"""Bâtiments de la BD TOPO de l'IGN, extrudés en relief 3D sur la carte.

    uv run python -m powmax.terrain.batiments

Même codage que forets.json (coordonnées entières, en écarts d'un point au suivant), avec un pas plus fin :
un chalet fait une dizaine de mètres.
"""
from __future__ import annotations

import shapely
from shapely.geometry import shape

from ..config import EMPRISE
from .commun import ecrire_json, lire_entites
from .forets import anneau

PAS = 5e-6              # degré par unité : 0,4 m en longitude, 0,55 m en latitude
HAUTEUR_ETAGE = 3.0     # m, quand l'IGN ne donne que le nombre d'étages
HAUTEUR_DEFAUT = 4.0    # m, ni hauteur ni étages
BORNES = (2.0, 80.0)


def hauteur(p: dict) -> float:
    """Hauteur mesurée par l'IGN, sinon estimée par les étages, sinon un petit bâtiment ; bornée, au dixième."""
    h = p.get("hauteur")
    if not (isinstance(h, (int, float)) and h > 0):
        etages = p.get("nombre_d_etages")
        h = etages * HAUTEUR_ETAGE if isinstance(etages, (int, float)) and etages > 0 else HAUTEUR_DEFAUT
    return round(min(max(float(h), BORNES[0]), BORNES[1]), 1)


def construire(entites: list[dict] | None = None) -> dict:
    entites = lire_entites("ign_batiments.json") if entites is None else entites
    origine = (EMPRISE[0], EMPRISE[1])
    hauteurs, contours = [], []
    for f in entites:
        if not f.get("geometry"):
            continue
        g = shapely.force_2d(shape(f["geometry"]))
        h = hauteur(f.get("properties") or {})
        for p in getattr(g, "geoms", [g]):          # un MultiPolygon donne un bâtiment par polygone
            if p.is_empty or p.geom_type != "Polygon":
                continue
            exterieur = anneau(p.exterior.coords, origine, PAS)
            if len(exterieur) < 6:      # moins de trois points distincts une fois arrondi
                continue
            trous = [t for t in (anneau(r.coords, origine, PAS) for r in p.interiors) if len(t) >= 6]
            hauteurs.append(h)
            contours.append([exterieur, *trous])
    return {"origine": list(origine), "pas": PAS, "hauteurs": hauteurs, "contours": contours}


def ecrire() -> int:
    batiments = construire()
    ecrire_json("batiments.json", batiments)
    return len(batiments["hauteurs"])


if __name__ == "__main__":
    print(f"{ecrire()} bâtiments")
