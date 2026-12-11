"""Télécharge les forêts de la BD TOPO de l'IGN sur l'emprise, dans donnees/osm/ign_foret.json.

    cd pipeline && uv run python outils/foret.py
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
from shapely.geometry import mapping, shape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from powmax.config import AGENT_HTTP, DONNEES, EMPRISE  # noqa: E402

GARDER = {"Forêt fermée de conifères", "Forêt fermée de feuillus", "Forêt fermée mixte", "Bois", "Forêt ouverte"}
PAR_PAGE = 2000


def main() -> None:
    o, s, e, n = EMPRISE
    sortie, debut = [], 0
    with httpx.Client(headers={"User-Agent": AGENT_HTTP}, timeout=90) as c:
        while True:
            r = c.get("https://data.geopf.fr/wfs/ows", params={
                "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "BDTOPO_V3:zone_de_vegetation",
                "BBOX": f"{s},{o},{n},{e},urn:ogc:def:crs:EPSG::4326", "OUTPUTFORMAT": "application/json",
                "COUNT": PAR_PAGE, "STARTINDEX": debut, "SORTBY": "cleabs"})
            r.raise_for_status()
            lot = r.json()["features"]
            for f in lot:
                if f["properties"]["nature"] in GARDER:
                    g = shape(f["geometry"]).simplify(0.00003)          # environ 3 m
                    sortie.append({"type": "Feature", "properties": {"nature": f["properties"]["nature"]}, "geometry": mapping(g)})
            debut += len(lot)
            if len(lot) < PAR_PAGE:
                break
            time.sleep(0.5)
    cible = DONNEES / "osm" / "ign_foret.json"
    cible.write_text(json.dumps({"type": "FeatureCollection", "features": sortie}, ensure_ascii=False, separators=(",", ":")))
    print(debut, "objets lus,", len(sortie), "forêts gardées :", dict(Counter(f["properties"]["nature"] for f in sortie)),
          f"{cible.stat().st_size // 1024} ko")


if __name__ == "__main__":
    main()
