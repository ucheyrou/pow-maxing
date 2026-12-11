"""Modèle numérique de terrain : pentes, orientations, graphe de déplacement à ski, bassins versants."""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from functools import cached_property

import numpy as np
import rasterio
import rasterio.features as rf
import shapely
from scipy import ndimage as ndi
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from shapely.geometry import mapping, shape

from ..config import MNT
from .commun import VERS_L93, VERS_WGS, en_l93, lire_entites

PAS = 10.0          # résolution du MNT (m)
BLOC = 3            # le graphe de déplacement travaille à 30 m


@dataclass
class Relief:
    z: np.ndarray
    transform: rasterio.Affine
    _cache: dict = field(default_factory=dict)

    @classmethod
    def charger(cls) -> "Relief":
        with rasterio.open(MNT) as src:
            z = src.read(1)
            if src.nodata is not None:
                z = np.where(z == src.nodata, np.nan, z)
            if np.isnan(z).any():
                z = np.nan_to_num(z, nan=float(np.nanmin(z)))
            return cls(z.astype(np.float32), src.transform)

    # ── lissages ──
    def lisse(self, sigma_m: float) -> np.ndarray:
        if sigma_m not in self._cache:
            self._cache[sigma_m] = ndi.gaussian_filter(self.z, sigma_m / PAS)
        return self._cache[sigma_m]

    def gradient(self, sigma_m: float) -> tuple[np.ndarray, np.ndarray]:
        """(dz/dx vers l'est, dz/dy vers le nord)."""
        cle = ("gradient", sigma_m)
        if cle not in self._cache:
            gl, gc = np.gradient(ndi.gaussian_filter(self.z, sigma_m / PAS), PAS)
            self._cache[cle] = (gc.astype(np.float32), (-gl).astype(np.float32))
        return self._cache[cle]

    @cached_property
    def pente(self) -> np.ndarray:
        """Pente en degrés sur le MNT à peine lissé (σ = 8 m) : c'est elle qui pilote le danger."""
        gx, gy = self.gradient(8)
        return np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)

    @cached_property
    def pente_lisse(self) -> np.ndarray:
        gx, gy = self.gradient(30)
        return np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)

    @cached_property
    def convergence(self) -> float:
        """Écart entre le nord de la grille Lambert-93 et le nord vrai, au centre de l'emprise (degrés)."""
        x, y = self.transform * (self.z.shape[1] / 2, self.z.shape[0] / 2)
        lon, lat = VERS_WGS(x, y)
        x2, y2 = VERS_L93(lon, lat + 0.01)
        return float(-np.degrees(np.arctan2(x2 - x, y2 - y)))

    def orientation(self, gx, gy):
        """Azimut vrai de la ligne de plus grande pente vers l'aval."""
        return (np.degrees(np.arctan2(-gx, -gy)) + self.convergence) % 360

    @cached_property
    def foret(self) -> np.ndarray:
        """Forêt fermée et bois (BD TOPO) : pas de ski. La forêt ouverte reste skiable."""
        dense = [mapping(shapely.transform(shapely.force_2d(shape(f["geometry"])), en_l93)) for f in lire_entites("ign_foret.json")
                 if f["geometry"] and f["properties"]["nature"].startswith(("Forêt fermée", "Bois"))]
        return rf.geometry_mask(dense, self.z.shape, self.transform, invert=True)

    # ── repérage ──
    def lc(self, x, y):
        """Ligne et colonne (réelles) de coordonnées Lambert-93."""
        t = self.transform
        return (t.f - np.asarray(y)) / PAS - 0.5, (np.asarray(x) - t.c) / PAS - 0.5

    def xy(self, l, c):
        t = self.transform
        return t.c + (np.asarray(c) + 0.5) * PAS, t.f - (np.asarray(l) + 0.5) * PAS

    def pixel(self, lon: float, lat: float) -> tuple[int, int] | None:
        l, c = self.lc(*VERS_L93(lon, lat))
        l, c = int(round(float(l))), int(round(float(c)))
        return (l, c) if 0 <= l < self.z.shape[0] and 0 <= c < self.z.shape[1] else None

    def alt(self, lon: float, lat: float) -> float | None:
        p = self.pixel(lon, lat)
        return float(self.z[p]) if p else None

    # ── grille à 30 m ──
    @cached_property
    def z30(self) -> np.ndarray:
        h, w = (n // BLOC * BLOC for n in self.z.shape)
        return self.z[:h, :w].reshape(h // BLOC, BLOC, w // BLOC, BLOC).mean((1, 3))

    def agrandir(self, a: np.ndarray, defaut) -> np.ndarray:
        """Passe une grille à 30 m sur la grille à 10 m (plus proche voisin)."""
        g = np.full(self.z.shape, defaut, a.dtype)
        r = np.repeat(np.repeat(a, BLOC, 0), BLOC, 1)
        g[: r.shape[0], : r.shape[1]] = r
        return g

    @cached_property
    def _graphe(self):
        """Arêtes d'un pixel à ses 8 voisins : distance et montée. Les murs sont infranchissables."""
        z = self.z30
        n = z.size
        num = np.arange(n, dtype=np.int32).reshape(z.shape)
        de, vers, dist, montee = [], [], [], []
        for dl, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            a = (slice(0, z.shape[0] - dl), slice(max(0, -dc), z.shape[1] - max(0, dc)))
            b = (slice(dl, None), slice(max(0, dc), z.shape[1] + min(0, dc)))
            d = PAS * BLOC * np.hypot(dl, dc)
            dz = (z[b] - z[a]).ravel()
            for i, j, dh in ((a, b, dz), (b, a, -dz)):
                ok = (dh / d < 0.62) & (dh / d > -1.15)   # montée ≤ 32°, descente ≤ 49°
                de.append(num[i].ravel()[ok]); vers.append(num[j].ravel()[ok])
                dist.append(np.full(int(ok.sum()), d, np.float32)); montee.append(np.maximum(dh[ok], 0))
        return n, np.concatenate(de), np.concatenate(vers), np.concatenate(dist), np.concatenate(montee)

    def cheminement(self, sources: np.ndarray, inverse: bool = False, cout_montee: float = 8.0, limite: float = 6000.0):
        """Plus court chemin à ski depuis (ou vers, si inverse) des pixels de la grille à 30 m.

        Renvoie (distance m, montée m), infinies hors de portée.
        """
        n, de, vers, dist, montee = self._graphe
        if inverse:
            de, vers = vers, de
        g = coo_matrix((dist + cout_montee * montee, (de, vers)), shape=(n, n)).tocsr()
        cout, pred, _ = dijkstra(g, indices=np.flatnonzero(sources), min_only=True, return_predecessors=True, limit=limite)
        z = self.z30.ravel()
        larg = self.z30.shape[1]
        fini = np.flatnonzero(np.isfinite(cout))
        fini = fini[np.argsort(cout[fini], kind="stable")]
        d_tot = np.full(n, np.inf, np.float32); m_tot = np.full(n, np.inf, np.float32)
        p = pred[fini]
        racine = p < 0
        d_tot[fini[racine]] = 0; m_tot[fini[racine]] = 0
        f2, p2 = fini[~racine], p[~racine]
        pas = np.hypot(f2 // larg - p2 // larg, f2 % larg - p2 % larg) * PAS * BLOC
        dz = np.maximum((z[p2] - z[f2]) if inverse else (z[f2] - z[p2]), 0)
        dl, ml = d_tot.tolist(), m_tot.tolist()
        for i, j, a, b in zip(f2.tolist(), p2.tolist(), pas.tolist(), dz.tolist()):
            dl[i] = dl[j] + a; ml[i] = ml[j] + b
        forme = self.z30.shape
        return np.array(dl, np.float32).reshape(forme), np.array(ml, np.float32).reshape(forme)

    def bassins(self, exutoires: list[tuple[float, float, int]], rayon_m: float = 400) -> np.ndarray:
        """Bassins versants à 30 m : chaque pixel reçoit l'étiquette du premier exutoire rencontré en aval (0 si aucun).

        Écoulement par inondation progressive depuis les bords (les cuvettes débordent par leur point bas).
        """
        h, w = (n // 2 * 2 for n in self.z30.shape)
        z = self.z30[:h, :w].reshape(h // 2, 2, w // 2, 2).mean((1, 3))          # 60 m suffisent
        H, W = z.shape
        zl = z.ravel().tolist()
        parent = [-2] * (H * W)
        tas = []
        for i in range(H * W):
            l, c = divmod(i, W)
            if l in (0, H - 1) or c in (0, W - 1):
                parent[i] = -1
                tas.append((zl[i], i))
        heapq.heapify(tas)
        ordre = []
        while tas:
            niveau, i = heapq.heappop(tas)
            ordre.append(i)
            l, c = divmod(i, W)
            for dl, dc in ((0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                l2, c2 = l + dl, c + dc
                if 0 <= l2 < H and 0 <= c2 < W:
                    j = l2 * W + c2
                    if parent[j] == -2:
                        parent[j] = i
                        heapq.heappush(tas, (max(niveau, zl[j]), j))
        debit = [1] * (H * W)
        for i in reversed(ordre):
            if parent[i] >= 0:
                debit[parent[i]] += debit[i]
        self.debit60 = np.array(debit).reshape(H, W)
        marque = np.zeros(H * W, int)
        k = int(rayon_m / 60)
        for lon, lat, etiquette in exutoires:
            l, c = (v // (2 * BLOC) for v in self.pixel(lon, lat))
            l0, c0 = max(0, l - k), max(0, c - k)
            f = self.debit60[l0:l + k + 1, c0:c + k + 1]
            dl, dc = np.unravel_index(np.argmax(f), f.shape)
            marque[(l0 + dl) * W + c0 + dc] = etiquette
        etiq = marque.tolist()
        for i in ordre:
            if not etiq[i] and parent[i] >= 0:
                etiq[i] = etiq[parent[i]]
        g = np.array(etiq, np.int32).reshape(H, W).repeat(2, 0).repeat(2, 1)
        sortie = np.zeros(self.z30.shape, np.int32)
        sortie[:h, :w] = g
        return sortie
