"""Petits outils partagés : projections, lecture des GeoJSON, écriture atomique."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

import numpy as np
from pyproj import Transformer

from ..config import DONNEES, STATIQUE

OSM = DONNEES / "osm"
DOSSIER = Path(os.environ.get("POWMAX_STATIQUE", STATIQUE))   # détournable pour les essais
VERS_L93 = Transformer.from_crs(4326, 2154, always_xy=True).transform
VERS_WGS = Transformer.from_crs(2154, 4326, always_xy=True).transform
VERS_L93_DE_3857 = Transformer.from_crs(3857, 2154, always_xy=True).transform


def lire_entites(nom: str) -> list[dict]:
    return json.loads((OSM / nom).read_text())["features"]


def ecrire_json(nom: str, obj, dossier: Path | None = None) -> None:
    """Écrit dans un fichier temporaire puis renomme : le site ne lit jamais un fichier à moitié écrit."""
    dossier = dossier or DOSSIER
    dossier.mkdir(parents=True, exist_ok=True)
    tmp = dossier / f".{nom}.tmp"
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    os.replace(tmp, dossier / nom)
    (dossier / f".maquette-{nom}").unlink(missing_ok=True)


def collection(entites: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": entites}


def entite(geometrie: dict, proprietes: dict) -> dict:
    return {"type": "Feature", "geometry": geometrie, "properties": proprietes}


def coords6(c) -> list[float]:
    return [round(float(c[0]), 6), round(float(c[1]), 6)]


def en_wgs(xy: np.ndarray) -> np.ndarray:
    return np.column_stack(VERS_WGS(xy[:, 0], xy[:, 1]))


def en_l93(ll: np.ndarray) -> np.ndarray:
    return np.column_stack(VERS_L93(ll[:, 0], ll[:, 1]))


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.replace("œ", "oe")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def majuscule(s: str) -> str:
    return s[:1].upper() + s[1:]
