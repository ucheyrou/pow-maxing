"""Télécharge les tronçons de route de la BD TOPO de l'IGN sur l'emprise, dans donnees/osm/ign_routes.json.

    cd pipeline && uv run python outils/routes.py

Tous les tronçons sont gardés, sentiers compris : le tri (routes revêtues, hors tunnels) se fait dans
powmax.terrain.routes, où il est testé. Un refus du serveur (403, bannissement) arrête tout : on ne contourne pas.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import shapely
from shapely.geometry import mapping, shape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from powmax.config import AGENT_HTTP, DONNEES, EMPRISE  # noqa: E402

PAR_PAGE = 2000
UTILES = ("nature", "etat_de_l_objet", "largeur_de_chaussee", "nombre_de_voies", "position_par_rapport_au_sol",
          "acces_vehicule_leger", "importance", "urbain", "periode_de_fermeture", "nature_de_la_restriction")


def main() -> None:
    o, s, e, n = EMPRISE
    sortie, debut = [], 0
    with httpx.Client(headers={"User-Agent": AGENT_HTTP}, timeout=90) as c:
        while True:
            r = c.get("https://data.geopf.fr/wfs/ows", params={
                "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "BDTOPO_V3:troncon_de_route",
                "BBOX": f"{s},{o},{n},{e},urn:ogc:def:crs:EPSG::4326", "OUTPUTFORMAT": "application/json",
                "COUNT": PAR_PAGE, "STARTINDEX": debut, "SORTBY": "cleabs"})
            if r.status_code in (403, 429):
                sys.exit(f"Refus du serveur de l'IGN ({r.status_code}) : arrêt, sans réessayer.")
            r.raise_for_status()
            lot = r.json()["features"]
            for f in lot:
                if not f.get("geometry"):
                    continue
                p = f["properties"]
                g = shapely.force_2d(shape(f["geometry"]))
                if g.is_empty:
                    continue
                sortie.append({"type": "Feature", "properties": {k: p.get(k) for k in UTILES if k in p}, "geometry": mapping(g)})
            debut += len(lot)
            print(f"{debut} objets lus", flush=True)
            if len(lot) < PAR_PAGE:
                break
            time.sleep(1)
    cible = DONNEES / "osm" / "ign_routes.json"
    cible.write_text(json.dumps({"type": "FeatureCollection", "features": sortie}, ensure_ascii=False, separators=(",", ":")))
    print(debut, "objets lus,", len(sortie), "tronçons gardés,", f"{cible.stat().st_size // 1024} ko")


if __name__ == "__main__":
    main()
