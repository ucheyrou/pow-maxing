"""Télécharge les bâtiments de la BD TOPO de l'IGN sur l'emprise, dans donnees/osm/ign_batiments.json.

    cd pipeline && uv run python outils/batiments.py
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
SIMPLIFICATION = 5e-6   # environ 0,5 m


def main() -> None:
    o, s, e, n = EMPRISE
    sortie, debut = [], 0
    with httpx.Client(headers={"User-Agent": AGENT_HTTP}, timeout=90) as c:
        while True:
            r = c.get("https://data.geopf.fr/wfs/ows", params={
                "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "BDTOPO_V3:batiment",
                "BBOX": f"{s},{o},{n},{e},urn:ogc:def:crs:EPSG::4326", "OUTPUTFORMAT": "application/json",
                "COUNT": PAR_PAGE, "STARTINDEX": debut, "SORTBY": "cleabs"})
            r.raise_for_status()
            lot = r.json()["features"]
            for f in lot:
                p = f["properties"]
                if p.get("etat_de_l_objet") != "En service" or not f.get("geometry"):
                    continue
                g = shapely.force_2d(shape(f["geometry"])).simplify(SIMPLIFICATION)
                if g.is_empty:
                    continue
                sortie.append({"type": "Feature", "properties": {"hauteur": p.get("hauteur"), "nombre_d_etages": p.get("nombre_d_etages")},
                               "geometry": mapping(g)})
            debut += len(lot)
            print(f"{debut} objets lus", flush=True)
            if len(lot) < PAR_PAGE:
                break
            time.sleep(1)
    cible = DONNEES / "osm" / "ign_batiments.json"
    cible.write_text(json.dumps({"type": "FeatureCollection", "features": sortie}, ensure_ascii=False, separators=(",", ":")))
    print(debut, "objets lus,", len(sortie), "bâtiments en service gardés,", f"{cible.stat().st_size // 1024} ko")


if __name__ == "__main__":
    main()
