"""Ce qui domine un tracé : une face raide peut lâcher une avalanche sur un chemin qui ne la traverse pas.

Chaque face est « lâchée » une fois. Depuis ses mailles raides, une coulée suit la pente et s'arrête quand le frottement
a mangé son élan (modèle de Coulomb, comme Flow-Py en plus simple). Les tronçons hors piste qu'elle atteint sont notés
dans acces.json (`domine_par`). L'interface signale ensuite, à chaque créneau, celles de ces faces qui sont dangereuses.

    uv run python -m powmax.itineraires.exposition     # refait ce relevé seul, sans recalculer les itinéraires
"""
from __future__ import annotations

import heapq
import json
import os
from collections import Counter

import numpy as np
from rasterio import features as rf
from shapely.geometry import shape

from ..config import STATIQUE
from .terrain import PAS, VERS_L93, Relief, densifier, en_l93

DEPART = 35.0               # ° : pente d'où part la coulée
ARRET = 28.0                # ° : elle s'arrête quand la pente moyenne parcourue depuis le départ passe en dessous
ETALEMENT = 0.75            # elle s'écoule vers toute maille au moins aux trois quarts aussi raide que la plus raide
LONGUEUR_MIN = 50           # m de tronçon exposé : en dessous, on longe une limite
PENTE_EVITEE = 33.0         # ° de p90 : face dangereuse dès le niveau 3 ; on cherche d'abord un itinéraire qui ne la longe pas par le bas
VOISINS = [(-1, -1, 2 ** .5), (-1, 0, 1.0), (-1, 1, 2 ** .5), (0, -1, 1.0), (0, 1, 1.0), (1, -1, 2 ** .5), (1, 0, 1.0), (1, 1, 2 ** .5)]


def coulee(z: np.ndarray, depart: np.ndarray, arret: float = ARRET) -> set[tuple[int, int]]:
    """Mailles atteintes par une avalanche partie des mailles `depart`.

    On traite les mailles de la plus haute à la plus basse. Chacune garde l'élan du meilleur chemin qui y mène : le
    dénivelé perdu moins le frottement. Elle le transmet à ses voisines plus basses, tant qu'il reste positif.
    """
    h, w = z.shape
    frottement = np.tan(np.radians(arret)) * PAS
    elan = {(int(r), int(c)): 0.0 for r, c in zip(*np.nonzero(depart))}
    tas = [(-float(z[k]), k) for k in elan]
    heapq.heapify(tas)
    vues: set[tuple[int, int]] = set()
    while tas:
        _, k = heapq.heappop(tas)
        if k in vues:
            continue
        vues.add(k)
        ici, e = float(z[k]), elan[k]
        bas = [(ici - float(z[k[0] + dr, k[1] + dc]), long, (k[0] + dr, k[1] + dc)) for dr, dc, long in VOISINS
               if 0 <= k[0] + dr < h and 0 <= k[1] + dc < w]
        raide = max((dz / long for dz, long, _ in bas if dz > 0), default=0.0)
        for dz, long, v in bas:
            if dz <= 0 or dz / long < ETALEMENT * raide:
                continue
            reste = e + dz - frottement * long
            if reste > 0 and reste > elan.get(v, -1.0):
                elan[v] = reste
                heapq.heappush(tas, (-float(z[v]), v))
    return vues


def coulees(R: Relief, faces: list[dict]) -> dict[str, set[tuple[int, int]]]:
    """Par face, les mailles qu'elle domine, hors de son propre contour (la traverser est une autre question)."""
    sortie = {}
    for f in faces:
        poly = en_l93(shape(f["geometry"])).buffer(0)
        dedans = rf.rasterize([poly], out_shape=(R.H, R.W), transform=R.T, dtype=np.uint8).astype(bool)
        sortie[f["properties"]["id"]] = {k for k in coulee(R.zl, dedans & (R.pente >= DEPART)) if not dedans[k]}
    return sortie


def masque(R: Relief, faces: list[dict], par_face: dict) -> np.ndarray:
    """Le pied de toutes les faces raides : là où un itinéraire ne passe que s'il n'a pas mieux."""
    m = np.zeros((R.H, R.W), bool)
    for f in faces:
        if f["properties"]["pente_p90"] >= PENTE_EVITEE and (mailles := par_face[f["properties"]["id"]]):
            m[tuple(np.array(list(mailles)).T)] = True
    return m


def relever(R: Relief, par_face: dict, acces: dict) -> int:
    """Note dans chaque option les faces qui dominent ses tronçons hors piste. Renvoie le nombre d'options dominées."""
    qui: dict[tuple[int, int], list[str]] = {}
    for ident, mailles in par_face.items():
        for k in mailles:
            qui.setdefault(k, []).append(ident)
    n = 0
    for ident, a in acces.items():
        for o in a["options"]:
            metres: Counter = Counter()
            for s in o["segments"]:
                if s["type"] in ("remontee", "piste"):      # les pistes sont protégées par le service des pistes
                    continue
                c = np.array(s["coords"], float)
                p = densifier(np.column_stack(VERS_L93(c[:, 0], c[:, 1])), 5.0)
                for k in zip(*(x.tolist() for x in R.rc(p[:, 0], p[:, 1]))):
                    for q in qui.get(k, ()):
                        metres[q] += 5
            metres.pop(ident, None)                         # une face ne se domine pas elle-même
            o["domine_par"] = [{"face": q, "m": m} for q, m in metres.most_common() if m >= LONGUEUR_MIN]
            n += bool(o["domine_par"])
    return n


def main() -> None:
    R = Relief()
    faces = json.loads((STATIQUE / "faces.geojson").read_text())["features"]
    cible = STATIQUE / "acces.json"
    acces = json.loads(cible.read_text())
    n = relever(R, coulees(R, faces), acces)
    tmp = cible.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(acces, ensure_ascii=False, separators=(",", ":")))
    os.replace(tmp, cible)
    print(f"{n} options sur {sum(len(a['options']) for a in acces.values())} passent sous une face raide")


if __name__ == "__main__":
    main()
