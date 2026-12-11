"""Faces à skier : sélection, mesures, noms, écriture de faces.geojson."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import rasterio
import rasterio.features as rf
import shapely
from scipy import ndimage as ndi
from shapely.geometry import Point, Polygon, mapping, shape
from shapely.ops import unary_union

from ..config import ORIENTATIONS, STATIONS
from . import noms, segmentation as seg
from .commun import (VERS_L93_DE_3857, VERS_WGS, collection, coords6, ecrire_json, en_l93, en_wgs, entite,
                     lire_entites, slug)
from .lignes import Ligne
from .relief import BLOC, PAS, Relief

IDS = [s.id for s in STATIONS]

# Exutoires des bassins : (lon, lat, étiquette). 1–5 = stations, 6 = hors domaine.
EXUTOIRES = [
    (6.575, 45.452, 1), (6.700, 45.420, 6),       # Doron de Bozel (Saint-Bon) ; Doron de Pralognan, hors domaine
    (6.562, 45.447, 2),                           # Doron des Allues
    (6.489, 45.430, 3),                           # Doron de Belleville
    (6.545, 45.301, 4), (6.5375, 45.309, 7),      # cirque de Val Thorens ; vallon du Lou, partagé plus bas
    (6.480, 45.210, 5), (6.640, 45.200, 6),       # Arc, sous Orelle ; Arc vers Modane
]
MAX_MONTEE = 150          # m de montée à pied jusqu'à l'entrée
MAX_APPROCHE = 1600       # m d'approche
ALT_MIN = 1600
FORET_MAX = 0.12           # part de forêt fermée tolérée (le test final exige 15 %)
FACES_MAX, PLANCHER = 178, 26
PENTE_DOUCE = 34.0         # pente_p90 sous laquelle une face compte comme modérée


@dataclass
class Contexte:
    relief: Relief
    remontees: list[Ligne]
    pistes: list[Ligne]
    acces_dist: np.ndarray       # grille 30 m
    acces_montee: np.ndarray
    sortie_dist: np.ndarray
    sortie_montee: np.ndarray
    bassins: np.ndarray          # grille 30 m, 1–6
    descente: np.ndarray         # grille 30 m : montée nécessaire pour atteindre le pixel, descentes libres

    @classmethod
    def preparer(cls, relief: Relief, remontees, pistes) -> "Contexte":
        forme = relief.z30.shape
        sommets, bas, pis = (np.zeros(forme, bool) for _ in range(3))

        def poser(m, xy):
            l, c = relief.lc(xy[:, 0], xy[:, 1])
            l, c = (np.round(l).astype(int) // BLOC, np.round(c).astype(int) // BLOC)
            ok = (l >= 0) & (l < forme[0]) & (c >= 0) & (c < forme[1])
            m[l[ok], c[ok]] = True

        for r in remontees:
            xy = np.array(r.l93.coords)
            if r.props["type"] != "tapis":
                poser(sommets, xy[-1:])
                if r.props["alt_bas"] > 1000:            # on ne redescend pas skier jusqu'à Orelle village
                    poser(bas, xy[:1])
        for p in pistes:
            poser(pis, shapely.get_coordinates(p.l93.segmentize(15)))
        villages = np.zeros(forme, bool)
        poser(villages, en_l93(np.array([s.depart[:2] for s in STATIONS if s.id != "orelle"] + [(6.666, 45.4085), (6.505, 45.381), (6.5075, 45.395)])))
        acces = relief.cheminement(sommets | pis, limite=4500)
        sortie = relief.cheminement(pis | bas | villages, inverse=True, limite=9000)
        descente = relief.cheminement(sommets | pis, cout_montee=40, limite=40 * MAX_MONTEE + 5000)
        bassins = relief.bassins(EXUTOIRES)
        # Vallon du Lou : rive gauche (la Masse) aux Menuires, rive droite (Boismint, Caron) à Val Thorens.
        l, c = np.nonzero(bassins == 7)
        x, y = relief.xy(l * BLOC + 1, c * BLOC + 1)
        fil = en_l93(np.array([(6.514, 45.262), (6.524, 45.270), (6.5335, 45.283), (6.5325, 45.2935), (6.539, 45.3005), (6.5375, 45.309)]))
        bassins[l, c] = np.where(x < np.interp(y, fil[:, 1], fil[:, 0]), 3, 4)
        return cls(relief, remontees, pistes, *acces, *sortie, bassins, descente[1])

    def bassin(self, l10, c10):
        h, w = self.bassins.shape
        return self.bassins[np.clip(np.asarray(l10) // BLOC, 0, h - 1), np.clip(np.asarray(c10) // BLOC, 0, w - 1)]


def disque(k):
    y, x = np.ogrid[-k:k + 1, -k:k + 1]
    return x * x + y * y <= k * k + 1


def masque_skiable(ctx: Contexte, pmin: float = 21, pmax: float = 46, ouverture: int = 4) -> np.ndarray:
    r = ctx.relief
    gx, gy = r.gradient(40)
    p = np.degrees(np.arctan(np.hypot(gx, gy)))
    joignable = np.isfinite(ctx.descente) & (ctx.descente <= MAX_MONTEE) & (ctx.bassins > 0) & (ctx.bassins < 6)
    joignable = r.agrandir(joignable, False)
    m = (p > pmin) & (p < pmax) & (r.z > ALT_MIN) & joignable
    interdits = [shape(f["geometry"]) for f in lire_entites("ign_zone_d_habitation.json") if "olygon" in f["geometry"]["type"]]
    if interdits:
        interdits = [shapely.transform(g, en_l93) for g in interdits]
        m &= ~rf.geometry_mask([mapping(g) for g in interdits], r.z.shape, r.transform, invert=True)
    m &= ~r.foret
    m = ndi.binary_closing(m, iterations=3) & ~r.foret
    m = ndi.binary_opening(m, disque(ouverture))
    # bouche les petits trous (replats, rochers isolés de moins d'un hectare)
    trous, n = ndi.label(~m)
    tailles = np.bincount(trous.ravel())
    m |= (tailles < 120)[trous] & (trous > 0) & (r.pente_lisse < 60)
    return m


# ── mesures ──

class Mesure:
    """Pixels d'une face (grille à 10 m) et leurs statistiques."""

    def __init__(self, ctx: Contexte, poly: Polygon):
        r = ctx.relief
        t = r.transform
        x0, y0, x1, y1 = poly.bounds
        self.c0, self.l0 = max(0, int((x0 - t.c) / PAS) - 1), max(0, int((t.f - y1) / PAS) - 1)
        self.c1, self.l1 = min(r.z.shape[1], int((x1 - t.c) / PAS) + 2), min(r.z.shape[0], int((t.f - y0) / PAS) + 2)
        self.fen = (slice(self.l0, self.l1), slice(self.c0, self.c1))
        tr = t * rasterio.Affine.translation(self.c0, self.l0)
        self.m = rf.geometry_mask([mapping(poly)], (self.l1 - self.l0, self.c1 - self.c0), tr, invert=True)
        self.poly = poly
        l, c = np.nonzero(self.m)
        self.l, self.c = l + self.l0, c + self.c0
        self.z = r.z[self.l, self.c]
        self.pente = r.pente[self.l, self.c]
        gx, gy = r.gradient(30)
        self.gx, self.gy = gx[self.l, self.c], gy[self.l, self.c]
        az = r.orientation(self.gx, self.gy)
        a = np.radians(az)
        poids = np.hypot(self.gx, self.gy)
        self.az = float(np.degrees(np.arctan2((np.sin(a) * poids).sum(), (np.cos(a) * poids).sum())) % 360)
        self.coherence = float((seg._ecart(az, self.az) <= 45).mean())
        self.alt_min, self.alt_max = float(self.z.min()), float(self.z.max())
        self.ha = poly.area / 1e4
        self.foret = float(r.foret[self.l, self.c].mean())
        self.ctx = ctx

    @property
    def denivele(self):
        return self.alt_max - self.alt_min

    @property
    def pente_mediane(self):
        return float(np.median(self.pente))

    def p90(self):
        return float(np.percentile(self.pente, 90))

    def grille30(self, g):
        h, w = g.shape
        return g[np.minimum(self.l // BLOC, h - 1), np.minimum(self.c // BLOC, w - 1)]

    def entree(self):
        """Meilleur point d'entrée : haut de la face, atteignable. None si la face n'est pas desservie."""
        d, m = self.grille30(self.ctx.acces_dist), self.grille30(self.ctx.acces_montee)
        haut = self.z >= self.alt_max - max(60, 0.30 * self.denivele)
        ok = haut & (d <= MAX_APPROCHE) & (m <= MAX_MONTEE + 10)
        if not ok.any():
            return None
        bord = self.m & ~ndi.binary_erosion(self.m, iterations=2)
        sur_bord = bord[self.l - self.l0, self.c - self.c0]
        # cohérent avec un départ par le haut : on préfère haut, peu de montée, pas de mur
        score = (self.alt_max - self.z) * 1.6 + m * 1.2 + d * 0.06 + np.clip(self.pente - 38, 0, None) * 4 + np.where(sur_bord, 0, 40)
        k = int(np.argmin(np.where(ok, score, np.inf)))
        return k, float(d[k]), float(m[k])

    def sortie(self):
        d, m = self.grille30(self.ctx.sortie_dist), self.grille30(self.ctx.sortie_montee)
        bas = self.z <= self.alt_min + max(30, 0.12 * self.denivele)
        bord = self.m & ~ndi.binary_erosion(self.m, iterations=2)
        sur_bord = bord[self.l - self.l0, self.c - self.c0]
        score = np.where(np.isfinite(m), m * 2 + d * 0.03, 1e5) + (self.z - self.alt_min) * 0.8 + np.where(sur_bord, 0, 40)
        k = int(np.argmin(np.where(bas, score, np.inf)))
        return k, float(d[k]), float(m[k])


def valable(me: Mesure) -> str | None:
    """Motif de rejet, ou None si c'est une bonne face."""
    if not 5 <= me.ha <= 80:
        return "surface"
    if me.denivele < 150:
        return "denivele"
    if not 24 <= me.pente_mediane <= 42:
        return "pente"
    if me.coherence < 0.70:
        return "orientation"
    p = me.poly
    if 4 * np.pi * p.area / p.length**2 < 0.14 or p.buffer(-35).area < 0.12 * p.area:
        return "forme"
    if p.area / p.convex_hull.area < 0.62:
        return "decoupee"
    if me.alt_max < 1950:
        return "basse"
    if me.entree() is None:
        return "acces"
    s = me.sortie()
    if not (s[2] <= 60 and s[1] <= 8000):
        return "sortie"
    if me.foret > FORET_MAX:
        return "foret"
    return None


def _zones(nom: str, garder) -> list[tuple[dict, object]]:
    z = []
    for f in lire_entites(nom):
        if garder(f["properties"]):
            g = shapely.transform(shapely.force_2d(shape(f["geometry"])), en_l93)
            z.append((f["properties"], g if g.is_valid else g.buffer(0)))
    return z


def horizon(relief: Relief, x: float, y: float) -> list[float]:
    """Hauteur angulaire du relief tous les 10° d'azimut vrai, jusqu'à 8 km."""
    l0, c0 = (float(v) for v in relief.lc(x, y))
    z0 = ndi.map_coordinates(relief.z, [[l0], [c0]], order=1)[0] + 1.5
    d = np.concatenate([np.arange(20, 500, 10), np.arange(500, 8001, 20)])
    sortie = []
    for az in range(0, 360, 10):
        a = np.radians(az - relief.convergence)
        z = ndi.map_coordinates(relief.z, [l0 - np.cos(a) * d / PAS, c0 + np.sin(a) * d / PAS], order=1, mode="constant", cval=-1e4)
        ang = np.degrees(np.arctan2(z - z0 - d * d / (2 * 6371000) * 0.87, d))
        sortie.append(round(max(0.0, float(ang.max())), 1))
    return sortie


def piege(ctx: Contexte, me: Mesure) -> float:
    """0–1 : barres dans ou sous la face, goulets, arrivée brutale ou ravin en bas, pente raide qui la domine."""
    r = ctx.relief
    m = 30
    l0, l1 = max(0, me.l0 - m), min(r.z.shape[0], me.l1 + m)
    c0, c1 = max(0, me.c0 - m), min(r.z.shape[1], me.c1 + m)
    f = np.zeros((l1 - l0, c1 - c0), bool)
    f[me.l0 - l0: me.l1 - l0, me.c0 - c0: me.c1 - c0] = me.m
    z, p = r.z[l0:l1, c0:c1], r.pente[l0:l1, c0:c1]
    seuil_bas = me.alt_min + 0.35 * me.denivele
    # zone d'arrêt : moins de 200 m sous la face
    dist, (il, ic) = ndi.distance_transform_edt(~f, return_indices=True)
    zbord = z[il, ic]
    dessous = (dist > 0) & (dist <= 20) & (z < zbord) & (zbord < seuil_bas)
    barres_dedans = float((p[f] > 50).mean())
    barres_dessous = float((p[dessous] > 50).mean()) if dessous.any() else 0.0
    barre = min(1.0, barres_dedans / 0.05) * 0.6 + min(1.0, barres_dessous / 0.04) * 0.6
    # goulets : fort resserrement des lignes de pente (forme en creux) dans la face
    gx, gy = r.gradient(30)
    gx, gy = gx[l0:l1, c0:c1], gy[l0:l1, c0:c1]
    n = np.hypot(gx, gy) + 1e-6
    ux, uy = -gx / n, -gy / n
    div = np.gradient(ux, PAS, axis=1) - np.gradient(uy, PAS, axis=0)
    creux = (div < -0.010) & (p > 27)
    goulet = min(1.0, float(creux[f].mean()) / 0.16)
    # arrivée : replat brutal (la pente casse de plus de 18° en 100 m) ou versant opposé qui remonte (ravin)
    bas = f & (z < seuil_bas) & (dist_interieure(f) <= 6)
    pl = r.pente_lisse[l0:l1, c0:c1]
    proche = dessous & (dist <= 12)
    arrivee = 0.0
    if bas.any() and proche.any():
        rupture = float(np.median(pl[bas]) - np.median(pl[proche]))
        arrivee = float(np.clip((rupture - 6) / 14, 0, 1))
    face_az = np.radians(me.az - r.convergence)
    oppose = (dist > 3) & (dist <= 20) & (zbord < seuil_bas) & (pl > 15) & (ux * np.sin(face_az) + uy * np.cos(face_az) < -0.3)
    alentour = (dist > 3) & (dist <= 20) & (zbord < seuil_bas)
    ravin = min(1.0, float(oppose[alentour].mean()) / 0.3) if alentour.any() else 0.0
    # pente raide qui domine la face : une face douce peut recevoir l'avalanche partie d'au-dessus
    zhaut = me.alt_max - 0.35 * me.denivele
    dessus = (dist > 0) & (dist <= 20) & (z > zbord) & (zbord > zhaut)
    domine = min(1.0, float((p[dessus] >= 33).mean()) / 0.5) * min(1.0, dessus.sum() / 150) if dessus.any() else 0.0
    v = 1 - (1 - min(barre, 0.9)) * (1 - 0.4 * domine) * (1 - 0.45 * goulet) * (1 - 0.3 * arrivee) * (1 - 0.45 * ravin)
    return round(float(np.clip(v, 0, 1)), 2)


def dist_interieure(f):
    return ndi.distance_transform_edt(f)


CARDINAUX = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}


def lire_c2c() -> list[dict]:
    liste = []
    for q in lire_entites_brutes("c2c_itineraires.json"):
        pt = q.get("point_3857")
        if pt:
            q["xy"] = VERS_L93_DE_3857(*pt)
            liste.append(q)
    return liste


def lire_entites_brutes(nom):
    import json
    from .commun import OSM
    return json.loads((OSM / nom).read_text())


def c2c_proches(itineraires, me: Mesure, secteur: str) -> list[dict]:
    s = slug(secteur)
    mots = [w for w in s.split("-") if len(w) > 3 and w not in ("pointe", "mont", "sommet", "aiguille", "croix", "dent", "cime", "crete", "grand", "petit", "petite")]
    retenus = []
    for q in itineraires:
        d = me.poly.distance(Point(q["xy"]))
        nomme = bool(mots) and all(w in slug(q["titre"]) for w in mots)
        if not (d < 350 or (nomme and d < 2500)):
            continue
        oris = [CARDINAUX[o] for o in (q.get("orientations") or []) if o in CARDINAUX]
        if oris:
            if min(seg._ecart(o, me.az) for o in oris) > 50:
                continue
        elif not nomme:
            continue
        if q.get("alt_max") and not me.alt_min - 50 <= q["alt_max"] <= me.alt_max + 350:
            continue
        retenus.append((d - 1500 * nomme, q))
    retenus.sort(key=lambda t: t[0])
    vus, sortie = set(), []
    for _, q in retenus:
        if q["id"] not in vus:
            vus.add(q["id"])
            sortie.append(dict(id=q["id"], titre=q["titre"], cotation=q.get("cotation_ski"), url=q["url"]))
    return sortie[:3]


def _morceaux(lab: np.ndarray) -> np.ndarray:
    """Coupe les bras étroits et jette les miettes (moins de 4 ha)."""
    lab = seg.ouvrir(lab, disque(3))
    lab[(np.bincount(lab.ravel()) < 4 / seg.PIXEL_HA)[lab]] = 0
    return lab


def construire(ctx: Contexte, dire=print) -> list[dict]:
    r = ctx.relief
    # 1. Les pentes modérées d'abord : les moins dangereuses quand le risque est marqué.
    masque = masque_skiable(ctx, 19.5, 31)
    doux = _morceaux(seg.decouper(r, masque, surface_max=60))
    garde = np.zeros_like(doux)
    for i, p in seg.vectoriser(seg.lisser_etiquettes(doux, 2, 4.0), r.transform, 22).items():
        me = Mesure(ctx, p)
        if me.p90() < PENTE_DOUCE - 0.3 and valable(me) is None:
            garde[doux == i] = i
    dire(f"{len(np.unique(garde)) - 1} versants modérés")
    # 2. Puis tout le reste du terrain à ski.
    reste = masque_skiable(ctx, 21, 46) & ~np.pad(garde.repeat(2, 0).repeat(2, 1) > 0, [(0, r.z.shape[k] - 2 * garde.shape[k]) for k in (0, 1)])
    lab = seg.decouper(r, ndi.binary_opening(reste, disque(4)))
    dire(f"{len(np.unique(lab)) - 1} versants bruts")
    lab = _morceaux(lab)
    lab20 = np.where(garde > 0, garde + lab.max(), lab)
    lab10 = seg.lisser_etiquettes(lab20, 2, 4.0)
    lab10[r.z[: lab10.shape[0], : lab10.shape[1]] < ALT_MIN + 15] = 0      # l'arrondi ne doit pas déborder vers le bas
    polys = seg.vectoriser(lab10, r.transform, 22)
    dire(f"{len(polys)} contours")
    mesures, rejets = [], {}
    for p in polys.values():
        me = Mesure(ctx, p)
        motif = valable(me)
        if motif:
            rejets[motif] = rejets.get(motif, 0) + 1
        else:
            mesures.append(me)
    dire(f"rejets : {rejets}")
    return ecrire(ctx, mesures, dire)


def _retenir(fiches: list[dict]) -> list[dict]:
    """Garde les FACES_MAX plus belles, sans descendre sous PLANCHER par station ni sacrifier les pentes modérées."""
    def note(f):
        me, p = f["me"], f["props"]
        return (min(me.denivele, 500) / 500 + min(me.ha, 40) / 40 + me.poly.area / me.poly.convex_hull.area
                + np.clip((p["alt_moy"] - 1800) / 800, -0.5, 0.6) - 2 * p["part_piste"] - 0.5 * p["piege_terrain"]
                - max(0, p["pente_p90"] - 48) / 25 + 0.7 * (p["pente_p90"] < PENTE_DOUCE)
                + 0.5 * (f["station"] == "courchevel") + 0.35 * (p["orientation"] in ("N", "NE", "S", "SE")))

    fiches = sorted(fiches, key=note)
    reste = {s: sum(f["station"] == s for f in fiches) for s in IDS}
    trop = len(fiches) - FACES_MAX
    garde = []
    for f in fiches:
        if trop > 0 and reste[f["station"]] > PLANCHER:
            trop -= 1
            reste[f["station"]] -= 1
        else:
            garde.append(f)
    return sorted(garde, key=lambda f: (f["ct"].x, f["ct"].y))


def ecrire(ctx: Contexte, mesures: list[Mesure], dire) -> list[dict]:
    r = ctx.relief
    polys = seg.sans_recouvrement({i: me.poly for i, me in enumerate(mesures)})
    mesures = [me if polys[i] is me.poly else Mesure(ctx, polys[i]) for i, me in enumerate(mesures)]
    mesures = [me for me in mesures if valable(me) is None]
    lignes_pistes = [(p.props, p.l93) for p in ctx.pistes]
    tampon = unary_union([l.buffer(40) for _, l in lignes_pistes])
    glaciers = unary_union([g for _, g in _zones("ign_surface_hydrographique.json", lambda p: p["nature"] == "Glacier, névé")])
    protege = _zones("ign_parc_ou_reserve.json", lambda p: p["nature"] in ("Réserve naturelle", "Arrêté de protection")
                     or p.get("toponyme") == "Parc National de la Vanoise")
    itin = lire_c2c()
    fiches = []
    for me in mesures:
        part = me.poly.intersection(tampon).area / me.poly.area
        if part > 0.5:
            continue
        b = np.bincount(ctx.bassin(me.l, me.c), minlength=7)
        bassin = int(b.argmax())
        if bassin in (0, 6) or (IDS[bassin - 1] == "orelle" and me.alt_min < 2230):
            continue
        ke, de, meh = me.entree()
        ks, ds, ms = me.sortie()
        ct = me.poly.centroid if me.poly.contains(me.poly.centroid) else me.poly.representative_point()
        pt = lambda k: (lambda xy: [*coords6(VERS_WGS(*xy)), round(float(me.z[k]))])(r.xy(me.l[k], me.c[k]))
        zone = None
        for p, g in protege:
            if me.poly.intersection(g).area > 0.05 * me.poly.area:
                zone = {"Réserve naturelle": "Réserve naturelle du Plan de Tuéda", "Parc national": "Cœur du Parc national de la Vanoise"}.get(
                    p["nature"], f"Arrêté de protection : {p.get('toponyme')}")
        station = IDS[bassin - 1]
        fiches.append(dict(me=me, ct=ct, station=station, props=dict(
            id="", nom="", station=station, secteur="",
            orientation=ORIENTATIONS[int(((me.az + 22.5) % 360) // 45)], orientation_deg=round(me.az),
            alt_min=round(me.alt_min), alt_max=round(me.alt_max), alt_moy=round(float(me.z.mean())), denivele=round(me.alt_max) - round(me.alt_min),
            pente_moy=round(float(me.pente.mean()), 1), pente_p90=round(me.p90(), 1), pente_max=round(float(me.pente.max()), 1),
            surface_ha=round(me.ha, 1), centre=coords6(VERS_WGS(ct.x, ct.y)), entree=pt(ke), sortie=pt(ks),
            glacier=bool(me.poly.intersection(glaciers).area > 0.1 * me.poly.area), zone_protegee=zone,
            part_piste=round(part, 2), pistes=[p["id"] for p, l in lignes_pistes if l.intersection(me.poly).length > 60],
            piege_terrain=piege(ctx, me), horizon=horizon(r, ct.x, ct.y), c2c=[])))
    dire(f"{len(fiches)} faces mesurées")
    fiches = _retenir(fiches)
    noms.nommer(ctx, fiches)
    for f in fiches:
        f["props"]["c2c"] = c2c_proches(itin, f["me"], f["props"]["secteur"])
    fiches.sort(key=lambda f: (IDS.index(f["station"]), f["props"]["nom"]))
    entites = [entite(mapping(shapely.transform(f["me"].poly, lambda a: np.round(en_wgs(a), 6))), f["props"]) for f in fiches]
    for e in entites:                                   # contours orientés selon la norme GeoJSON
        p = shape(e["geometry"])
        e["geometry"] = mapping(shapely.geometry.polygon.orient(p))
    ecrire_json("faces.geojson", collection(entites))
    return entites
