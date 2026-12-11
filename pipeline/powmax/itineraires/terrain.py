"""Relief, zones interdites et conversions de coordonnées. Tout est en Lambert-93, grille de 10 m."""
from __future__ import annotations

import json

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio import features as rf
from rasterio.windows import Window, from_bounds
from scipy import ndimage as ndi
from shapely.geometry import shape

from ..config import DONNEES, EMPRISE, MNT, STATIQUE
from ..terrain.zones import REGLES, permis

PAS = 10.0
VERS_L93 = Transformer.from_crs(4326, 2154, always_xy=True).transform
VERS_WGS = Transformer.from_crs(2154, 4326, always_xy=True).transform

EAUX = {"Lac", "Retenue", "Retenue-barrage", "Réservoir-bassin", "Réservoir-bassin d'orage", "Mare", "Marais"}


def en_l93(geom):
    return shapely.transform(geom, lambda xy: np.column_stack(VERS_L93(xy[:, 0], xy[:, 1])))


def _ign(nom: str) -> list[dict]:
    f = DONNEES / "osm" / nom
    return json.loads(f.read_text())["features"] if f.exists() else []


class Relief:
    """Altitude, pente et masques sur l'emprise du projet."""

    def __init__(self):
        x0, y0 = VERS_L93(EMPRISE[0] - .02, EMPRISE[1] - .01)
        x1, y1 = VERS_L93(EMPRISE[2] + .02, EMPRISE[3] + .01)
        with rasterio.open(MNT) as src:
            fen = from_bounds(x0, y0, x1, y1, src.transform).round_offsets().round_lengths()
            fen = fen.intersection(Window(0, 0, src.width, src.height))
            z = src.read(1, window=fen).astype(np.float32)
            self.T = src.window_transform(fen)
        z[z < -100] = np.nan
        self.H, self.W = z.shape
        self.x0, self.y0 = self.T.c, self.T.f
        self.z = z
        # Pente de Horn sur 3 × 3 mailles : celle qu'on compare aux seuils de 30, 35, 40 et 45°.
        gx = ndi.sobel(z, axis=1) / (8 * PAS)
        gy = ndi.sobel(z, axis=0) / (8 * PAS)
        self.pente = np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)
        # Relief adouci : sens de marche et ligne de pente, sans le bruit de mesure.
        self.zl = ndi.gaussian_filter(z, 1.0)
        zt = ndi.gaussian_filter(z, 2.5)
        self.gx = (np.gradient(zt, axis=1) / PAS).astype(np.float32)
        self.gy = (-np.gradient(zt, axis=0) / PAS).astype(np.float32)   # y vers le nord

        eau = _ign("ign_surface_hydrographique.json")
        self.lac = self._masque([f for f in eau if f["properties"].get("nature") in EAUX])
        self.torrent = self._masque([f for f in eau if f["properties"].get("nature") == "Ecoulement naturel"])
        self.glacier = self._masque([f for f in eau if f["properties"].get("nature") == "Glacier, névé"])
        parcs = _ign("ign_parc_ou_reserve.json")
        self.reserve = self._masque([f for f in parcs if f["properties"].get("nature") == "Réserve naturelle"
                                     or f["properties"].get("nature_detaillee") == "Zone cœur"])
        self.interdit = self._masque([f for f in parcs if f["properties"].get("toponyme") in REGLES])   # hors piste interdit
        ouvert = permis()
        if ouvert is not None:
            libre = rf.rasterize([ouvert], out_shape=(self.H, self.W), transform=self.T, dtype=np.uint8).astype(bool)
            self.interdit &= ~libre
            self.reserve &= ~libre
        self.dessous = np.zeros((self.H, self.W), bool)   # pied des faces raides, rempli par exposition.masque
        self.biotope = self._masque([f for f in parcs if f["properties"].get("nature") == "Arrêté de protection"])
        barre = self.pente > 52
        self.abord_barre = ndi.binary_dilation(barre, iterations=2)
        self.foret = self._foret()

    def _masque(self, feats: list[dict]) -> np.ndarray:
        geoms = [en_l93(shape(f["geometry"])) for f in feats if f.get("geometry")]
        geoms = [g for g in geoms if not g.is_empty]
        if not geoms:
            return np.zeros((self.H, self.W), bool)
        return rf.rasterize(geoms, out_shape=(self.H, self.W), transform=self.T, all_touched=True, dtype=np.uint8).astype(bool)

    def _foret(self) -> np.ndarray:
        """Forêt dense (BD TOPO, outils/foret.py), plus les zones non skiables du raster du cartographe."""
        vide = self._masque([f for f in _ign("ign_foret.json") if f["properties"]["nature"] != "Forêt ouverte"])
        fj, fp = STATIQUE / "terrain.json", STATIQUE / "terrain_b.png"
        if not fj.exists() or not fp.exists() or (STATIQUE / ".maquette-terrain.json").exists():
            return vide
        try:
            from PIL import Image
            from rasterio.warp import Resampling, reproject
            t = json.loads(fj.read_text())
            b = np.asarray(Image.open(fp))[..., 1]
            m = Transformer.from_crs(4326, 3857, always_xy=True).transform
            xa, ya = m(*t["coins"][0])
            xb, yb = m(*t["coins"][2])
            tr = rasterio.transform.from_bounds(xa, yb, xb, ya, b.shape[1], b.shape[0])
            out = np.zeros((self.H, self.W), np.uint8)
            reproject((b > 127).astype(np.uint8), out, src_transform=tr, src_crs="EPSG:3857",
                      dst_transform=self.T, dst_crs="EPSG:2154", resampling=Resampling.nearest)
            return out.astype(bool) | vide
        except Exception as e:                                   # raster en cours d'écriture : on s'en passe
            print("  raster de forêt ignoré :", e)
            return vide

    # ── accès ──
    def rc(self, x, y):
        """Ligne et colonne de la maille contenant (x, y), bornées à la grille."""
        c = np.floor((np.asarray(x) - self.x0) / PAS).astype(int)
        r = np.floor((self.y0 - np.asarray(y)) / PAS).astype(int)
        return np.clip(r, 0, self.H - 1), np.clip(c, 0, self.W - 1)

    def dedans(self, x, y):
        c = (np.asarray(x) - self.x0) / PAS
        r = (self.y0 - np.asarray(y)) / PAS
        return (r >= 1) & (r < self.H - 1) & (c >= 1) & (c < self.W - 1)

    def xy(self, r, c):
        return self.x0 + (np.asarray(c) + .5) * PAS, self.y0 - (np.asarray(r) + .5) * PAS

    def alt(self, x, y):
        c = (np.asarray(x, float) - self.x0) / PAS - .5
        r = (self.y0 - np.asarray(y, float)) / PAS - .5
        return ndi.map_coordinates(self.z, [np.atleast_1d(r), np.atleast_1d(c)], order=1, mode="nearest")

    def pentes_le_long(self, xy: np.ndarray, pas: float = 5.0) -> np.ndarray:
        """Pente du terrain tous les 5 m le long d'un tracé (pente réelle du versant, pas celle de la trace)."""
        p = densifier(xy, pas)
        r, c = self.rc(p[:, 0], p[:, 1])
        return self.pente[r, c]


def densifier(xy: np.ndarray, pas: float) -> np.ndarray:
    xy = np.asarray(xy, float)[:, :2]
    if len(xy) < 2:
        return xy
    out = [xy[:1]]
    for a, b in zip(xy[:-1], xy[1:]):
        n = max(1, int(np.ceil(np.hypot(*(b - a)) / pas)))
        t = np.arange(1, n + 1)[:, None] / n
        out.append(a + (b - a) * t)
    return np.vstack(out)


def longueur(xy: np.ndarray) -> float:
    xy = np.asarray(xy, float)[:, :2]
    return float(np.hypot(*np.diff(xy, axis=0).T).sum()) if len(xy) > 1 else 0.0


def reechantillonner(xy: np.ndarray, pas: float) -> np.ndarray:
    xy = np.asarray(xy, float)[:, :2]
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    if d[-1] < pas:
        return xy
    s = np.linspace(0, d[-1], max(2, int(round(d[-1] / pas)) + 1))
    return np.column_stack([np.interp(s, d, xy[:, 0]), np.interp(s, d, xy[:, 1])])


def lisser(xy: np.ndarray, sigma_m: float) -> np.ndarray:
    """Adoucit un tracé de grille en gardant ses deux extrémités."""
    if len(xy) < 4 or sigma_m <= 0:
        return np.asarray(xy, float)
    p = reechantillonner(xy, 8.0)
    n = len(p)
    if n < 5:
        return p
    # Prolongement symétrique par rapport aux extrémités : elles restent en place.
    k = min(n - 1, int(4 * sigma_m / 8) + 1)
    av, ap = 2 * p[0] - p[k:0:-1], 2 * p[-1] - p[-2:-k - 2:-1]
    q = ndi.gaussian_filter1d(np.vstack([av, p, ap]), sigma_m / 8, axis=0)[k:k + n]
    q[0], q[-1] = p[0], p[-1]
    return q


def denivele_positif(z: np.ndarray, seuil: float = 2.0) -> float:
    """Dénivelé positif cumulé, en ignorant les bosses de moins de `seuil` mètres."""
    z = np.asarray(z, float)
    total, ref = 0.0, z[0]
    for v in z[1:]:
        if v > ref + seuil:
            total += v - ref
            ref = v
        elif v < ref:
            ref = v
    return total


def pivots(z: np.ndarray, seuil: float) -> list[int]:
    """Indices qui découpent un profil en sections montantes et descendantes d'au moins `seuil` mètres."""
    z = np.asarray(z, float)
    piv, sens, ext = [0], 0, 0
    imin = imax = 0
    for i, v in enumerate(z):
        if sens == 0:
            if v > z[imax]:
                imax = i
            if v < z[imin]:
                imin = i
            if v - z[imin] >= seuil:
                if imin > 0:
                    piv.append(imin)
                sens, ext = 1, i
            elif z[imax] - v >= seuil:
                if imax > 0:
                    piv.append(imax)
                sens, ext = -1, i
        elif sens * (v - z[ext]) >= 0:
            ext = i
        elif sens * (z[ext] - v) >= seuil:
            piv.append(ext)
            sens, ext = -sens, i
    if piv[-1] != len(z) - 1:
        piv.append(len(z) - 1)
    return piv
