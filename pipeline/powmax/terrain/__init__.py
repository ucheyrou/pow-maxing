"""Terrain : relief IGN et OpenSkiMap vers les fichiers statiques de la carte.

    uv run python -m powmax.terrain
"""
from __future__ import annotations

import time


def construire() -> None:
    """Écrit remontées, pistes, repères, raster de terrain et faces dans web/public/data/statique/."""
    from . import batiments, faces, forets, lignes, raster, reperes, routes, zones
    from .relief import Relief

    t0 = time.time()
    dire = lambda m: print(f"[{time.time() - t0:5.1f} s] {m}", flush=True)
    relief = Relief.charger()
    remontees, pistes = lignes.lire(relief)
    lignes.ecrire(remontees, pistes)
    dire(f"{len(remontees)} remontées, {len(pistes)} pistes")
    contexte = faces.Contexte.preparer(relief, remontees, pistes)
    dire("accès, sorties et bassins calculés")
    liste = faces.construire(contexte, dire)
    dire(f"{len(liste)} faces")
    dire(f"{len(zones.construire())} faces en zone interdite")
    dire(f"{reperes.ecrire(relief)} repères")
    dire(f"{forets.ecrire()} forêts pour le fond « Hiver simulé »")
    dire(f"{batiments.ecrire()} bâtiments pour le relief 3D")
    dire(f"{routes.ecrire()} routes déneigées pour le fond « Hiver simulé »")
    dire(f"{routes.ecrire_chemins()} chemins et sentiers pour le fond « Hiver simulé »")
    raster.ecrire(relief, contexte)
    dire("raster de terrain")
