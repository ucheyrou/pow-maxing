"""Découpage du relief en versants : sur-segmentation suivant la forme du terrain, puis fusion de voisins.

Deux morceaux voisins fusionnent s'ils regardent dans la même direction, avec la même raideur, et si rien
(arête, thalweg, rupture de pente) ne les sépare. Les crêtes restent toujours des frontières.
"""
from __future__ import annotations

import heapq

import numpy as np
import rasterio.features as rf
import shapely
from scipy import ndimage as ndi
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import linemerge, polygonize, unary_union
from skimage.segmentation import slic, watershed

from .relief import PAS, Relief

GRAIN = 20.0             # la segmentation travaille à 20 m
PIXEL_HA = GRAIN * GRAIN / 1e4


def _ecart(a, b):
    return np.abs((a - b + 180) % 360 - 180)


class Region:
    __slots__ = ("n", "vx", "vy", "histo", "pente", "zmin", "zmax", "voisins", "bbox")

    def __init__(self, n, vx, vy, histo, pente, zmin, zmax, bbox):
        self.n, self.vx, self.vy, self.histo, self.pente = n, vx, vy, histo, pente
        self.zmin, self.zmax, self.voisins, self.bbox = zmin, zmax, {}, bbox

    @property
    def azimut(self):
        return float(np.degrees(np.arctan2(self.vx, self.vy)) % 360)

    @property
    def ha(self):
        return self.n * PIXEL_HA


CENTRES = np.arange(5, 360, 10)


def _coherence(histo) -> float:
    """Part de la surface à moins de 45° de l'orientation moyenne (histogramme par 10°)."""
    r = np.radians(CENTRES)
    az = np.degrees(np.arctan2((histo * np.sin(r)).sum(), (histo * np.cos(r)).sum()))
    return float(histo[_ecart(CENTRES, az) <= 45].sum() / max(histo.sum(), 1))


def _cout(a: Region, b: Region, lien, surface_max: float) -> float:
    """Coût de fusion ; infini si la fusion est interdite."""
    longueur, contraste, saillie, vertical = lien
    contraste, saillie, vertical = contraste / longueur, saillie / longueur, vertical / longueur
    n = a.n + b.n
    if n * PIXEL_HA > surface_max:
        return np.inf
    if contraste > 62 or saillie > 30:            # arête ou thalweg franc
        return np.inf
    if a.zmax - a.zmin > 60 and b.zmax - b.zmin > 60 and _ecart(a.azimut, b.azimut) > 50:
        return np.inf
    if n * PIXEL_HA > 4 and _coherence(a.histo + b.histo) < 0.78:
        return np.inf
    global_ = _ecart(a.azimut, b.azimut)
    petit = min(a.n, b.n)
    partage = longueur / (4 * np.sqrt(petit))      # ~1 si la petite est enveloppée
    c = global_ / 40 + contraste / 35 + max(saillie, 0) / 14 + abs(a.pente - b.pente) / 9
    c += 0.5 * n * PIXEL_HA / surface_max
    c -= 0.8 * vertical                             # prolonger un versant vers le bas plutôt que de côté
    c -= 0.8 * min(partage, 1)
    if petit * PIXEL_HA < 3:
        c -= 0.7
    return float(c)


def decouper(relief: Relief, masque10: np.ndarray, seuil: float = 1.75, surface_max: float = 70.0, grain_ha: float = 2.2) -> np.ndarray:
    """Étiquettes de versants (0 = hors versant) sur une grille à 20 m."""
    h, w = (n // 2 * 2 for n in relief.z.shape)
    moy = lambda a: a[:h, :w].reshape(h // 2, 2, w // 2, 2).mean((1, 3))
    masque = moy(masque10.astype(np.float32)) > 0.5
    gx, gy = (moy(g) for g in relief.gradient(30))
    gx5, gy5 = (moy(g) for g in relief.gradient(60))
    norme = np.sqrt(1 + gx * gx + gy * gy)
    horiz = np.hypot(gx, gy) + 1e-6
    ux, uy = -gx / horiz, -gy / horiz                # direction de descente
    h5 = np.hypot(gx5, gy5) + 1e-6
    u5x, u5y = -gx5 / h5, -gy5 / h5
    pente = np.degrees(np.arctan(np.hypot(gx, gy)))
    z = moy(relief.lisse(30))
    azim = np.degrees(np.arctan2(u5x, u5y)) % 360

    # Sur-segmentation : petits morceaux compacts qui épousent les changements de forme.
    k = 8.0
    traits = np.stack([gx / norme * k, gy / norme * k, u5x * 1.6, u5y * 1.6, pente / 12], -1).astype(np.float32)
    nb = int(masque.sum() * PIXEL_HA / grain_ha)
    lab = slic(traits, n_segments=nb, compactness=0.9, mask=masque, channel_axis=-1, start_label=1,
               enforce_connectivity=True, convert2lab=False, max_num_iter=8)
    # SLIC peut laisser des étiquettes en plusieurs morceaux : on les sépare.
    lab = _connexe(lab)
    nl = lab.max() + 1
    plat = lab.ravel()
    ok = plat > 0
    poids = np.clip(horiz.ravel(), 0.05, None)
    somme = lambda v: np.bincount(plat[ok], weights=v.ravel()[ok], minlength=nl)
    n = np.bincount(plat[ok], minlength=nl)
    sx, sy = somme(u5x * poids.reshape(z.shape)), somme(u5y * poids.reshape(z.shape))
    sp = somme(pente)
    histo = np.zeros((nl, 36), np.int32)
    np.add.at(histo, (plat[ok], (azim.ravel()[ok] // 10).astype(int) % 36), 1)
    idx = np.arange(1, nl)
    zmin, zmax = ndi.minimum(z, lab, idx), ndi.maximum(z, lab, idx)
    regions: dict[int, Region] = {}
    for i in idx:
        if n[i]:
            regions[int(i)] = Region(int(n[i]), sx[i], sy[i], histo[i].copy(), sp[i] / n[i], zmin[i - 1], zmax[i - 1], None)

    # Courbure des courbes de niveau à l'échelle de ~100 m : positive sur une arête, négative dans un thalweg.
    div = np.gradient(u5x, GRAIN, axis=1) - np.gradient(u5y, GRAIN, axis=0)
    div = ndi.gaussian_filter(np.nan_to_num(div), 1.5) * np.clip(h5 * 2.5, 0, 1)
    saillie = np.degrees(div) * 25                  # degrés de rotation sur ~25 m

    # Liens entre voisins : longueur commune, contraste d'orientation de part et d'autre (à 40 m), saillie, sens.
    s = 2
    for axe in (0, 1):
        a = lab[:-1] if axe == 0 else lab[:, :-1]
        b = lab[1:] if axe == 0 else lab[:, 1:]
        l, c = np.nonzero((a != b) & (a > 0) & (b > 0))
        l2, c2 = (l + 1, c) if axe == 0 else (l, c + 1)
        la, ca = (np.maximum(l - s, 0), c) if axe == 0 else (l, np.maximum(c - s, 0))
        lb, cb = (np.minimum(l2 + s, lab.shape[0] - 1), c2) if axe == 0 else (l2, np.minimum(c2 + s, lab.shape[1] - 1))
        angle = np.degrees(np.arccos(np.clip(ux[la, ca] * ux[lb, cb] + uy[la, ca] * uy[lb, cb], -1, 1)))
        angle *= np.clip(horiz[l, c] * 2.2, 0, 1)
        sail = np.abs(saillie[l, c])
        # frontière franchie dans le sens de la pente ?
        vert = np.abs(uy[l, c]) if axe == 0 else np.abs(ux[l, c])
        for i, j, an, sa, ve in zip(lab[l, c].tolist(), lab[l2, c2].tolist(), angle.tolist(), sail.tolist(), vert.tolist()):
            v = regions[i].voisins.setdefault(j, [0, 0.0, 0.0, 0.0])
            v[0] += 1; v[1] += an; v[2] += sa; v[3] += ve
            regions[j].voisins[i] = v

    # Fusion gloutonne, la moins coûteuse d'abord.
    parent = np.arange(nl)
    version = {i: 0 for i in regions}
    tas = []

    def proposer(i, j):
        c = _cout(regions[i], regions[j], regions[i].voisins[j], surface_max)
        if c < seuil:
            heapq.heappush(tas, (c, i, j, version[i], version[j]))

    for i, r in regions.items():
        for j in r.voisins:
            if i < j:
                proposer(i, j)
    while tas:
        _, i, j, vi, vj = heapq.heappop(tas)
        if i not in regions or j not in regions or version[i] != vi or version[j] != vj:
            continue
        a, b = regions[i], regions.pop(j)
        parent[j] = i
        a.pente = (a.pente * a.n + b.pente * b.n) / (a.n + b.n)
        a.n += b.n; a.vx += b.vx; a.vy += b.vy; a.histo = a.histo + b.histo
        a.zmin, a.zmax = min(a.zmin, b.zmin), max(a.zmax, b.zmax)
        a.voisins.pop(j, None)
        for k2, v in b.voisins.items():
            if k2 == i:
                continue
            o = regions[k2]
            o.voisins.pop(j, None)
            if k2 in a.voisins:
                a.voisins[k2] = [p + q for p, q in zip(a.voisins[k2], v)]
            else:
                a.voisins[k2] = v
            o.voisins[i] = a.voisins[k2]
        version[i] += 1
        for k2 in a.voisins:
            proposer(*sorted((i, k2)))
    for i in range(nl):                              # résout les chaînes de fusion
        r = i
        while parent[r] != r:
            r = parent[r]
        parent[i] = r
    return parent[lab].astype(np.int32)


def _connexe(lab: np.ndarray) -> np.ndarray:
    """Donne une étiquette distincte à chaque composante connexe, en rattachant les miettes."""
    sortie = np.zeros_like(lab)
    suivant = 1
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if sl is None:
            continue
        l, n = ndi.label(lab[sl] == i)
        v = sortie[sl]
        v[l > 0] = l[l > 0] + suivant - 1
        suivant += n
    tailles = np.bincount(sortie.ravel())
    petites = (tailles < 8)[sortie] & (sortie > 0)
    return watershed(np.zeros(lab.shape, np.uint8), np.where(petites, 0, sortie), mask=lab > 0).astype(np.int32)


def ouvrir(lab: np.ndarray, element: np.ndarray) -> np.ndarray:
    """Ouverture morphologique de chaque versant : coupe les bras étroits, garde le morceau principal."""
    sortie = np.zeros_like(lab)
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if sl is None:
            continue
        m = ndi.binary_opening(np.pad(lab[sl] == i, 4), element)[4:-4, 4:-4]
        l, n = ndi.label(m)
        if n:
            k = np.bincount(l.ravel())[1:].argmax() + 1
            sortie[sl][l == k] = i
    return sortie


# ── contours ──

def lisser_etiquettes(lab: np.ndarray, zoom: int, sigma_px: float) -> np.ndarray:
    """Agrandit et arrondit un plan d'étiquettes, sans trou ni recouvrement (chaque pixel choisit le plus proche)."""
    H, W = lab.shape[0] * zoom, lab.shape[1] * zoom
    meilleur = np.full((H, W), 0.0, np.float32)
    sortie = np.zeros((H, W), np.int32)
    total = np.zeros((H, W), np.float32)
    m = int(4 * sigma_px) + 2
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if sl is None:
            continue
        l0, l1 = max(0, sl[0].start * zoom - m), min(H, sl[0].stop * zoom + m)
        c0, c1 = max(0, sl[1].start * zoom - m), min(W, sl[1].stop * zoom + m)
        f = np.zeros((l1 - l0, c1 - c0), np.float32)
        bloc = np.kron(lab[sl] == i, np.ones((zoom, zoom), bool))
        f[sl[0].start * zoom - l0: sl[0].stop * zoom - l0, sl[1].start * zoom - c0: sl[1].stop * zoom - c0] = bloc
        f = ndi.gaussian_filter(f, sigma_px)
        v, s, t = meilleur[l0:l1, c0:c1], sortie[l0:l1, c0:c1], total[l0:l1, c0:c1]
        t += f
        g = f > v
        s[g] = i
        v[g] = f[g]
    sortie[total < 0.5] = 0
    return sortie


def _chaikin(c: np.ndarray, ferme: bool) -> np.ndarray:
    if len(c) < 3:
        return c
    a, b = c[:-1], c[1:]
    q = np.empty((2 * len(a), 2))
    q[0::2], q[1::2] = 0.75 * a + 0.25 * b, 0.25 * a + 0.75 * b
    return np.vstack([q, q[:1]]) if ferme else np.vstack([c[:1], q[1:-1], c[-1:]])


MAX_POINTS = 80


def vectoriser(lab: np.ndarray, transform, tolerance: float, bruts: tuple = ()) -> dict[int, Polygon]:
    """Polygones lissés, à frontières exactement communes entre voisins.

    Une face trop détaillée voit ses contours simplifiés davantage, sans arrondi (`bruts`).
    """
    polys: dict[int, Polygon] = {}
    for g, v in rf.shapes(lab.astype(np.int32), mask=lab > 0, connectivity=4, transform=transform):
        p = shape(g)
        i = int(v)
        if i not in polys or p.area > polys[i].area:
            polys[i] = p
    cles = list(polys)
    contours = unary_union([p.boundary for p in polys.values()])
    contours = linemerge(contours) if contours.geom_type == "MultiLineString" else contours
    arcs = list(contours.geoms) if contours.geom_type.startswith("Multi") else [contours]
    lisses = []
    gros = [polys[i].boundary.buffer(1) for i in bruts]
    for a in arcs:
        simple = any(g.contains(a) for g in gros)
        s = a.simplify(tolerance * 1.3 if simple else tolerance)
        c = np.array(s.coords)
        if len(c) < (4 if a.is_ring else 3):
            s = a.simplify(tolerance / 3)
            c = np.array(s.coords)
        d = c if simple else _chaikin(c, a.is_ring)
        l = shapely.LineString(d)
        lisses.append(l if l.is_simple else s)
    morceaux = list(polygonize(unary_union(lisses)))
    arbre = shapely.STRtree(morceaux)
    sortie: dict[int, Polygon] = {}
    for i in cles:
        p = polys[i]
        coeur = p.buffer(-PAS)
        pt = (coeur if not coeur.is_empty else p).representative_point()
        for k in arbre.query(pt, predicate="within"):
            q = morceaux[k]
            if q.intersection(p).area > 0.6 * p.area:
                sortie[i] = Polygon(q.exterior)
    trop = tuple(i for i, p in sortie.items() if len(p.exterior.coords) > MAX_POINTS and p.area < 1e6)
    if trop and not bruts:
        return vectoriser(lab, transform, tolerance, trop)
    return sortie


def sans_recouvrement(polys: dict[int, Polygon]) -> dict[int, Polygon]:
    """Dernier filet : une face enclavée dans une autre, ou un croisement né du lissage, est retirée de la plus grande."""
    cles = sorted(polys, key=lambda i: polys[i].area)
    for a, i in enumerate(cles):
        for j in cles[a + 1:]:
            if polys[i].intersects(polys[j]) and polys[i].intersection(polys[j]).area > 1:
                d = polys[j].difference(polys[i])
                if isinstance(d, MultiPolygon):
                    d = max(d.geoms, key=lambda q: q.area)
                polys[j] = d
    return polys
