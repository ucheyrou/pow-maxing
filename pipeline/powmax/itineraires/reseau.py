"""Graphe orienté des remontées et des pistes : qui mène où, en combien de temps."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import shape

from ..config import DONNEES, STATIONS, STATIQUE
from .terrain import VERS_L93, Relief, densifier, pivots

BOSSE = 12.0          # m : contre-pente tolérée sur une piste (au-delà, on ne la remonte pas)
LIAISON, LIAISON_MONTEE = 150.0, 15.0
VITESSE = {"verte": 5.0, "bleue": 5.5, "rouge": 5.5, "noire": 4.0, "freeride": 2.2}
PISTE, REMONTEE, LIEN = 0, 1, 2


@dataclass
class Voie:
    """Une remontée ou une piste."""
    id: str
    nom: str | None
    genre: int                      # PISTE ou REMONTEE
    type: str                       # type de remontée, ou difficulté de la piste
    xy: np.ndarray
    z: np.ndarray
    duree: float = 0.0              # s, remontées seulement
    station: str = ""
    ref: str | None = None          # id publié, None pour une liaison absente de pistes.geojson
    noeuds: np.ndarray = field(default_factory=lambda: np.zeros(0, int))
    bouts: list[int] = field(default_factory=list)      # nœuds où une section de piste se termine
    tetes: list[int] = field(default_factory=list)      # nœuds où une section commence


def _lignes(nom: str):
    for f in json.loads((STATIQUE / nom).read_text())["features"]:
        g = shape(f["geometry"])
        for k, l in enumerate(getattr(g, "geoms", [g])):
            if l.geom_type == "LineString" and len(l.coords) > 1:
                yield f["properties"], np.array([c[:2] for c in l.coords])


def _osm(nom: str) -> list[dict]:
    f = DONNEES / "osm" / nom
    return json.loads(f.read_text())["features"] if f.exists() else []


class Reseau:
    def __init__(self, relief: Relief):
        self.relief = relief
        self.voies: list[Voie] = []
        self._charger()
        self._noeuds()
        self._aretes()

    # ── lecture ──
    def _charger(self):
        R = self.relief
        bruts_r = {f["properties"]["feature_id"][:10]: f["properties"] for f in _osm("osk_lifts_linestring.geojson")}
        bruts_p = {f["properties"]["feature_id"][:10]: f for f in _osm("osk_runs_linestring.geojson")}

        def prete(ll, pas):
            x, y = VERS_L93(ll[:, 0], ll[:, 1])
            xy = np.column_stack([x, y])
            if not R.dedans(x, y).all():
                return None
            xy = densifier(xy, pas) if pas else xy
            return xy, R.alt(xy[:, 0], xy[:, 1])

        self.remontee: dict[str, Voie] = {}
        for p, ll in _lignes("remontees.geojson"):
            if p["type"] == "tapis" or p["id"] in self.remontee:
                continue
            if bruts_r.get(p["id"], {}).get("status", "operating") != "operating":
                continue
            q = prete(ll, 0)
            if q is None:
                continue
            xy, z = q
            if z[0] > z[-1]:
                xy, z = xy[::-1], z[::-1]
            v = Voie(p["id"], p.get("nom"), REMONTEE, p["type"], xy, z, 60 * float(p.get("duree_min") or 8), p.get("station", ""), p["id"])
            self.remontee[v.id] = v
            self.voies.append(v)

        vues = set()
        for p, ll in _lignes("pistes.geojson"):
            b = bruts_p.get(p["id"])
            usages = (b["properties"].get("uses") or "downhill") if b else "downhill"
            if "downhill" not in usages and "connection" not in usages:
                continue
            vues.add(p["id"])
            q = prete(ll, 15.0)
            if q is None:
                continue
            libre = b is not None and b["properties"].get("grooming") == "backcountry"
            dif = "freeride" if libre else p.get("difficulte") or "inconnue"
            self.voies.append(Voie(p["id"], p.get("nom") or None, PISTE, dif, *q, station=p.get("station", ""), ref=p["id"]))
        # Petites liaisons skiables qu'OpenSkiMap distingue des pistes.
        for i, b in bruts_p.items():
            pr, g = b["properties"], shape(b["geometry"])
            if i in vues or "Trois Vall" not in (pr.get("ski_area_names") or "") or "connection" not in (pr.get("uses") or ""):
                continue
            q = prete(np.array([c[:2] for c in g.coords]), 15.0) if g.geom_type == "LineString" else None
            if q is not None:
                self.voies.append(Voie(i, pr.get("name"), PISTE, "inconnue", *q))

        # Tracés hors-piste documentés : itinéraires non damés, freeride, ski de randonnée.
        self.documentes: list[dict] = []
        for b in bruts_p.values():
            pr = b["properties"]
            if pr.get("grooming") == "backcountry" or pr.get("difficulty") == "freeride" or "skitour" in (pr.get("uses") or ""):
                if not {"downhill", "skitour"} & set((pr.get("uses") or "").split(",")):
                    continue
                g = shape(b["geometry"])
                for l in getattr(g, "geoms", [g]):
                    q = prete(np.array([c[:2] for c in l.coords]), 10.0)
                    if q is not None and q[1][0] - q[1][-1] > 60:
                        ident = pr["feature_id"][:10]
                        self.documentes.append(dict(id=ident if ident in vues else None, nom=pr.get("name"), xy=q[0], z=q[1], usages=pr.get("uses")))

    # ── nœuds ──
    def _noeuds(self):
        xs, zs, voie, rang = [], [], [], []
        n = 0
        for k, v in enumerate(self.voies):
            pts, z = (v.xy, v.z) if v.genre == PISTE else (v.xy[[0, -1]], v.z[[0, -1]])
            v.noeuds = np.arange(n, n + len(pts))
            n += len(pts)
            xs.append(pts)
            zs.append(z)
            voie += [k] * len(pts)
            rang += range(len(pts))
        self.departs = {}
        for s in STATIONS:
            x, y = VERS_L93(*s.depart[:2])
            xs.append(np.array([[x, y]]))
            zs.append(self.relief.alt([x], [y]))
            voie.append(-1)
            rang.append(0)
            self.departs[s.id] = n
            n += 1
        self.xy, self.z = np.vstack(xs), np.concatenate(zs).astype(float)
        self.voie, self.rang = np.array(voie), np.array(rang)
        self.n = n
        self.r, self.c = self.relief.rc(self.xy[:, 0], self.xy[:, 1])

    def est_bas(self, i):      # départ d'une remontée
        return self.voie[i] >= 0 and self.voies[self.voie[i]].genre == REMONTEE and self.rang[i] == 0

    # ── arêtes ──
    def _aretes(self):
        E: dict[tuple[int, int], tuple[float, int, int]] = {}

        def ajouter(a, b, cout, genre, ref):
            if a != b and ((a, b) not in E or E[(a, b)][0] > cout):
                E[(a, b)] = (float(cout), genre, ref)

        def lien(a, b, dmax=LIAISON, haut=LIAISON_MONTEE, bas=35.0):
            """Liaison à pied ou en poussant sur les bâtons, si le terrain entre les deux le permet."""
            d = float(np.hypot(*(self.xy[b] - self.xy[a])))
            dz = self.z[b] - self.z[a]
            if d > dmax or dz > haut or dz < -bas:
                return
            if d > 25:
                p = densifier(np.vstack([self.xy[a], self.xy[b]]), 5)
                r, c = self.relief.rc(p[:, 0], p[:, 1])
                h = self.relief.z[r, c]
                if h.max() > self.z[a] + haut + 3 or h.min() < min(self.z[a], self.z[b]) - 15 or np.percentile(self.relief.pente[r, c], 90) > 33:
                    return
            ajouter(a, b, d / 1.2 + 12 * max(0, dz) + 8, LIEN, -1)

        pistes = [k for k, v in enumerate(self.voies) if v.genre == PISTE]
        rem = [k for k, v in enumerate(self.voies) if v.genre == REMONTEE]
        for k in rem:
            v = self.voies[k]
            ajouter(v.noeuds[0], v.noeuds[1], max(v.duree, 60), REMONTEE, k)

        for k in pistes:
            v = self.voies[k]
            vit = VITESSE.get(v.type, 5.0)
            d = np.hypot(*np.diff(v.xy, axis=0).T)
            plate = np.ptp(v.z) < BOSSE
            piv = pivots(v.z, BOSSE)
            for a, b in zip(piv[:-1], piv[1:]):
                descend = plate or v.z[b] <= v.z[a]
                deb, fin = (a, b) if descend else (b, a)
                v.tetes.append(v.noeuds[deb])
                v.bouts.append(v.noeuds[fin])
                for i in range(a, b):
                    i0, i1 = (i, i + 1) if descend else (i + 1, i)
                    for s, t in ((i0, i1), (i1, i0)) if plate else ((i0, i1),):
                        dz = v.z[t] - v.z[s]
                        lent = -dz / max(d[i], 1) < .02
                        ajouter(v.noeuds[s], v.noeuds[t], d[i] / (2.2 if lent else vit) + 10 * max(0, dz), PISTE, k)
            if plate:
                v.tetes.append(v.noeuds[-1])
                v.bouts.append(v.noeuds[0])

        idx = np.concatenate([self.voies[k].noeuds for k in pistes])
        arbre = cKDTree(self.xy[idx])
        # Croisements : au plus trois passages par zone de contact, pour ne pas fabriquer d'escalier montant.
        contacts = defaultdict(list)
        for a, b in idx[arbre.query_pairs(20.0, output_type="ndarray")]:
            if self.voie[a] != self.voie[b]:
                a, b = (a, b) if self.voie[a] < self.voie[b] else (b, a)
                contacts[(self.voie[a], self.voie[b])].append((a, b, float(np.hypot(*(self.xy[a] - self.xy[b])))))
        for liste in contacts.values():
            liste.sort()
            zones, cour = [], [liste[0]]
            for p in liste[1:]:
                if p[0] - cour[-1][0] > 4:
                    zones.append(cour)
                    cour = []
                cour.append(p)
            zones.append(cour)
            for zone in zones:
                par_a = {}
                for p in zone:
                    if p[0] not in par_a or p[2] < par_a[p[0]][2]:
                        par_a[p[0]] = p
                z = list(par_a.values())
                for a, b, d in (min(z, key=lambda p: p[2]), z[0], z[-1]):
                    for s, t in ((a, b), (b, a)):
                        dz = self.z[t] - self.z[s]
                        if dz <= 3 and dz >= -8:
                            ajouter(s, t, d / 2 + 2 + 10 * max(0, dz), LIEN, -1)

        def voisins(i, rayon, nb=6):
            """Pour chaque piste proche du nœud i, son nœud le plus proche."""
            proche = {}
            for j in idx[arbre.query_ball_point(self.xy[i], rayon)]:
                if self.voie[j] == self.voie[i]:
                    continue
                d = float(np.hypot(*(self.xy[j] - self.xy[i])))
                if d < proche.get(self.voie[j], (9e9, 0))[0]:
                    proche[self.voie[j]] = (d, j)
            return [j for _, j in sorted(proche.values())[:nb]]

        for k in pistes:
            v = self.voies[k]
            for i in v.bouts:
                for j in voisins(i, LIAISON):
                    lien(i, j)
            for i in v.tetes:
                for j in voisins(i, 80.0):
                    lien(j, i, 80.0, 8.0)
        tetes = np.array([i for k in pistes for i in self.voies[k].tetes])
        arbre_t = cKDTree(self.xy[tetes])
        bas = np.array([self.voies[k].noeuds[0] for k in rem])
        arbre_b = cKDTree(self.xy[bas])
        for k in rem:
            b, h = self.voies[k].noeuds
            for j in voisins(b, LIAISON, 8):
                lien(j, b)
            for j in voisins(h, LIAISON, 8):
                lien(h, j)
            for j in tetes[arbre_t.query_ball_point(self.xy[h], LIAISON)]:
                lien(h, j)
            for j in bas[arbre_b.query_ball_point(self.xy[h], 250.0)]:
                lien(h, j, 250.0)
            for j in bas[arbre_b.query_ball_point(self.xy[b], 200.0)]:
                lien(b, j, 200.0)
        for s, i in self.departs.items():
            for j in bas[arbre_b.query_ball_point(self.xy[i], 600.0)]:
                lien(i, j, 600.0, 45.0, 60.0)
                lien(j, i, 600.0, 45.0, 60.0)
            for j in voisins(i, 300.0, 10):
                lien(i, j, 300.0, 20.0, 60.0)
                lien(j, i, 300.0, 20.0, 60.0)

        ab = np.array(list(E))
        val = list(E.values())
        self.ea, self.eb = ab[:, 0], ab[:, 1]
        self.ec = np.array([v[0] for v in val])
        self.eg = np.array([v[1] for v in val])
        self.er = np.array([v[2] for v in val])
        self.E = E
        libres = [k for k in pistes if self.voies[k].type == "freeride"]
        self.e_libre = (self.eg == PISTE) & np.isin(self.er, libres)
        self.libre = np.isin(self.voie, libres)
        self._cache: dict = {}
        self._retours()

    def _matrice(self, garde):
        return csr_matrix((self.ec[garde], (self.ea[garde], self.eb[garde])), shape=(self.n, self.n))

    def depuis(self, station: str, sans: frozenset = frozenset()):
        """Durée (s) et prédécesseurs depuis le front de neige, en évitant certaines remontées (ids)."""
        cle = (station, sans)
        if cle not in self._cache:
            interdits = [k for k, v in enumerate(self.voies) if v.genre == REMONTEE and v.id in sans]
            # Un itinéraire non damé n'est jamais un simple chemin de liaison.
            g = self._matrice(~((self.eg == REMONTEE) & np.isin(self.er, interdits)) & ~self.e_libre)
            self._cache[cle] = dijkstra(g, indices=self.departs[station], return_predecessors=True)
        return self._cache[cle]

    def _retours(self):
        """Depuis chaque nœud, durée à ski jusqu'à la première remontée utile (ou au front de neige)."""
        d0 = [np.isfinite(dijkstra(self._matrice(slice(None)).T.tocsr(), indices=i)) for i in self.departs.values()]
        rentre = np.sum(d0, axis=0) >= len(d0) - 1        # d'où l'on regagne les stations (Orelle village n'a pas de piste)
        self.rentre = rentre
        buts = [v.noeuds[0] for v in self.voies if v.genre == REMONTEE and rentre[v.noeuds[0]]]
        self.buts = np.array(buts)
        g = self._matrice(self.eg != REMONTEE).T.tocsr()
        d, pred, src = dijkstra(g, indices=self.buts, min_only=True, return_predecessors=True)
        self.retour_s, self.retour_but, self.retour_suiv = d, src, pred

    def chemin(self, pred, fin: int) -> list[int]:
        out = [fin]
        while pred[out[-1]] >= 0:
            out.append(int(pred[out[-1]]))
        return out[::-1]

    def troncons(self, chemin: list[int]) -> list[dict]:
        """Regroupe un chemin en segments : remontées et pistes. Les liaisons se fondent dans le segment qui suit."""
        segs, attente = [], []
        for a, b in zip(chemin[:-1], chemin[1:]):
            cout, genre, ref = self.E[(a, b)]
            if genre == LIEN:
                attente += [self.xy[a], self.xy[b]]
            elif genre == REMONTEE:
                v = self.voies[ref]
                if attente and segs and segs[-1]["genre"] == PISTE:
                    segs[-1]["xy"] += attente
                    segs.append(dict(genre=REMONTEE, voie=v, xy=list(v.xy), s=cout))
                else:
                    segs.append(dict(genre=REMONTEE, voie=v, xy=list(v.xy), s=cout, acces=list(attente)))
                attente = []
            else:
                v = self.voies[ref]
                if segs and segs[-1]["genre"] == PISTE and segs[-1]["voie"] is v and not attente:
                    segs[-1]["xy"].append(self.xy[b])
                else:
                    segs.append(dict(genre=PISTE, voie=v, xy=attente + [self.xy[a], self.xy[b]], s=0))
                attente = []
        if attente:
            if segs and segs[-1]["genre"] == PISTE:
                segs[-1]["xy"] += attente
            else:
                segs.append(dict(genre=LIEN, voie=None, xy=attente, s=0))
        # Les passages de quelques mètres sur une piste croisée n'ont pas à apparaître.
        out = []
        for s in segs:
            s["xy"] = np.array(s["xy"])
            lg = np.hypot(*np.diff(s["xy"], axis=0).T).sum()
            prec = out[-1] if out else None
            if prec and prec["genre"] == PISTE and s["genre"] == PISTE:
                lp = np.hypot(*np.diff(prec["xy"], axis=0).T).sum()
                meme = s["voie"].id == prec["voie"].id or (s["voie"].nom and s["voie"].nom == prec["voie"].nom)
                if meme or lg < 70 or lp < 70:
                    prec["xy"] = np.vstack([prec["xy"], s["xy"]])
                    if lg > lp:
                        prec["voie"] = s["voie"]
                    continue
            out.append(s)
        return out
