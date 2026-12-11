"""Consignes en français. Une phrase par étape, à l'impératif, trois à sept phrases."""
from __future__ import annotations

import math
import re

import numpy as np

from ..config import STATION
from .reseau import PISTE, REMONTEE
from .terrain import longueur

TYPES = {"telecabine": ("la", "télécabine"), "telepherique": ("le", "téléphérique"), "telesiege": ("le", "télésiège"),
         "teleski": ("le", "téléski"), "funiculaire": ("le", "funiculaire"), "tapis": ("le", "tapis")}
DIRECTIONS = ("le nord", "le nord-est", "l'est", "le sud-est", "le sud", "le sud-ouest", "l'ouest", "le nord-ouest")
COULEURS = {"verte": "verte", "bleue": "bleue", "rouge": "rouge", "noire": "noire"}


def m(v: float) -> str:
    return f"{round(v):,}".replace(",", " ") + " m"


def environ(v: float) -> str:
    """Distance arrondie comme on la dirait."""
    return m(max(10, round(v / 10) * 10) if v < 100 else round(v / 50) * 50)


def alt(v: float) -> str:
    return m(round(v / 10) * 10)


def liste(mots: list[str], dernier: str = "puis") -> str:
    return mots[0] if len(mots) == 1 else ", ".join(mots[:-1]) + f" {dernier} " + mots[-1]


def cap(dx: float, dy: float) -> str:
    return DIRECTIONS[int(((math.degrees(math.atan2(dx, dy)) + 360 + 22.5) % 360) // 45)]


def decoupe(nom: str) -> tuple[str, str | None]:
    k = re.match(r"^(.*\S)\s+([1-4])$", nom or "")
    return (k.group(1), k.group(2)) if k else (nom or "", None)


def remontee(v, forme: str = "", nom: str | None = None) -> str:
    """« la télécabine Verdons », « du téléphérique Saulire », « au télésiège Marmottes »."""
    nom = (nom if nom is not None else v.nom) or ""
    art, mot = TYPES.get(v.type, ("la", "remontée"))
    bas = nom.lower()
    for a, t in (*TYPES.values(), ("le", "funitel")):
        if bas.startswith(t):
            art, mot, nom = a, t, nom[len(t):].strip()
            break
    if bas in ("remontée", "remontee"):
        nom = ""
    art = {"": {"la": "la", "le": "le"}, "de": {"la": "de la", "le": "du"}, "a": {"la": "à la", "le": "au"}}[forme][art]
    return f"{art} {mot} {nom}".strip()


def nom_piste(v) -> str | None:
    n = (v.nom or "").split(",")[0].strip()
    n = re.sub(r"^piste\s+(?=\S{2,})", "", n, flags=re.I)
    return n or None


def sans_itineraire(nom: str) -> str:
    """« Itinéraire du Mont Vallon » : pour ne pas écrire « l'itinéraire Itinéraire du… »."""
    return re.sub(r"^itinéraire\s+", "", nom, flags=re.I)


def piste(v) -> str:
    n = nom_piste(v)
    if v.type == "freeride":
        return f"l'itinéraire non damé {sans_itineraire(n)}" if n else "l'itinéraire non damé"
    return f"la piste {n}" if n else f"une piste {COULEURS[v.type]}" if v.type in COULEURS else "une piste"


def pistes(segs: list[dict]) -> str:
    """Les pistes d'un enchaînement, sans répéter un nom et en taisant les bouts anonymes."""
    poids: dict[str, float] = {}
    for s in segs:
        n = nom_piste(s["voie"])
        if n:
            poids[n] = poids.get(n, 0) + longueur(s["xy"])
    if not poids:
        return piste(max(segs, key=lambda s: longueur(s["xy"]))["voie"])
    garde = set(sorted(poids, key=poids.get, reverse=True)[:3])
    # La dernière nommée est celle qu'on quitte : on la garde toujours.
    der = [n for n in (nom_piste(s["voie"]) for s in segs) if n][-1]
    noms = ([n for n in poids if n in garde and n != der] + [der])[-3:]
    return f"la piste {noms[0]}" if len(noms) == 1 else "les pistes " + liste(noms)


def montees(voies: list) -> str:
    """« la télécabine Saulire Express 1 puis 2, puis le télésiège X »."""
    groupes: list[list] = []
    for v in voies:
        base, num = decoupe(v.nom)
        if groupes and num and decoupe(groupes[-1][-1].nom)[0] == base and decoupe(groupes[-1][-1].nom)[1]:
            groupes[-1].append(v)
        else:
            groupes.append([v])
    mots = []
    for g in groupes:
        t = remontee(g[0])
        for v in g[1:]:
            t += f" puis {decoupe(v.nom)[1]}"
        mots.append(t)
    return mots[0] if len(mots) == 1 else ", ".join(mots[:-1]) + (", puis " if any(" puis " in x for x in mots) else " puis ") + mots[-1]


def blocs(troncons: list[dict]) -> tuple[list[tuple[list, list]], list]:
    """Suite de (pistes, remontées) enchaînées, et pistes finales jusqu'au point où l'on quitte le domaine."""
    out, pis, rem = [], [], []
    for s in troncons:
        if s["genre"] == REMONTEE:
            rem.append(s)
        elif s["genre"] == PISTE and longueur(s["xy"]) >= 100:
            if rem:
                out.append((pis, rem))
                pis, rem = [], []
            pis.append(s)
    if rem:
        out.append((pis, rem))
        pis = []
    # Une petite piste tout à la fin compte, même courte.
    return out, pis


def phrase_bloc(b, debut: str, z_haut: float) -> str:
    pis, rem = b
    t = montees([s["voie"] for s in rem])
    if pis and debut and sum(longueur(s["xy"]) for s in pis) < 350:
        suite = montees([s["voie"] for s in rem[1:]]) if rem[1:] else ""
        p = f"rejoignez {remontee(rem[0]['voie'])}" + (f", puis {suite}," if suite else "") + f" et montez jusqu'à {alt(z_haut)}."
    elif pis:
        p = f"descendez {pistes(pis)}, puis prenez {t} jusqu'à {alt(z_haut)}."
    else:
        p = f"prenez {t} jusqu'à {alt(z_haut)}."
    return debut + p if debut else p[0].upper() + p[1:]


def allure(xy: np.ndarray, z: np.ndarray, montee: float) -> str:
    lg, dz = longueur(xy), z[-1] - z[0]
    if montee >= 10:
        perdu, monte = montee - dz, m(round(montee / 5) * 5)
        if perdu > 30:
            return f"en descendant de {m(round(perdu / 10) * 10)}, avec {monte} de dénivelé à remonter à pied"
        return f"en remontant {monte} de dénivelé à pied"
    if dz > -.06 * lg:
        return "presque à plat"
    return f"en descendant de {m(round(-dz / 10) * 10)}"


def cote(cap_piste, cap_trace) -> str:
    v = cap_piste[0] * cap_trace[1] - cap_piste[1] * cap_trace[0]
    n = np.hypot(*cap_piste) * np.hypot(*cap_trace)
    if n == 0 or (abs(v) / n < .35 and np.dot(cap_piste, cap_trace) > 0):
        return ""
    return " par la gauche" if v > 0 else " par la droite"


def consignes(station: str, troncons: list[dict], z_depart: float, approche: dict | None, descente: dict, retour: dict) -> list[str]:
    bl, fin = blocs(troncons)
    fin_l = sum(longueur(s["xy"]) for s in fin)
    place = 7 - 3 - bool(fin)
    e: list[str] = []
    depuis = f"Depuis {STATION[station].nom}, "
    haut = lambda b: b[1][-1]["voie"].z[-1]
    if len(bl) <= place:
        for i, b in enumerate(bl):
            e.append(phrase_bloc(b, depuis if i == 0 else "", haut(b)))
    else:
        e.append(phrase_bloc(bl[0], depuis, haut(bl[0])))
        mil = bl[1:-1] if place >= 3 else bl[1:]
        voies = [s["voie"] for b in mil for s in b[1]]
        pis = [s for b in mil for s in b[0]]
        e.append(f"Enchaînez {montees(voies)}, en passant par {pistes(pis)}, jusqu'à {alt(haut(mil[-1]))}." if pis
                 else f"Enchaînez {montees(voies)} jusqu'à {alt(haut(mil[-1]))}.")
        if place >= 3:
            e.append(phrase_bloc(bl[-1], "", haut(bl[-1])))
    sur_place = not bl and not fin
    if fin:
        p = f"descendez {pistes(fin)} sur {environ(fin_l)}."
        e.append(depuis + p if not bl else p[0].upper() + p[1:])

    # Approche
    z_ent = descente["z"][0]
    dernier = troncons[-1] if troncons else None
    if bl and not fin:                                 # quelques mètres de piste en haut d'une remontée ne comptent pas
        dernier = bl[-1][1][-1]
    if approche and approche["longueur"] >= 50:
        xy, z = approche["xy"], approche["z"]
        geste = "marchez" if approche["montee"] >= 10 and approche["montee"] > .5 * abs(z[-1] - z[0]) else "traversez"
        suite = f"{geste} {environ(approche['longueur'])} vers {cap(*(xy[-1] - xy[0]))}, {allure(xy, z, approche['montee'])}"
        if fin or (dernier and dernier["genre"] == PISTE):
            q = dernier["xy"]
            k = min(len(xy) - 1, max(1, int(60 / max(1, approche["longueur"]) * len(xy))))
            co = cote(q[-1] - q[max(0, len(q) - 4)], xy[k] - xy[0])
            noms = [nom_piste(s["voie"]) for s in fin]
            quitte = "Quittez-la" if fin and len(set(noms)) == 1 else f"Quittez la piste {noms[-1]}" if fin and noms[-1] else "Quittez la piste"
            e.append(f"{quitte}{co} à {alt(z_depart)} et {suite}.")
        elif dernier and dernier["genre"] == REMONTEE:
            e.append(f"À l'arrivée {remontee(dernier['voie'], 'de')}, {suite}.")
        else:
            e.append((depuis if sur_place else "") + (suite if sur_place else suite[0].upper() + suite[1:]) + ".")
        ent = f"Entrée de la face à {alt(z_ent)}"
    elif dernier and dernier["genre"] == REMONTEE:
        ent = f"La face s'ouvre à l'arrivée {remontee(dernier['voie'], 'de')}, à {alt(z_ent)}"
    else:
        ent = f"La face s'ouvre au bord de la piste, à {alt(z_ent)}"
    e.append(ent + ".")

    dz = descente["z"][0] - descente["z"][-1]
    ligne = f" par {descente['nom']}" if descente.get("nom") else ""
    d = f"Descente de {alt(dz)} de dénivelé{ligne}, {round(descente['pente_moy'])}° en moyenne, jusqu'à {alt(descente['z'][-1])}."
    e.append(d)
    e.append(phrase_retour(retour))
    if len(e) > 7:                                     # entrée et descente en une seule phrase
        i = e.index(d)
        e[i - 1:i + 1] = [ent + " : " + d[0].lower() + d[1:]]
    return e


def phrase_retour(r: dict) -> str:
    but = remontee(r["remontee"], "a") if r.get("remontee") else None
    if r["voie"] is None:
        cible, suite = remontee(r["remontee"], "a"), ""
        if r["longueur"] < 60:
            return f"Vous sortez au pied {remontee(r['remontee'], 'de')}."
        ou = f"jusqu'{cible}"
    else:
        cible = piste(r["voie"])
        suite = f", qui ramène {but}" if but else ""
        if r["longueur"] < 60:
            return f"Sortie sur {cible}{suite}."
        ou = f"jusqu'à {cible}"
    xy, z = r["xy"], r["z"]
    verbe = "continuez" if z[0] - z[-1] > .05 * r["longueur"] else "poussez sur les bâtons"
    mont = f", avec {m(round(r['montee'] / 5) * 5)} de dénivelé à remonter à pied," if r["montee"] >= 8 else ""
    if mont:
        verbe = "poursuivez"
    return f"En bas, {verbe} {environ(r['longueur'])} vers {cap(*(xy[-1] - xy[0]))}{mont} {ou}{suite}."


def titre(troncons: list[dict], station: str, deja: list[str]) -> str:
    rem = [s["voie"] for s in troncons if s["genre"] == REMONTEE]
    if not rem:
        return f"Depuis {STATION[station].nom}, à skis"
    base = decoupe(rem[-1].nom)[0]
    t = "Par " + remontee(rem[-1], nom=base)
    if t in deja:
        t = "Par " + remontee(rem[-1])
    fin = blocs(troncons)[1]
    if t in deja and fin:
        t += f" et {pistes(fin)}"
    return t
