"""Chemins d'accès aux faces : remontées, pistes, approche, descente, retour.

    uv run python -m powmax.itineraires
"""
from __future__ import annotations

import json
import os
import time

from ..config import STATIQUE


def construire() -> dict:
    from . import exposition
    from .calcul import ENGAGEES, HABITUELLES, Calcul
    from .reseau import Reseau
    from .terrain import Relief

    t0 = time.time()
    R = Relief()
    faces = json.loads((STATIQUE / "faces.geojson").read_text())["features"]
    par_face = exposition.coulees(R, faces)
    pied, rien = exposition.masque(R, faces, par_face), R.dessous
    N = Reseau(R)
    calcul = Calcul(R, N)
    acces, sans = {}, {}
    for f in faces:
        ident = f["properties"]["id"]
        try:
            # Du plus tranquille au plus engagé : en évitant le pied des faces raides, puis en y passant, puis par un accès
            # plus long, plus raide ou plus à pied. Le site dit lequel c'est ; au skieur de juger.
            options = []
            for limites, dessous in ((HABITUELLES, pied), (HABITUELLES, rien), (ENGAGEES, pied), (ENGAGEES, rien)):
                R.dessous = dessous
                options = options or calcul.face(f, limites)
            acces[ident] = {"options": options}
            if not acces[ident]["options"]:
                sans[ident] = calcul.raison
        except Exception as e:                        # une face tordue ne doit pas priver les autres d'itinéraire
            print(f"  {ident} : échec du calcul ({type(e).__name__} : {e})")
            acces[ident] = {"options": []}
            sans[ident] = "échec du calcul"
    dominees = exposition.relever(R, par_face, acces)
    cible = STATIQUE / "acces.json"
    tmp = cible.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(acces, ensure_ascii=False, separators=(",", ":")))
    os.replace(tmp, cible)
    (STATIQUE / ".maquette-acces.json").unlink(missing_ok=True)
    avec = sum(bool(a["options"]) for a in acces.values())
    engages = sum(bool(a["options"]) and a["options"][0]["engage"] for a in acces.values())
    print(f"itinéraires : {avec} faces avec accès dont {engages} engagés, {len(acces) - avec} sans, "
          f"{sum(len(a['options']) for a in acces.values())} options dont {dominees} sous une face raide, {cible.stat().st_size // 1024} ko, {time.time() - t0:.0f} s")
    for ident, raison in sans.items():
        print(f"  sans accès : {ident} ({raison})")
    return acces
