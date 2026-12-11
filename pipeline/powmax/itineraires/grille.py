"""Plus courts chemins hors-piste sur le relief, dans une fenêtre autour d'une face."""
from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from .terrain import PAS, Relief

# 8 voisins et 8 sauts de cavalier : 16 directions, donc des traversées qui ne zigzaguent pas.
VOISINS = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1),
           (-2, -1), (-2, 1), (2, -1), (2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2)]
INTERDIT = np.inf
PENTE_INTERDITE = 45.0


def penibilite(R: Relief, fen, glaciaire: bool, ouvert: np.ndarray | None = None) -> np.ndarray:
    """Multiplicateur de coût de chaque maille pour une approche ou un retour. `ouvert` lève, sur la face elle-même,
    l'interdit du cœur du Parc national : le ski y est permis, mais on n'y fait pas passer une simple approche."""
    p = R.pente[fen]
    m = np.interp(p, [0, 27, 30, 33, 35, 38, 40, 45], [1, 1, 1.4, 2.2, 4, 9, 18, 40]).astype(np.float32)
    m[R.abord_barre[fen]] *= 3
    m[R.torrent[fen]] *= 6
    m[R.foret[fen]] *= 6
    m[R.biotope[fen]] *= 4
    m[R.dessous[fen]] *= 2
    if not glaciaire:
        m[R.glacier[fen]] *= 8
    res = R.reserve[fen]
    m[(res & ~ouvert) if ouvert is not None else res] = INTERDIT
    m[(p > PENTE_INTERDITE - .5) | R.lac[fen] | R.interdit[fen] | np.isnan(R.z[fen])] = INTERDIT
    return m


class Fenetre:
    """Extrait rectangulaire du relief sur lequel on calcule des chemins."""

    def __init__(self, R: Relief, r0: int, r1: int, c0: int, c1: int):
        self.R = R
        self.r0, self.r1 = max(2, r0), min(R.H - 2, r1)
        self.c0, self.c1 = max(2, c0), min(R.W - 2, c1)
        self.h, self.w = self.r1 - self.r0, self.c1 - self.c0
        self.n = self.h * self.w
        self.fen = (slice(self.r0, self.r1), slice(self.c0, self.c1))

    def indice(self, r, c):
        return (np.asarray(r) - self.r0) * self.w + (np.asarray(c) - self.c0)

    def contient(self, r, c):
        r, c = np.asarray(r), np.asarray(c)
        return (r >= self.r0) & (r < self.r1) & (c >= self.c0) & (c < self.c1)

    def xy(self, i):
        return np.column_stack(self.R.xy(np.asarray(i) // self.w + self.r0, np.asarray(i) % self.w + self.c0))

    def vers_buts(self, mult: np.ndarray, buts: np.ndarray, amendes: np.ndarray, mode: str, limite: float = np.inf):
        """Coût pour aller de chaque maille au meilleur but (amende comprise), et maille suivante sur le chemin.

        mode « trajet » : approche et retour. mode « descente » : dans la face, en suivant la ligne de pente.
        """
        h, w, n = self.h, self.w, self.n
        z = self.R.zl[self.fen]
        M = np.pad(mult, 2, constant_values=np.inf)
        Z = np.pad(z, 2, mode="edge")
        idx = np.arange(n, dtype=np.int32).reshape(h, w)
        poids = np.empty((n, 16), np.float32)
        voisin = np.empty((n, 16), np.int32)
        dec = lambda A, dr, dc: A[2 + dr:2 + dr + h, 2 + dc:2 + dc + w]
        if mode == "descente":
            gx, gy = self.R.gx[self.fen], self.R.gy[self.fen]
            g = np.hypot(gx, gy) + 1e-6
        for k, (dr, dc) in enumerate(VOISINS):
            # Graphe retourné : l'arête part de la maille d'arrivée et va vers la maille d'où l'on vient.
            d = PAS * np.hypot(dr, dc)
            dz = z - dec(Z, dr, dc)                      # dénivelé réellement parcouru, de la voisine vers la maille
            m = mult + dec(M, dr, dc)
            if abs(dr) + abs(dc) == 3:
                a = (np.sign(dr), 0) if abs(dr) == 2 else (0, np.sign(dc))
                b = (np.sign(dr), np.sign(dc))
                m = (m + dec(M, *a) + dec(M, *b)) / 4
            else:
                m = m / 2
            pte = dz / d
            if mode == "trajet":
                # s : glisse en descente, poussette à plat, marche en montée (environ 300 m/h)
                t = np.where(pte < -.6, d / 2.0, np.where(pte < -.05, d / 3.2, np.where(pte < .01, d / 1.3, d + 12 * dz)))
                t = t * m
            else:
                # direction du déplacement réel : de la voisine (dr, dc) vers la maille, soit (-dc, +dr) en (est, nord)
                ux, uy = -dc * PAS / d, dr * PAS / d
                align = -(ux * gx + uy * gy) / g          # 1 = plein dans la pente, 0 = traversée, -1 = montée
                t = d * (1 + 1.6 * (1 - align)) * m + 60 * np.maximum(dz, 0)
            poids[:, k] = t.ravel()
            voisin[:, k] = np.clip(idx + dr * w + dc, 0, n - 1).ravel()
        poids[~np.isfinite(poids)] = np.inf
        data = np.concatenate([poids.ravel(), np.maximum(amendes, 1e-3).astype(np.float32)])
        ind = np.concatenate([voisin.ravel(), np.asarray(buts, np.int32)])
        ptr = np.concatenate([np.arange(0, 16 * n + 1, 16, dtype=np.int32), [16 * n + len(buts)]])
        G = csr_matrix((data, ind, ptr), shape=(n + 1, n + 1))
        d, pred = dijkstra(G, indices=n, return_predecessors=True, limit=limite)
        return d[:n], pred[:n]

    def suivre(self, suiv: np.ndarray, i: int) -> np.ndarray:
        out = [int(i)]
        while 0 <= suiv[out[-1]] < self.n:
            out.append(int(suiv[out[-1]]))
        return np.array(out)


def eloignement_bord(masque: np.ndarray) -> np.ndarray:
    return ndi.distance_transform_edt(np.pad(masque, 1))[1:-1, 1:-1] * PAS
