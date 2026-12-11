"""terrain_a.png et terrain_b.png : orientation, pente, altitude et station, en EPSG:3857."""
from __future__ import annotations

import os

import numpy as np
import rasterio.features as rf
import shapely
from PIL import Image
from pyproj import Transformer
from rasterio.warp import Resampling, calculate_default_transform, reproject
from scipy import ndimage as ndi
from shapely.geometry import mapping, shape

from ..config import STATIONS
from . import commun
from .commun import ecrire_json, en_l93, lire_entites
from .relief import BLOC

RESOLUTION = 35.0          # m en projection 3857 (environ 25 m sur le terrain)


def _enregistrer(nom: str, bandes: list[np.ndarray]) -> None:
    a = np.stack([np.clip(np.round(b), 0, 255).astype(np.uint8) for b in bandes] + [np.full(bandes[0].shape, 255, np.uint8)], -1)
    tmp = commun.DOSSIER / f".{nom}.tmp"
    Image.fromarray(a, "RGBA").save(tmp, format="PNG", optimize=True)
    os.replace(tmp, commun.DOSSIER / nom)


def ecrire(relief, ctx) -> None:
    h0, w0 = relief.z.shape
    t = relief.transform
    bords = (t.c, t.f - h0 * 10, t.c + w0 * 10, t.f)
    tr, w, h = calculate_default_transform("EPSG:2154", "EPSG:3857", w0, h0, *bords, resolution=RESOLUTION)

    def proj(a, methode=Resampling.bilinear, vide=0.0):
        s = np.full((h, w), np.nan, np.float32)
        reproject(a.astype(np.float32), s, src_transform=t, src_crs="EPSG:2154", dst_transform=tr, dst_crs="EPSG:3857",
                  resampling=methode, dst_nodata=np.nan)
        return np.where(np.isnan(s), vide, s)

    gx, gy = relief.gradient(20)
    n = np.hypot(gx, gy) + 1e-6
    az = np.radians(relief.orientation(gx, gy))
    est, nord = proj(np.sin(az) * n), proj(np.cos(az) * n)
    azimut = np.degrees(np.arctan2(est, nord)) % 360
    pente = proj(np.degrees(np.arctan(n)), Resampling.average)
    alt = proj(relief.z)
    del est, nord

    # Station : bassin versant, limité aux abords du domaine skiable (2 km d'une remontée ou d'une piste).
    sources = np.zeros(relief.z30.shape, bool)
    for x in ctx.remontees + ctx.pistes:
        xy = shapely.get_coordinates(x.l93.segmentize(30))
        l, c = relief.lc(xy[:, 0], xy[:, 1])
        l, c = np.round(l).astype(int) // BLOC, np.round(c).astype(int) // BLOC
        ok = (l >= 0) & (l < sources.shape[0]) & (c >= 0) & (c < sources.shape[1])
        sources[l[ok], c[ok]] = True
    proche = ndi.distance_transform_edt(~sources) * 30 <= 2000
    b = np.where(proche & (ctx.bassins >= 1) & (ctx.bassins <= 5), ctx.bassins - 1, 255).astype(np.int32)
    station = proj(relief.agrandir(b, 255), Resampling.nearest, 255)
    station[alt < 1200] = 255

    # Non skiable : falaises, lacs, zones habitées, forêt fermée, et tout ce qui est sous 1 400 m.
    eau = [shapely.transform(shapely.force_2d(shape(f["geometry"])), en_l93) for f in lire_entites("ign_surface_hydrographique.json")
           if f["properties"]["nature"] in ("Lac", "Retenue", "Retenue-barrage", "Réservoir-bassin")]
    bati = [shapely.transform(shapely.force_2d(shape(f["geometry"])), en_l93) for f in lire_entites("ign_zone_d_habitation.json")
            if "olygon" in f["geometry"]["type"]]
    plein = rf.geometry_mask([mapping(g) for g in eau + bati], relief.z.shape, t, invert=True) | relief.foret
    non = np.where((pente > 55) | (alt < 1400) | (proj(plein, Resampling.nearest) > 0.5), 255, 0)

    _enregistrer("terrain_a.png", [np.floor(azimut * 255 / 360 + 0.5) % 256, pente * 2, (alt - 1000) / 10])
    _enregistrer("terrain_b.png", [station, non, np.zeros_like(non)])
    m = Transformer.from_crs(3857, 4326, always_xy=True).transform
    coin = lambda c, l: [round(v, 6) for v in m(*(tr * (c, l)))]
    ecrire_json("terrain.json", dict(largeur=w, hauteur=h, coins=[coin(0, 0), coin(w, 0), coin(w, h), coin(0, h)],
                                     resolution_m=RESOLUTION, stations=[s.id for s in STATIONS]))
