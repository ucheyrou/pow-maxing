"""Zones où le ski hors piste est interdit : leur contour pour la carte, et les faces qu'elles condamnent.

    uv run python -m powmax.terrain.zones

On n'inscrit ici qu'une interdiction lue dans un texte officiel. Une zone protégée dont on ne connaît pas la règle
reste dans `zone_protegee` : la face garde un avertissement, rien de plus.
"""
from __future__ import annotations

import json

import numpy as np
import shapely
from shapely.geometry import mapping, shape

from .commun import DOSSIER, collection, ecrire_json, en_l93, en_wgs, entite, lire_entites

# Nom IGN → nom affiché, règle, texte. Décret n° 90-629 du 12 juillet 1990, article 17 : « la pratique du ski en dehors
# des itinéraires existant à la date de création de la réserve [est] interdite ».
REGLES = {
    "Réserve Naturelle Nationale du Plan de Tuéda": dict(
        nom="Réserve naturelle du Plan de Tuéda", regle="ski hors piste interdit, sauf Bois Marin",
        source="https://aida.ineris.fr/reglementation/decret-ndeg-90-629-120790-portant-creation-reserve-naturelle-plan-tueda-savoie"),
}
PART_MAX = 0.2              # part d'une face dans la zone au-delà de laquelle on ne la propose plus du tout
# Secteurs où l'on skie malgré la zone. Arête de Bois Marin : autorisation constatée sur place (décembre 2026).
# Le décret épargne les itinéraires antérieurs à 1990, sans les nommer.
SECTEURS_PERMIS = ("Arête de Bois Marin",)
MARGE_PERMIS = 120.0        # m autour de ces faces où un itinéraire peut passer


def _lambert(geometrie: dict):
    g = shapely.transform(shapely.force_2d(shape(geometrie)), en_l93)
    return g if g.is_valid else g.buffer(0)


def lire() -> list[tuple[dict, object]]:
    """(règle, contour en Lambert-93) de chaque zone interdite."""
    return [(REGLES[f["properties"]["toponyme"]], _lambert(f["geometry"]))
            for f in lire_entites("ign_parc_ou_reserve.json") if f["properties"].get("toponyme") in REGLES]


def permis():
    """Contour (Lambert-93) où la zone n'empêche pas de passer, ou `None`."""
    faces = json.loads((DOSSIER / "faces.geojson").read_text())["features"]
    polys = [_lambert(f["geometry"]).buffer(MARGE_PERMIS) for f in faces if f["properties"]["secteur"] in SECTEURS_PERMIS]
    return shapely.union_all(polys) if polys else None


def construire() -> list[str]:
    """Écrit zones.geojson et le champ `interdite` de faces.geojson. Renvoie les faces condamnées."""
    zones = lire()
    ecrire_json("zones.geojson", collection([
        entite(mapping(shapely.transform(g.simplify(8), lambda a: np.round(en_wgs(a), 6))), regle) for regle, g in zones]))
    fichier = DOSSIER / "faces.geojson"
    faces = json.loads(fichier.read_text())
    condamnees = []
    for f in faces["features"]:
        p, poly = f["properties"], _lambert(f["geometry"])
        dans = (r["nom"] for r, g in zones if poly.intersection(g).area > PART_MAX * poly.area)
        p["interdite"] = None if p["secteur"] in SECTEURS_PERMIS else next(dans, None)
        if p["interdite"]:
            condamnees.append(p["id"])
    ecrire_json("faces.geojson", faces)
    return condamnees


if __name__ == "__main__":
    ids = construire()
    print(f"{len(ids)} faces en zone interdite : {', '.join(ids)}")
