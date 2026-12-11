"""Lecture des fichiers d'entrée. Une absence se gère ici, une seule fois."""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import CACHE, CLIMAT, ORIENTATIONS, PARIS, STATIONS, STATIQUE


@dataclass
class Entrees:
    meteo: dict
    bera: dict | None
    s2m: dict | None
    postes: dict
    faces: list[dict]                       # propriétés des faces, complétées
    maintenant: dt.datetime
    alertes: list[str] = field(default_factory=list)
    # facultatifs : sans eux, il manque la fin de la frise ou la tendance, jamais le reste
    longue: dict | None = None              # scénarios des modèles mondiaux, jusqu'à J+15
    saison: dict | None = None              # scénarios de la prévision saisonnière, jusqu'à six mois
    indices: dict | None = None             # El Niño, oscillation arctique
    climat: dict | None = None              # neige de la Vanoise depuis 1958


def _json(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def completer_face(p: dict) -> dict:
    """Valeurs de repli prudentes pour les champs facultatifs."""
    p = dict(p)
    p.setdefault("alt_moy", (p["alt_min"] + p["alt_max"]) / 2)
    p.setdefault("pente_moy", 32.0)
    p.setdefault("pente_p90", max(p["pente_moy"], 35.0))      # inconnue : on suppose raide
    if p.get("orientation_deg") is None:
        p["orientation_deg"] = ORIENTATIONS.index(p["orientation"]) * 45
    hz = p.get("horizon")
    p["horizon"] = [float(x or 0) for x in hz] if isinstance(hz, list) and len(hz) == 36 else [5.0] * 36
    p["piege_terrain"] = float(p.get("piege_terrain") or 0)
    p["part_piste"] = float(p.get("part_piste") or 0)
    p["glacier"] = bool(p.get("glacier"))
    return p


def lire(maintenant: dt.datetime | None = None) -> Entrees:
    maintenant = maintenant or dt.datetime.now(PARIS)
    alertes: list[str] = []
    meteo = _json(CACHE / "meteo.json")
    if not meteo:
        # Sans météo, aucun calcul honnête n'est possible : on échoue et maj.py garde la version précédente.
        raise RuntimeError("donnees/cache/meteo.json absent ou illisible")
    bera = _json(CACHE / "bera.json")
    if bera is None:
        alertes.append("bulletin avalanche absent")
    s2m = _json(CACHE / "s2m.json")
    if not s2m or not s2m.get("hauteur_cm"):
        s2m = None
        alertes.append("simulation S2M absente")
    postes = _json(CACHE / "postes.json") or {}
    fc = _json(STATIQUE / "faces.geojson") or {"features": []}
    ids = {s.id for s in STATIONS}
    faces = [completer_face(f["properties"]) for f in fc["features"] if f["properties"].get("station") in ids]
    if not faces:
        alertes.append("aucune face")
    return Entrees(meteo, bera, s2m, postes, faces, maintenant, alertes, longue=_json(CACHE / "longue.json"),
                   saison=_json(CACHE / "saison.json"), indices=_json(CACHE / "indices.json"), climat=_json(CLIMAT / "neige_2400.json"))
