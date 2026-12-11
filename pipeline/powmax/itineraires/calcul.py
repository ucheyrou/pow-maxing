"""Pour une face : comment y aller, par où descendre, comment rentrer."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from rasterio import features as rf
from rasterio.transform import Affine
from scipy import ndimage as ndi
from shapely.geometry import LineString, Point, shape
from shapely.prepared import prep

from . import textes
from .grille import Fenetre, eloignement_bord, penibilite
from .reseau import PISTE, REMONTEE, Reseau
from .terrain import PAS, VERS_WGS, Relief, en_l93, denivele_positif, densifier, lisser, longueur, pivots

MENTION = "Tracé calculé, non vérifié sur le terrain."
PENTE_MAX = 45.0
SEUILS_RAIDE = (30, 35, 40)


@dataclass(frozen=True)
class Limites:
    """Ce qu'on accepte d'une approche et d'un retour, hors de la face elle-même."""
    marge: float                # m autour de la face où l'on cherche un chemin
    approche: float             # m de longueur
    retour: float
    montees: tuple[float, ...]  # m de montée à pied pour l'approche, essayés dans l'ordre
    montee_retour: float
    raide: dict[int, float]     # mètres cumulés tolérés au-dessus de chaque pente (SEUILS_RAIDE)


HABITUELLES = Limites(1400.0, 2000.0, 2500.0, (150.0, 200.0), 80.0, {30: 400.0, 35: 60.0, 40: 10.0})
# Quand rien d'autre ne mène à la face : plus long, plus raide ou plus à pied. L'accès est alors annoncé « engagé ».
ENGAGEES = Limites(2500.0, 3500.0, 3500.0, (300.0,), 150.0, {30: 1500.0, 35: 400.0, 40: 100.0})
# Dans la face, on cherche la ligne la moins raide : une face douce en moyenne cache souvent une poche raide.
COUT_PENTE_FACE = ([0, 28, 30, 33, 35, 38, 40, 45, 55, 62], [1, 1, 1.4, 2.2, 3.2, 5.5, 8, 14, 40, 90])
PENTE_TENUE = 20.0          # m : une pente compte si la ligne la dépasse sur au moins cette longueur
VOISINAGE = {"N": ("N", "NE", "NO"), "NE": ("NE", "N", "E"), "E": ("E", "NE", "SE"), "SE": ("SE", "E", "S"),
             "S": ("S", "SE", "SO"), "SO": ("SO", "S", "O"), "O": ("O", "SO", "NO"), "NO": ("NO", "N", "O")}


class Calcul:
    def __init__(self, R: Relief, N: Reseau):
        self.R, self.N = R, N
        self.raison = ""

    def _rien(self, raison: str) -> list:
        self.raison = raison
        return []

    # ── mesures sur un tracé ──
    def _mesures(self, xy: np.ndarray) -> dict:
        R = self.R
        p = densifier(xy, 5.0)
        r, c = R.rc(p[:, 0], p[:, 1])
        pt = R.pente[r, c]
        z = R.alt(p[:, 0], p[:, 1])
        return dict(xy=xy, z=R.alt(xy[:, 0], xy[:, 1]), zd=z, longueur=longueur(xy), montee=denivele_positif(z),
                    pente_max=float(pt.max()), pente_tenue=pente_tenue(R, xy), raide={s: 5.0 * float((pt > s).sum()) for s in SEUILS_RAIDE}, abrupt=5.0 * float((pt > 55).sum()), sur30=5.0 * float((pt > 30).sum()),
                    interdit=bool((R.lac | R.interdit)[r, c].any()), reserve=bool(R.reserve[r, c].any()), glacier=5.0 * float(R.glacier[r, c].sum()),
                    plat=5.0 * float((np.diff(z, prepend=z[0]) > -.15).sum()))

    def _trace(self, F: Fenetre, cellules: np.ndarray, debut=None, fin=None) -> dict:
        """Tracé adouci d'un chemin de grille ; on renonce à adoucir si cela l'amène en terrain interdit."""
        xy = F.xy(cellules)
        if debut is not None:
            xy = np.vstack([debut, xy[1:]]) if len(xy) > 1 else np.vstack([debut, xy])
        if fin is not None:
            xy = np.vstack([xy[:-1], fin]) if len(xy) > 1 else np.vstack([xy, fin])
        brut = self._mesures(xy)
        for s in (18.0, 8.0):
            q = self._mesures(simplifier(lisser(xy, s)))
            if not q["interdit"] and q["reserve"] <= brut["reserve"] and q["pente_max"] <= max(PENTE_MAX, brut["pente_max"]) and q["pente_max"] <= brut["pente_max"] + 3:
                return q
        return brut

    # ── une face ──
    def face(self, feature: dict, limites: Limites = HABITUELLES) -> list[dict]:
        R, N = self.R, self.N
        f = feature["properties"]
        if f.get("interdite"):
            return self._rien(f"{f['interdite']} : ski hors piste interdit")
        poly = en_l93(shape(feature["geometry"])).buffer(0)
        x0, y0, x1, y1 = poly.bounds
        (ra, rb), (ca, cb) = R.rc([x0, x1], [y1, y0])
        k = int(limites.marge / PAS)
        F = Fenetre(R, ra - k, rb + k + 1, ca - k, cb + k + 1)
        T = R.T @ Affine.translation(F.c0, F.r0)
        dedans = rf.rasterize([poly], out_shape=(F.h, F.w), transform=T, dtype=np.uint8).astype(bool)
        if dedans.sum() < 20:
            return self._rien("face hors de l'emprise")
        z = R.zl[F.fen]
        zf = z[dedans]
        ztop, zbas = float(np.percentile(zf, 99.5)), float(np.percentile(zf, .5))
        den = ztop - zbas
        ouvert = ndi.binary_dilation(dedans, iterations=3)
        mult = penibilite(R, F.fen, bool(f.get("glacier")), ouvert)

        # 1. Retour : de partout vers le domaine.
        nd = np.flatnonzero(F.contient(N.r, N.c))
        if not len(nd):
            return self._rien("aucune piste à proximité")
        cel = F.indice(N.r[nd], N.c[nd])
        ok = np.isfinite(N.retour_s[nd]) & np.isfinite(mult.ravel()[cel])
        if not ok.any():
            return self._rien("aucune piste d'où l'on rentre")
        am = .25 * N.retour_s[nd] + 120 * N.libre[nd]
        but_r, noeud_r, am_r = uniques(cel[ok], nd[ok], am[ok])
        Rc, suiv_r = F.vers_buts(mult, but_r, am_r, "trajet", 6000)

        # 2. Descente dans le polygone.
        D = Fenetre(R, ra - 4, rb + 5, ca - 4, cb + 5)
        sous = (slice(D.r0 - F.r0, D.r1 - F.r0), slice(D.c0 - F.c0, D.c1 - F.c0))
        md, zd = dedans[sous], z[sous]
        p = R.pente[D.fen]
        # La pente la plus raide à 10 m près : la ligne garde ses distances avec les poches raides.
        mult_d = np.interp(ndi.maximum_filter(np.nan_to_num(p), 3), *COUT_PENTE_FACE).astype(np.float32)
        mult_d *= 1 + np.exp(-eloignement_bord(md) / 30.0)
        mult_d[~md] *= 4
        mult_d[~ndi.binary_dilation(md, iterations=2) | (p > 62) | R.lac[D.fen] | R.interdit[D.fen]] = np.inf
        Rd = Rc.reshape(F.h, F.w)[sous]
        bas = md & (zd <= zbas + max(.3 * den, 60)) & np.isfinite(Rd) & np.isfinite(mult_d)
        if not bas.any():
            return self._rien("aucun retour praticable au bas de la face")
        i_bas = np.flatnonzero(bas)
        Dc, suiv_d = D.vers_buts(mult_d, i_bas, 6 * (zd.ravel()[i_bas] - zbas).clip(0) + Rd.ravel()[i_bas], "descente")

        # 3. Approche : de partout vers le haut de la face.
        haut = md & (zd >= ztop - .33 * den) & np.isfinite(Dc).reshape(D.h, D.w)
        if not haut.any():
            return self._rien("descente coupée par des barres")
        i_haut = np.flatnonzero(haut)
        am_h = 8 * (ztop - zd.ravel()[i_haut]).clip(0) + .05 * (Dc[i_haut] - Dc[i_haut].min())
        rr, cc = np.divmod(i_haut, D.w)
        buts_h = F.indice(rr + D.r0, cc + D.c0)
        libre = np.isfinite(mult.ravel()[buts_h])
        if not libre.any():
            return self._rien("entrée de la face interdite (lac, barre ou réserve)")
        Ac, suiv_a = F.vers_buts(mult, buts_h[libre], am_h[libre], "trajet", 9000)

        ctx = dict(f=f, L=limites, F=F, D=D, suiv_r=suiv_r, suiv_d=suiv_d, suiv_a=suiv_a, Dc=Dc, cel=cel, nd=nd, poly=poly, den=den,
                   ztop=ztop, zbas=zbas, noeud_r=dict(zip(but_r.tolist(), noeud_r.tolist())), retours={})
        cout = np.where(N.libre[nd], np.inf, Ac[cel])

        options, sans = [], frozenset()
        doc = self._documente(ctx)
        if doc:
            options.append(doc)
        ref = None
        for _ in range(6):
            if len(options) >= 3:
                break
            o = self._meilleure(ctx, cout, sans, options)
            if o is None:
                break
            if ref is None:
                ref = o
            elif o["cout"] > ref["cout"] + 2400 or o["duree_min"] > max(1.8 * ref["duree_min"], ref["duree_min"] + 25):
                break
            elif o["pente_max_approche"] > max(36, ref["pente_max_approche"] + 4):
                sans |= {o["cle"]} if o["cle"] else set()
                if not o["cle"]:
                    break
                continue
            if not any(jumelles(N, o, q) for q in options):
                options.append(o)
            if not o["cle"]:
                break
            sans |= {o["cle"]}
        if not options:
            joignable = np.isfinite(cout) & np.isfinite(N.depuis(f["station"])[0][nd])
            return self._rien("approche ou retour trop long, trop raide ou trop à pied" if joignable.any()
                              else "entrée inaccessible sans passer par un terrain interdit")
        return self._publier(options, f, limites is ENGAGEES)

    def _meilleure(self, ctx, cout, sans, options) -> dict | None:
        N, f = self.N, ctx["f"]
        T, pred = N.depuis(f["station"], sans)
        total = .4 * T[ctx["nd"]] + cout
        for montee_max in ctx["L"].montees[:1] if options else ctx["L"].montees:
            rates: list[np.ndarray] = []
            essais = 0
            for j in np.argsort(total):
                if not np.isfinite(total[j]) or essais >= 14:
                    break
                n = int(ctx["nd"][j])
                if any(np.hypot(*(N.xy[n] - q)) < 80 for q in rates):
                    continue
                essais += 1
                o = self._assembler(ctx, n, int(ctx["cel"][j]), T, pred, montee_max)
                if o:
                    o["cout"] = float(total[j])
                    return o
                rates.append(N.xy[n])
        return None

    def _assembler(self, ctx, n, cellule, T, pred, montee_max) -> dict | None:
        F, D = ctx["F"], ctx["D"]
        cel = F.suivre(ctx["suiv_a"], cellule)
        a = self._trace(F, cel, debut=self.N.xy[n]) if len(cel) > 1 else None
        if a and (a["longueur"] > ctx["L"].approche or a["montee"] > montee_max or not praticable(a, ctx)):
            return None
        r, c = divmod(int(cel[-1]), F.w)
        ent = D.indice(r + F.r0, c + F.c0)
        dr = self._descente_retour(ctx, int(ent))
        if dr is None:
            return None
        descente, retour = dr
        if a is None:                                  # on quitte la piste dans la face même
            xy = np.vstack([self.N.xy[n], descente["xy"]])
            descente = {**descente, "xy": xy, "z": np.r_[self.N.z[n], descente["z"]], "pente_tenue": pente_tenue(self.R, xy)}
        return self._option(ctx, n, T, pred, a, descente, retour)

    def _descente_retour(self, ctx, ent: int):
        if ent in ctx["retours"]:
            return ctx["retours"][ent]
        F, D, N = ctx["F"], ctx["D"], self.N
        res = None
        cd = D.suivre(ctx["suiv_d"], ent)
        if len(cd) > 3:
            descente = self._ligne(D.xy(cd))
            r, c = divmod(int(cd[-1]), D.w)
            cr = F.suivre(ctx["suiv_r"], int(F.indice(r + D.r0, c + D.c0)))
            but = ctx["noeud_r"].get(int(cr[-1]))
            if but is not None and descente["abrupt"] <= 20 and descente["z"][0] - descente["z"][-1] >= max(60, .4 * ctx["den"]):
                ret = self._trace(F, cr, fin=N.xy[but])
                if ret["longueur"] <= ctx["L"].retour and ret["montee"] <= ctx["L"].montee_retour and praticable(ret, ctx):
                    res = (self._finir_descente(descente), self._but(ret, but))
        ctx["retours"][ent] = res
        return res

    def _ligne(self, xy: np.ndarray) -> dict:
        """Ligne de descente adoucie, tant que l'adoucir ne la fait pas entrer dans plus raide."""
        brut = self._mesures(xy)
        for s in (22.0, 12.0, 6.0):
            d = self._mesures(simplifier(lisser(xy, s)))
            if d["pente_tenue"] <= brut["pente_tenue"] + 1 and all(d["raide"][k] <= brut["raide"][k] + 10 for k in (35, 40)):
                return d
        return brut

    def _finir_descente(self, d: dict) -> dict:
        dz = d["z"][0] - d["z"][-1]
        p = densifier(d["xy"], 5.0)
        r, c = self.R.rc(p[:, 0], p[:, 1])
        d["pente_moy"] = float(np.degrees(np.arctan(dz / max(1.0, d["longueur"]))))
        d["abord_barre"] = float(self.R.abord_barre[r, c].mean())
        return d

    def _but(self, ret: dict, n: int) -> dict:
        N = self.N
        v = N.voies[N.voie[n]] if N.voie[n] >= 0 else None
        b = int(N.retour_but[n])
        ret["remontee"] = N.voies[N.voie[b]] if b >= 0 and N.voie[b] >= 0 else None
        ret["voie"] = v if v is not None and v.genre == PISTE else None
        if v is not None and v.genre == REMONTEE and N.est_bas(n):
            ret["remontee"] = v
        # Arrivée sur un bout de piste anonyme : la suite du chemin dit souvent mieux où l'on est.
        if ret["voie"] is not None and not textes.nom_piste(ret["voie"]):
            k, s = n, 0.0
            while N.retour_suiv[k] >= 0 and s < 250:
                q = int(N.retour_suiv[k])
                s += float(np.hypot(*(N.xy[q] - N.xy[k])))
                k = q
                w = N.voies[N.voie[k]] if N.voie[k] >= 0 else None
                if w is not None and w.genre == PISTE and textes.nom_piste(w) and w.type != "freeride":
                    ret["voie"] = w
                    break
        return ret

    # ── tracés documentés ──
    def _documente(self, ctx) -> dict | None:
        """Une ligne connue (freeride, non damée, ski de randonnée) qui descend vraiment la face d'un bout à l'autre."""
        N, f = self.N, ctx["f"]
        large = prep(ctx["poly"].buffer(30))
        domaine = np.flatnonzero((N.voie >= 0) & ~N.libre)
        T, pred = N.depuis(f["station"])
        for d in N.documentes:
            xy, z = d["xy"], d["z"]
            if denivele_positif(z) > 25:
                continue
            m = np.array([large.contains(Point(q)) for q in xy]) if ctx["poly"].distance(LineString(xy)) < 30 else np.zeros(len(xy), bool)
            if not m.any():
                continue
            lab, _ = ndi.label(m)
            k = np.bincount(lab[lab > 0]).argmax()
            i0, i1 = np.flatnonzero(lab == k)[[0, -1]]
            if i1 - i0 < 5 or z[i0] - z[i1] < .6 * ctx["den"] or z[i0] < ctx["ztop"] - .33 * ctx["den"]:
                continue
            atteint = domaine[np.isfinite(T[domaine])]
            dd = np.hypot(*(N.xy[atteint] - xy[0]).T)
            dd[N.z[atteint] < z[0] - 8] = 9e9
            rentrent = domaine[np.isfinite(N.retour_s[domaine])]
            df = np.hypot(*(N.xy[rentrent] - xy[-1]).T)
            if dd.min() > 60 or df.min() > 60:
                continue
            n = int(atteint[dd.argmin()])
            fin = int(rentrent[df.argmin()])
            app = self._mesures(np.vstack([N.xy[n], xy[:i0 + 1]])) if i0 > 0 else None
            if app and (app["longueur"] > ctx["L"].approche or not praticable(app, ctx)):
                continue
            desc = self._finir_descente(self._mesures(simplifier(xy[i0:i1 + 1])))
            ret = self._mesures(np.vstack([simplifier(xy[i1:]), N.xy[fin]]))
            if desc["abrupt"] > 20 or not praticable(ret, ctx):
                continue
            desc["nom"] = f"l'itinéraire {textes.sans_itineraire(d['nom'])}" if d["nom"] else "un itinéraire non damé"
            o = self._option(ctx, n, T, pred, app, desc, self._but(ret, fin), documente=True)
            o["cout"] = 0.0
            return o
        return None

    # ── mise en forme ──
    def _option(self, ctx, n, T, pred, approche, descente, retour, documente=False) -> dict:
        N, f = self.N, ctx["f"]
        ch = N.chemin(pred, n)
        tr = N.troncons(ch)
        rem = [s["voie"] for s in tr if s["genre"] == REMONTEE]
        segs = []
        for s in tr:
            if s["genre"] == REMONTEE:
                if len(s.get("acces") or ()) and segs and longueur(np.array(s["acces"])) > 50:
                    segs.append(self._segment("traversee", None, None, dedoublonner(np.array(s["acces"]))))
                segs.append(self._segment("remontee", s["voie"].nom, s["voie"].ref, s["voie"].xy))
            elif s["genre"] == PISTE:
                segs.append(self._segment("piste", textes.nom_piste(s["voie"]), s["voie"].ref, dedoublonner(s["xy"])))
            elif longueur(s["xy"]) > 30:
                segs.append(self._segment("traversee", None, None, dedoublonner(s["xy"])))
        if approche and approche["longueur"] >= 15:
            segs += self._approche(approche)
        raide = max((s["pente_max"] for s in segs if s["type"] in ("traversee", "montee")), default=0.0)
        segs.append(self._segment("descente", f["nom"], None, descente["xy"]))
        if retour["longueur"] >= 15:
            segs.append(self._segment("sortie", textes.nom_piste(retour["voie"]) if retour["voie"] else (retour["remontee"].nom if retour["remontee"] else None),
                                      retour["voie"].ref if retour["voie"] else None, retour["xy"]))
        court = approche is None or approche["longueur"] < 15
        etapes = textes.consignes(f["station"], tr, float(N.z[n]), None if court else approche, descente, retour)
        duree = T[n] + (0 if court else temps_approche(approche))
        montee = (0 if court else approche["montee"]) + (retour["montee"] if retour["longueur"] >= 15 else 0)
        return dict(
            etapes=etapes, segments=segs, remontees=[v.id for v in rem], troncons=tr, cle=rem[-1].id if rem else None, noeud=n,
            origine="documente" if documente else "calcule",
            distance_m=sum(s["distance_m"] for s in segs), montee_a_pied_m=round(montee if montee >= 5 else 0),
            denivele_ski_m=round(float(descente["z"][0] - descente["z"][-1])), duree_min=max(1, round(duree / 60)),
            pente_max_approche=raide,
            pente_max_descente=round(max(descente["pente_tenue"], retour["pente_tenue"] if retour["longueur"] >= 15 else 0.0), 1),
            avertissements=self._avertir(ctx, None if court else approche, descente, retour, documente, raide))

    def _approche(self, a: dict) -> list[dict]:
        """Découpe l'approche en traversées et en montées à pied."""
        if a["montee"] < 10:
            return [self._segment("traversee", None, None, a["xy"])]
        p = densifier(a["xy"], 10.0)
        z = self.R.alt(p[:, 0], p[:, 1])
        piv = pivots(z, 8.0)
        return [self._segment("montee" if z[j] > z[i] else "traversee", None, None, simplifier(p[i:j + 1], 2.0)) for i, j in zip(piv[:-1], piv[1:]) if j > i]

    def _segment(self, genre, nom, ref, xy) -> dict:
        R = self.R
        xy = np.asarray(xy, float)
        if genre == "piste":
            xy = simplifier(xy, 4.0)
        z = R.alt(xy[:, 0], xy[:, 1])
        pt = R.pentes_le_long(xy)
        lon, lat = VERS_WGS(xy[:, 0], xy[:, 1])
        return dict(type=genre, nom=nom, ref=ref,
                    coords=[[round(float(a), 6), round(float(b), 6), round(float(c))] for a, b, c in zip(lon, lat, z)],
                    distance_m=round(longueur(xy)), denivele_m=round(float(z[-1] - z[0])),
                    pente_max=0 if genre == "remontee" else round(float(np.percentile(pt, 95) if genre == "piste" else pt.max()), 1),
                    _xy=xy)

    def _avertir(self, ctx, a, d, r, documente, raide) -> list[str]:
        f, out = ctx["f"], []
        if not documente:
            out.append(MENTION)
        else:
            out.append("Itinéraire connu, mais non damé et non surveillé.")
        if raide >= 30.5:
            out.append(f"L'approche traverse une pente raide, jusqu'à {round(raide)}° : vérifiez le risque d'avalanche avant de vous y engager.")
        if a:
            if a["montee"] >= 10:
                out.append(f"Montée à pied : {textes.m(round(a['montee'] / 5) * 5)} de dénivelé avant l'entrée de la face.")
            if a["glacier"] >= 20 and not f.get("glacier"):
                out.append("L'approche passe sur un glacier : crevasses possibles.")
        if f.get("glacier"):
            out.append("Face glaciaire : crevasses possibles, matériel et connaissance du glacier indispensables.")
        if d["pente_tenue"] >= 35:
            out.append(f"Passages à {round(d['pente_tenue'])}° dans la descente.")
        if f["pente_max"] >= max(38, d["pente_tenue"] + 3):
            out.append(f"La ligne tracée évite des poches plus raides, jusqu'à {round(f['pente_max'])}° : ne vous en écartez pas sans les repérer.")
        if d["abord_barre"] > .04:
            out.append("Barres rocheuses à proximité de la descente : repérez la ligne d'en bas avant de vous lancer.")
        if r["longueur"] >= 15:
            if r["sur30"] >= 10:
                out.append(f"Le retour traverse une pente raide, jusqu'à {round(r['pente_max'])}°.")
            if r["montee"] >= 8:
                out.append(f"Retour : {textes.m(round(r['montee'] / 5) * 5)} de dénivelé à remonter à pied.")
            elif r["longueur"] > 150 and r["z"][0] - r["z"][-1] < .05 * r["longueur"]:
                out.append(f"Retour presque plat sur {textes.environ(r['longueur'])} : prévoyez de pousser ou de marcher.")
            if r["longueur"] > 1200:
                out.append(f"Long retour hors-piste, {textes.environ(r['longueur'])}.")
            if r["glacier"] >= 20 and not f.get("glacier"):
                out.append("Le retour passe sur un glacier : crevasses possibles.")
        if r["voie"] is not None and r["voie"].type == "freeride":
            out.append("Le retour emprunte un itinéraire non damé et non sécurisé.")
        if f.get("zone_protegee"):
            z = f["zone_protegee"]
            out.append(f"Face en zone protégée ({z}) : renseignez-vous sur la réglementation.")
        return out

    def _publier(self, options: list[dict], f: dict, engage: bool) -> list[dict]:
        src = source_c2c(f)
        res, titres = [], []
        for k, o in enumerate(options):
            t = textes.titre(o["troncons"], f["station"], titres)
            titres.append(t)
            prof = profil(self.R, o["segments"])
            segs = [{c: v for c, v in s.items() if c != "_xy"} for s in o["segments"]]
            res.append(dict(id="abc"[k], titre=t, origine=o["origine"], engage=engage, source=src, remontees=o["remontees"], segments=segs,
                            etapes=o["etapes"], distance_m=o["distance_m"], montee_a_pied_m=o["montee_a_pied_m"],
                            denivele_ski_m=o["denivele_ski_m"], duree_min=o["duree_min"], pente_max_approche=o["pente_max_approche"],
                            pente_max_descente=o["pente_max_descente"], profil=prof, avertissements=o["avertissements"]))
        return res


# ── outils ──
def uniques(cel, noeuds, am):
    o = np.lexsort((am, cel))
    _, i = np.unique(cel[o], return_index=True)
    return cel[o][i], noeuds[o][i], am[o][i]


def simplifier(xy: np.ndarray, tol: float = 3.0) -> np.ndarray:
    return np.array(LineString(xy).simplify(tol).coords) if len(xy) > 2 else np.asarray(xy, float)


def dedoublonner(xy: np.ndarray) -> np.ndarray:
    garde = np.r_[True, np.hypot(*np.diff(xy, axis=0).T) > .5]
    q = xy[garde]
    return q if len(q) > 1 else xy[[0, -1]]


def praticable(t: dict, ctx) -> bool:
    if t["pente_max"] > PENTE_MAX or t["interdit"] or any(t["raide"][s] > v for s, v in ctx["L"].raide.items()):
        return False
    return t["glacier"] <= 100 or bool(ctx["f"].get("glacier"))


def pente_tenue(R: Relief, xy: np.ndarray) -> float:
    """Pente dépassée sur au moins PENTE_TENUE mètres de tracé : l'unité de la méthode de réduction (20 m sur 20 m),
    et de quoi ne pas juger une ligne sur une seule maille du relief."""
    pentes = np.sort(R.pentes_le_long(xy, 1.0))
    return float(pentes[-min(int(PENTE_TENUE), len(pentes))])


def temps_approche(a: dict) -> float:
    z, lg = a["zd"], a["longueur"]
    d = lg / max(1, len(z) - 1)
    dz = np.diff(z)
    p = dz / max(d, .1)
    return float(np.where(p < -.05, d / 3.0, np.where(p < .01, d / 1.2, d + 12 * dz)).sum()) + 60


def jumelles(N: Reseau, a: dict, b: dict) -> bool:
    """Deux options qui ne diffèrent que par un appareil jumeau (même départ, même arrivée)."""
    if a["cle"] == b["cle"]:
        return True
    if not a["cle"] or not b["cle"]:
        return False
    va, vb = N.remontee[a["cle"]], N.remontee[b["cle"]]
    return all(np.hypot(*(va.xy[i] - vb.xy[i])) < 150 for i in (0, -1))


def source_c2c(f: dict) -> dict | None:
    """Itinéraire Camptocamp du cartographe, seulement si son intitulé annonce le même versant que la face."""
    mots = {"N": ("N",), "NE": ("NE",), "E": ("E",), "SE": ("SE",), "S": ("S",), "SO": ("SW",), "O": ("W",), "NO": ("NW",)}
    import re
    for c in f.get("c2c") or []:
        t = c.get("titre") or ""
        if re.search(r"travers|boucle|tour\b|circuit", t, re.I):
            continue
        v = re.search(r"\b(?:versant|face|couloirs?|combe|facette)\s+(NNW|NW|NE|SE|SSW|SW|N|S|E|W)\b", t)
        if v and c.get("url") and v.group(1) in mots.get(f["orientation"], ()):
            return dict(nom=f"Camptocamp, CC-BY-SA : {t}", url=c["url"])
    return None


def profil(R: Relief, segs: list[dict]) -> list:
    total = sum(longueur(s["_xy"]) for s in segs) or 1
    reste = 118 - 2 * len(segs)
    out, d0 = [], 0.0
    for i, s in enumerate(segs):
        xy = s["_xy"]
        lg = longueur(xy)
        n = 2 if s["type"] == "remontee" else 2 + int(reste * lg / total)
        t = np.linspace(0, lg, n)
        cum = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
        z = R.alt(np.interp(t, cum, xy[:, 0]), np.interp(t, cum, xy[:, 1]))
        out += [[round(d0 + float(a)), round(float(b)), i] for a, b in zip(t, z)]
        d0 += lg
    return out
