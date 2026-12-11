"""Noms des faces : d'après le sommet, le col ou la crête qui domine la pente, puis un lieu réel pour distinguer."""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import shapely
from scipy import ndimage as ndi
from shapely.geometry import Point, shape

from .commun import VERS_L93, lire_entites, majuscule, slug
from .noms_manuels import AJOUTS, ALIAS, ECARTES, IMPOSES

ORIENTATION = dict(N="nord", NE="nord-est", E="est", SE="sud-est", S="sud", SO="sud-ouest", O="ouest", NO="nord-ouest")

# Genre du premier mot, pour l'article.
MASCULINS = {"mont", "col", "collet", "roc", "rocher", "pic", "dôme", "bec", "signal", "dou", "dos", "crêt", "crêtet", "pas", "plan",
             "plateau", "passage", "vallon", "ravin", "couloir", "lac", "glacier", "creux", "gros", "grand", "petit", "clapier",
             "bois", "château", "sommet", "télésiège", "téléski", "téléphérique", "funitel", "cirque", "gendarme", "tour-ronde", "défilé"}
FEMININS = {"pointe", "cime", "crête", "croix", "dent", "tête", "combe", "roche", "montagne", "brèche", "grosse", "petite", "grande",
            "vallée", "gorge", "côte", "forêt", "piste", "télécabine", "chaussée", "tour", "corne"}
ELIDES = {"aiguille", "arête", "épaule", "ancien", "ouillette", "antécime"}
PLURIELS = {"aiguilles", "dents", "pointes", "crêtes", "lacs", "rochers", "mamelles", "cimes", "combes", "gorges", "cheminées",
            "grands", "grandes", "hautes", "pistes", "creux-noirs"}


def avec_article(nom: str) -> str:
    """« Mont Vallon » → « le Mont Vallon » ; un nom qui porte déjà son article ou n'en prend pas reste tel quel."""
    if re.match(r"(le|la|les) |l'", nom):
        return nom
    m = "creux-noirs" if nom == "Creux Noirs" else nom.split()[0].lower()
    if m in ELIDES:
        return "l'" + nom
    if m in PLURIELS:
        return "les " + nom
    if m in MASCULINS:
        return "le " + nom
    if m in FEMININS:
        return "la " + nom
    return nom


def de(nom: str) -> str:
    n = avec_article(nom)
    if n.startswith("le "):
        return "du " + n[3:]
    if n.startswith("les "):
        return "des " + n[4:]
    if n.startswith(("la ", "l'")):
        return "de " + n
    return ("d'" if slug(n)[:1] in "aeiouh" else "de ") + n


def sans_article(nom: str) -> str:
    return majuscule(re.sub(r"^(le|la|les) |^l'", "", nom))


@dataclass
class Lieu:
    nom: str
    genre: str         # sommet, rocher, crete, col, vallee, plan, lieudit, lac
    x: float
    y: float
    z: float
    importance: int = 4


GENRES = {"Sommet": "sommet", "Pic": "sommet", "Rochers": "rocher", "Crête": "crete", "Col": "col", "Gorge": "vallee",
          "Vallée": "vallee", "Plaine": "plan", "Dépression": "vallee", "Versant": "lieudit"}


def charger_lieux(relief) -> list[Lieu]:
    lieux = []

    def ajouter(nom, genre, lon, lat, imp=4):
        nom = ALIAS.get(nom, nom)
        if nom in ECARTES:
            return
        p = relief.pixel(lon, lat)
        if p is None:
            return
        x, y = VERS_L93(lon, lat)
        if genre in ("sommet", "rocher"):              # recale sur le point haut voisin
            k = 8 if genre == "sommet" else 4
            l0, c0 = max(0, p[0] - k), max(0, p[1] - k)
            f = relief.z[l0:p[0] + k + 1, c0:p[1] + k + 1]
            dl, dc = np.unravel_index(np.argmax(f), f.shape)
            x, y = (float(v) for v in relief.xy(l0 + dl, c0 + dc))
            z = float(f.max())
        else:
            z = float(relief.z[p])
        lieux.append(Lieu(nom, genre, float(x), float(y), z, imp))

    for f in lire_entites("ign_detail_orographique.json"):
        p = f["properties"]
        if p.get("toponyme") and p["nature"] in GENRES:
            ajouter(p["toponyme"], GENRES[p["nature"]], *f["geometry"]["coordinates"][:2], int(p.get("importance") or 5))
    for f in lire_entites("ign_lieu_dit_non_habite.json"):
        p = f["properties"]
        if p.get("toponyme") and p["nature"] != "Bois":
            ajouter(p["toponyme"], "lieudit", *f["geometry"]["coordinates"][:2], 5)
    for f in lire_entites("ign_surface_hydrographique.json"):
        p = f["properties"]
        nom = p.get("cpx_toponyme_de_plan_d_eau")
        if nom and p["nature"] in ("Lac", "Glacier, névé") and not any(q.nom == nom for q in lieux):
            c = shape(f["geometry"]).centroid
            ajouter(nom, "lac" if p["nature"] == "Lac" else "glacier", c.x, c.y)
    for nom, genre, lon, lat in AJOUTS:
        ajouter(nom, genre, lon, lat, 3)
    return lieux


def _crete_continue(relief, x0, y0, x1, y1, plancher: float) -> bool:
    """Vrai si l'on peut aller d'un point à l'autre en restant au-dessus du plancher (même arête)."""
    n = max(2, int(np.hypot(x1 - x0, y1 - y0) / 20))
    t = np.linspace(0, 1, n)
    l, c = relief.lc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    return float(ndi.map_coordinates(relief.z, [l, c], order=1, mode="nearest").min()) >= plancher


PENALITE = dict(sommet=0, rocher=60, crete=150, col=170)


def _dominants(relief, f, lieux) -> list[tuple[float, Lieu]]:
    """Sommets, crêtes et cols situés en haut de la face, du plus pertinent au moins pertinent."""
    me = f["me"]
    haut = me.z >= me.alt_max - max(40, 0.18 * me.denivele)
    x, y = relief.xy(me.l, me.c)
    xh, yh = x[haut], y[haut]
    xc, yc = xh.mean(), yh.mean()
    gx, gy = me.gx.sum(), me.gy.sum()
    n = np.hypot(gx, gy)
    ux, uy = gx / n, gy / n                             # vers l'amont
    k = int(np.argmax(me.z))
    res = []
    for q in lieux:
        if q.genre not in PENALITE:
            continue
        if abs(q.x - xc) > 1600 or abs(q.y - yc) > 1600:
            continue
        d = float(np.hypot(xh - q.x, yh - q.y).min())
        dc = float(np.hypot(xc - q.x, yc - q.y))
        rel = q.z - me.alt_max
        if rel < -(45 if q.genre != "col" else 60) and d > 60:
            continue
        vx, vy = q.x - f["ct"].x, q.y - f["ct"].y
        cos = (vx * ux + vy * uy) / max(1, np.hypot(vx, vy))
        if cos < 0.1:
            continue
        s = 0.6 * d + 0.4 * dc + (1 - cos) * 260 + PENALITE[q.genre] + max(0, rel - 120) * 0.8 + (q.importance - 3) * 40
        if not _crete_continue(relief, x[k], y[k], q.x, q.y, me.alt_max - 70) and not _crete_continue(relief, xc, yc, q.x, q.y, me.alt_max - 110):
            s += 450
        res.append((s, q))
    return sorted(res, key=lambda t: t[0])


TYPES_REMONTEE = {"telesiege": "le télésiège", "telecabine": "la télécabine", "teleski": "le téléski",
                  "telepherique": "le téléphérique", "funiculaire": "le funitel"}


def _precisions(ctx, f, lieux, base: str) -> list[tuple[float, str]]:
    """Lieux réels pour distinguer deux faces qui partagent sommet et orientation, par pertinence croissante de coût."""
    me, relief = f["me"], ctx.relief
    poly = me.poly
    x, y = relief.xy(me.l, me.c)
    haut, bas = me.z > me.alt_max - 0.25 * me.denivele, me.z < me.alt_min + 0.25 * me.denivele
    mot = set(slug(base).split("-"))
    res = []
    for q in lieux:
        d = poly.distance(Point(q.x, q.y))
        if d > 700 or q.nom == base:
            continue
        s = slug(q.nom).split("-")
        if len([w for w in s if len(w) > 3 and w in mot]) and q.genre != "col":
            continue
        n = avec_article(q.nom)
        dh = float(np.hypot(x[haut] - q.x, y[haut] - q.y).min())
        db = float(np.hypot(x[bas] - q.x, y[bas] - q.y).min())
        if q.genre == "col" and dh < 250 and q.z > me.alt_max - 120:
            res.append((dh * 0.5, "sous " + n))
        elif q.genre == "vallee":
            res.append((d + 60, "côté " + sans_article(q.nom)))
        elif q.genre == "lac" and db < 500 and q.z < me.alt_min + 40:
            res.append((db + 50, "au-dessus " + de(q.nom)))
        elif q.genre == "plan" and db < 500 and q.z < me.alt_min + 60:
            res.append((db + 120, "au-dessus " + de(q.nom)))
        elif q.genre in ("sommet", "crete", "rocher") and d < 500 and q.z > me.alt_min:
            res.append((d + (160 if q.genre != "rocher" else 240), "côté " + sans_article(q.nom)))
        elif q.genre == "lieudit" and db < 350 and q.z < me.alt_min + 80:
            res.append((db + 330, "au-dessus " + de(q.nom)))
    for p in ctx.pistes:
        if p.props["nom"] and not re.search(r"\d|skate|ski ?cross|park|luge|zone", p.props["nom"], re.I):
            db = float(p.l93.distance(shapely.MultiPoint(np.column_stack([x[bas], y[bas]])[::7])))
            if db < 250 and p.props["alt_bas"] < me.alt_min + 60 and not mot & set(slug(p.props["nom"]).split("-")):
                res.append((db + 260 - min(150, p.l93.length / 10), "au-dessus de la piste " + re.sub(r" (verte|bleue?|rouge|noire?)$", "", p.props["nom"])))
    for r in ctx.remontees:
        if r.props["type"] in TYPES_REMONTEE and r.props["nom"] != "Remontée":
            lg = r.l93.intersection(poly).length
            if lg > 80 and not mot & set(slug(r.props["nom"]).split("-")):
                res.append((330 - min(lg, 300) * 0.5, "sous " + TYPES_REMONTEE[r.props["type"]] + " " + r.props["nom"]))
    return sorted(res)


def _situation(a, b) -> str:
    """Place de la face b par rapport à la face a, quand aucun lieu nommé ne les distingue."""
    dz = b["me"].z.mean() - a["me"].z.mean()
    dx, dy = b["ct"].x - a["ct"].x, b["ct"].y - a["ct"].y
    if abs(dz) > 0.25 * np.hypot(dx, dy):
        return "partie haute" if dz > 0 else "partie basse"
    if abs(dx) > abs(dy):
        return "côté est" if dx > 0 else "côté ouest"
    return "côté nord" if dy > 0 else "côté sud"


def nommer(ctx, fiches: list[dict]) -> None:
    lieux = charger_lieux(ctx.relief)
    groupes: dict[tuple, list[dict]] = {}
    for f in fiches:
        doms = _dominants(ctx.relief, f, lieux)
        f["score_nom"], lieu = doms[0] if doms and doms[0][0] < 1250 else (9e9, None)
        if lieu is None:
            proches = sorted((f["me"].poly.distance(Point(q.x, q.y)), q.nom) for q in lieux if q.genre in ("lieudit", "vallee", "plan", "rocher"))
            lieu_nom = proches[0][1]
            f["base"] = lieu_nom
            f["tete"] = "Face" if any(q.nom == lieu_nom and q.genre == "sommet" for q in lieux) else "Versant"
        else:
            f["base"], f["tete"] = lieu.nom, "Face"
        f["dominants"] = doms
    for lon, lat, lieu_nom in IMPOSES:                   # lieux relus un à un sur la carte
        pt = Point(*VERS_L93(lon, lat))
        for f in fiches:
            if f["me"].poly.contains(pt):
                f["base"], f["tete"] = lieu_nom, "Face"
    for f in fiches:
        p = f["props"]
        if f["base"] == "Croix des Verdons" and p["orientation"] in ("O", "SO", "NO"):
            f["base"] = "Dent de Burgin"                # même sommet, nommé ainsi côté Méribel
        f["nom"] = f"{f['tete']} {ORIENTATION[p['orientation']]} {de(f['base'])}"
        groupes.setdefault(f["nom"], []).append(f)
    pris = {n for n, g in groupes.items()}
    for nom, g in sorted(groupes.items()):
        if len(g) == 1:
            continue
        g.sort(key=lambda f: f["score_nom"] - 0.6 * f["me"].denivele)
        meneur, reste = g[0], g[1:]
        options = {id(f): _precisions(ctx, f, lieux, f["base"]) for f in g}
        # attribution gloutonne : la précision la plus proche gagne, sans doublon dans le groupe
        paires = sorted((c, i, txt) for i, f in enumerate(reste) for c, txt in options[id(f)])
        fait: dict[int, str] = {}
        pris_ici = set()
        proche_meneur = {txt: c for c, txt in options[id(meneur)]}
        for c, i, txt in paires:
            if i in fait or txt in pris_ici or proche_meneur.get(txt, 1e9) < c:
                continue
            fait[i] = txt
            pris_ici.add(txt)
        for i, f in enumerate(reste):
            cand = f"{nom}, {fait[i]}" if i in fait else nom
            if cand in pris:
                cand = f"{nom}, {_situation(meneur, f)}"
            if cand in pris:                             # dernier recours : le numéro
                k = 2
                while f"{nom} ({k})" in pris:
                    k += 1
                cand = f"{nom} ({k})"
            pris.add(cand)
            f["nom"] = cand
    compte: dict[str, int] = {}
    for f in sorted(fiches, key=lambda f: -f["me"].ha):
        p = f["props"]
        p["nom"] = f["nom"]
        p["secteur"] = sans_article(f["base"])
        racine = f"{p['station']}-{slug(sans_article(f['base']))}-{p['orientation'].lower()}"
        compte[racine] = compte.get(racine, 0) + 1
        p["id"] = f"{racine}-{compte[racine]}"
