"""Télécharge le modèle d'altitude LiDAR HD de l'IGN et l'écrit à 10 m, en Lambert-93, dans donnees/dem/.

    cd pipeline && uv run python outils/mnt.py

À refaire seulement si l'emprise change (200 Mo, deux minutes), puis relancer `powmax.construire`.

Pourquoi cette couche : ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES, pourtant plus connue, est stockée en longitude / latitude.
Le serveur la convertit en Lambert-93 au plus proche voisin, ce qui dessine de longues diagonales et double certaines
pentes. Le LiDAR HD est stocké en Lambert-93 : on le lit à 4 m, sans conversion, et on fait nous-mêmes la moyenne à 10 m.
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from powmax.config import AGENT_HTTP, EMPRISE, MNT  # noqa: E402

SERVEUR = "https://data.geopf.fr/wms-r/wms"
COUCHE = "IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
FIN, PAS, BLOC = 4, 10, 1500                 # mètres lus, mètres écrits, pixels par requête


def emprise_l93() -> tuple[int, int, int, int]:
    from pyproj import Transformer
    o, s, e, n = EMPRISE
    t = Transformer.from_crs(4326, 2154, always_xy=True)
    xs, ys = zip(*[t.transform(a, b) for a in (o, (o + e) / 2, e) for b in (s, (s + n) / 2, n)])
    return int(min(xs) // 100 * 100), int(min(ys) // 100 * 100), int(-(-max(xs) // 100) * 100), int(-(-max(ys) // 100) * 100)


def boucher_aberrations(z: np.ndarray) -> int:
    """Le LiDAR contient un puits de 490 m près d'Orelle. Écart de plus de 150 m avec la médiane des 110 m alentour :
    aucune falaise des 3 Vallées ne fait ça. On remplace la zone, bords compris, par une interpolation."""
    from scipy import ndimage as ndi
    from scipy.interpolate import griddata
    faux = np.abs(z - ndi.median_filter(z, 11)) > 150
    if not faux.any():
        return 0
    faux = ndi.binary_dilation(faux, iterations=4)
    anneau = ndi.binary_dilation(faux, iterations=3) & ~faux
    z[faux] = griddata(np.argwhere(anneau), z[anneau], np.argwhere(faux), method="linear")
    return int(faux.sum())


def main() -> None:
    x0, y0, x1, y1 = emprise_l93()
    w, h = -(-(x1 - x0) // FIN), -(-(y1 - y0) // FIN)
    fin = np.full((h, w), np.nan, np.float32)
    blocs = [(r, c) for r in range(0, h, BLOC) for c in range(0, w, BLOC)]
    client = httpx.Client(headers={"User-Agent": AGENT_HTTP}, timeout=120)

    def lire(rc):
        r, c = rc
        hh, ww = min(BLOC, h - r), min(BLOC, w - c)
        bbox = f"{x0 + c * FIN},{y1 - (r + hh) * FIN},{x0 + (c + ww) * FIN},{y1 - r * FIN}"
        p = {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": COUCHE, "STYLES": "", "CRS": "EPSG:2154",
             "BBOX": bbox, "WIDTH": ww, "HEIGHT": hh, "FORMAT": "image/x-bil;bits=32"}
        for essai in range(4):
            rep = client.get(SERVEUR, params=p)
            if rep.status_code in (401, 403, 429):
                raise SystemExit(f"refus du serveur (HTTP {rep.status_code}) : on arrête")
            if rep.status_code == 200 and len(rep.content) == ww * hh * 4:
                fin[r:r + hh, c:c + ww] = np.frombuffer(rep.content, "<f4").reshape(hh, ww)
                return
            time.sleep(3 * (essai + 1))
        raise SystemExit(f"bloc {rc} illisible (HTTP {rep.status_code})")

    t0 = time.time()
    with ThreadPoolExecutor(3) as ex:
        for i, _ in enumerate(ex.map(lire, blocs), 1):
            print(f"\r{i}/{len(blocs)} blocs, {time.time() - t0:.0f} s", end="", flush=True)
    print()
    fin[(fin < 0) | (fin > 5000)] = np.nan
    trous = int(np.isnan(fin).sum())
    print(f"altitudes de {np.nanmin(fin):.0f} à {np.nanmax(fin):.0f} m, {trous} pixels manquants sur {fin.size}")
    if trous:
        raise SystemExit("le LiDAR HD ne couvre pas toute l'emprise")
    H, W = (y1 - y0) // PAS, (x1 - x0) // PAS
    sortie = np.empty((H, W), np.float32)
    reproject(fin, sortie, src_transform=from_origin(x0, y1, FIN, FIN), src_crs="EPSG:2154",
              dst_transform=from_origin(x0, y1, PAS, PAS), dst_crs="EPSG:2154", resampling=Resampling.average)
    corriges = boucher_aberrations(sortie)
    print(f"{corriges} pixels aberrants remplacés")
    MNT.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(MNT, "w", driver="GTiff", height=H, width=W, count=1, dtype="float32", crs="EPSG:2154",
                       transform=from_origin(x0, y1, PAS, PAS), compress="deflate", predictor=3, nodata=-9999) as d:
        d.write(sortie, 1)
    print(f"{MNT} : {W} × {H} à {PAS} m")


if __name__ == "__main__":
    main()
