"""Phrases lues par les skieurs. Chacune doit dire quelque chose de CETTE face, CE jour-là."""
from __future__ import annotations

import datetime as dt
import zlib

from ..config import ORIENTATIONS

NOMS = dict(N="nord", NE="nord-est", E="est", SE="sud-est", S="sud", SO="sud-ouest", O="ouest", NO="nord-ouest")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
CHIFFRES = {2: "deux", 3: "trois", 4: "quatre", 5: "cinq"}


def orientation(deg: float) -> str:
    return ORIENTATIONS[int(round(deg / 45)) % 8]


def vent_de(deg: float) -> str:
    n = NOMS[orientation(deg)]
    return ("vent d'" if n[0] in "eo" else "vent de ") + n


def m(alt: float) -> str:
    return f"{int(round(alt / 50) * 50):,}".replace(",", " ") + " m"


def date_fr(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]}"


def maj(s: str) -> str:
    return s[:1].upper() + s[1:]


def _choix(graine: str, *options: str) -> str:
    return options[zlib.crc32(graine.encode()) % len(options)]


def _chute(c: dict) -> str:
    """D'où vient la neige : la nuit, la journée, ou la dernière vraie chute."""
    verbe = "attendus" if c["futur"] else "tombés"
    if c["hn_nuit"] >= 3 and c["hn_nuit"] >= c["hn_jour"]:
        return f"{round(c['hn_nuit'])} cm {verbe} dans la nuit"
    if c["hn_jour"] >= 3:
        return f"{round(c['hn_jour'])} cm {verbe} en cours de journée"
    if c["hn72"] >= 5:
        return f"{round(c['hn72'])} cm en trois jours"
    return f"rien de neuf depuis le {date_fr(c['derniere'])}" if c["derniere"] else "pas de chute notable depuis un mois"


def _soleil(c: dict) -> str:
    """Le soleil sur cette face, ce jour-là."""
    if c["expo_h"] < 0.5:
        return "à l'ombre toute la journée"
    if c["soleil_h"] < 0.5 or c["nuages"] >= 85:
        return "sous les nuages" if c["soleil_h"] < 0.5 else "sous un ciel voilé"
    if c["premier"] >= 12:
        return f"à l'ombre jusqu'à {c['premier']} h"
    if c["expo_h"] <= 3:
        return f"seulement {round(c['soleil_h'])} h de soleil"
    return f"au soleil dès {c['premier']} h"


def _vent(c: dict) -> str | None:
    if c["vent"] < 30 or c["vente"] < 0.15:
        return None
    v = f"{vent_de(c['vent_dir'])} à {round(c['vent'] / 5) * 5} km/h"
    if c["face_vent"] > 0.4:
        return _choix(c["graine"] + "v", f"le {v} charge la face par-dessus la crête", f"le {v} plaque la neige sous les crêtes")
    if c["face_vent"] < -0.4:
        return f"le {v} souffle droit dans la face et durcit le haut"
    return f"le {v} balaie la face en travers"


def neige(c: dict) -> str:
    """Phrase(s) sur la neige. c : voir __main__.contexte()."""
    n, o, g = c["type"], NOMS[c["orient"]], c["graine"]
    vent, sol, chute = _vent(c), _soleil(c), _chute(c)
    ep = round(c["epaisseur"] / 5) * 5
    fin: str | None = None

    if n == "insuffisante":
        if c["h_haut"] < 30:
            return _choix(g, f"Environ {max(5, ep)} cm au sol même en haut, vers {m(c['z_haut'])} : les cailloux affleurent.",
                          f"Trop peu de neige : {max(5, ep)} cm environ entre {m(c['alt_min'])} et {m(c['alt_max'])}, on touche partout.")
        return f"Trop peu de neige sur l'essentiel de la face : {round(c['h_bas'] / 5) * 5} cm en bas, {round(c['h_haut'] / 5) * 5} cm en haut."

    if n == "poudreuse":
        tete = _choix(g, f"{maj(chute)}, {sol}", f"{maj(chute)} sur ce versant {o}, {sol}")
        corps = "poudreuse légère" if c["t"] < -6 else "poudreuse"
        s = f"{tete} : {corps}" + (f", mais {vent}." if vent else _choix(g + "p", ", peu touchée par le vent." if c["vente"] < 0.2 else ", inégale près des crêtes.", " encore froide."))
    elif n == "fraiche":
        dessous = "une croûte" if c["croute"] >= 1 else "un fond plus dense"
        annonce = max(c["hn_nuit"], c["hn_jour"]) if max(c["hn_nuit"], c["hn_jour"]) >= 3 else c["hn72"]
        total = f", {round(c['neuf'])} cm frais en tout," if round(c["neuf"]) >= round(annonce) + 2 else ""
        s = f"{maj(chute)}{total} sur {dessous}" + (f" ; {vent}." if vent else f", {sol}.")
    elif n == "froide":
        if c["hn72"] >= 5 or not c["derniere"]:
            base = f"Neige froide, {chute}"
        elif c["ancien"] <= 3:
            base = f"Neige froide tombée le {date_fr(c['derniere'])}"
        elif c["hn72"] >= 2:
            base = f"{round(c['hn72'])} cm récents sur une vieille poudre du {date_fr(c['derniere'])}"
        else:
            base = f"Vieille poudre du {date_fr(c['derniere'])}"
        s = f"{base}, {sol}" + (f" ; {vent}." if vent else (" et restée meuble." if c["t"] < -4 else "."))
    elif n == "ventee":
        s = _choix(g, f"{maj(chute)}, mais {vent or 'le vent a tassé la surface'} : neige cartonnée, plus souple en bas de face.",
                   f"Neige travaillée par le vent : {vent or 'surface tassée'} ({chute}).")
        if vent and c["face_vent"] < -0.4:
            s = f"Face au {vent_de(c['vent_dir'])} à {round(c['vent'] / 5) * 5} km/h : surface cartonnée et creusée ({chute})."
    elif n == "printemps":
        s = f"Gelée la nuit, {sol} : la surface se décaille vers {c['heure']} h, neige de printemps."
        if c["soupe"]:
            fin = f"Trop molle dès {c['soupe']} h."
    elif n == "croute":
        if c["hn72"] >= 8:
            # 8 cm masqueraient la croûte : s'il n'en reste pas assez en surface, c'est que le vent les a pris
            s = f"{round(c['hn72'])} cm en trois jours, mais le vent les a emportés : la croûte de regel affleure."
        elif c["hn72"] >= 3:
            s = f"{round(c['hn72'])} cm récents, trop peu pour masquer la croûte de regel en dessous."
        elif c["fonte_date"]:
            s = _choix(g, f"Surface fondue puis regelée, dernière fonte le {date_fr(c['fonte_date'])} : croûte cassante, {sol}.",
                       f"Croûte de regel formée depuis le {date_fr(c['fonte_date'])}, {sol} : elle ne se ramollit pas.")
        else:
            s = f"Croûte de regel sur ce versant {o}, {sol}."
    elif n == "dure":
        s = (f"Décapée par le {vent_de(c['vent_dir'])} à {round(c['vent'] / 5) * 5} km/h : il ne reste que le fond dur." if vent and c["face_vent"] < 0 else
             f"Regelée en profondeur, {sol} : neige très dure" + (f", un peu mieux vers {c['heure']} h." if c["heure"] else "."))
    else:  # humide
        temp = "autour de 0 °C" if abs(c["t"]) < 0.5 else f"{round(c['t']):+d} °C".replace("-", "−")
        s = f"Neige lourde et collante, {temp} et {sol}." if not c["pluie"] else f"Il pleut sur la neige ({round(c['pluie'])} mm) : surface trempée."

    # Le bas et le haut de la face ne se valent pas toujours : le dire avec l'altitude
    if c["bas_mince"]:
        fin = f"Skiable au-dessus de {m(c['bas_mince'])} seulement, trop mince plus bas."
    elif fin is None and c["type_bas"] != n and c["type_haut"] == n and c["type_bas"] in ("croute", "dure", "humide"):
        fin = {"croute": "Croûtée", "dure": "Très dure", "humide": "Lourde"}[c["type_bas"]] + f" sous {m(c['z_limite'])}."
    elif fin is None and c["type_haut"] != n and c["type_haut"] in ("ventee", "dure"):
        fin = f"Plus ventée au-dessus de {m(c['z_limite'])}." if c["type_haut"] == "ventee" else f"Dure au-dessus de {m(c['z_limite'])}."
    elif fin is None and c["epaisseur"] < 55:
        fin = f"Fond encore mince ({ep} cm) : gare aux cailloux."
    elif fin is None and c["visibilite"] >= 9:
        fin = "Visibilité médiocre."
    return s + (" " + fin if fin else "")


def danger(c: dict) -> str | None:
    """Une phrase sur le danger quand elle change une décision."""
    off = "risque" if c["officiel"] else "risque estimé"
    top = [f for f in c["facteurs"] if f["code"] not in ("bera", "pente", "donnees") and f["effet"] >= 3]
    if c["conseil"] == "a_eviter":
        if c["reduction"]:
            return f"Danger élevé : des passages à {round(c['p90'])}° en {off} {c['niveau']}."
        if c["sans_bulletin"]:
            return "Danger relevé par prudence : pas de bulletin avalanche valide pour cette pente."
        cause = {"vent": "les accumulations de vent", "neige_fraiche": "la neige récente", "redoux": "le réchauffement", "sous_couche": "une couche fragile enfouie"}.get(top[0]["code"]) if top else None
        return f"Danger élevé : {off} {c['niveau']}" + (f", aggravé par {cause}." if cause else f" sur une pente à {round(c['p90'])}°.")
    if c["conseil"] == "prudence":
        if c["fenetre"]:
            return f"À quitter avant {c['fenetre']} h : le danger devient trop élevé ensuite."
        if top and top[0]["code"] == "vent":
            return _choix(c["graine"] + "d", "Méfiance sous les crêtes et les ruptures de pente, des plaques s'y forment.",
                          f"En {off} {c['niveau']}, restez à l'écart des zones gonflées par le vent.")
        if top and top[0]["code"] == "redoux":
            return "Le soleil fragilise la pente l'après-midi."
        if c["niveau"] >= 3:
            return _choix(c["graine"] + "d", f"{maj(off)} {c['niveau']} : évaluez sur place et passez un par un.",
                          f"{maj(off)} {c['niveau']} : choisissez les passages les moins raides.")
    return None


def resume(c: dict) -> str:
    d = danger(c)
    if c["conseil"] == "non_skiable":
        d = None
    return neige(c) + (" " + d if d else "")


# ───────────────────────────── facteurs de danger ─────────────────────────────

def facteurs(effets: dict, x: dict) -> list[dict]:
    """Traduit les effets chiffrés d'un créneau en lignes lisibles, du plus aggravant au plus atténuant.
    x : niveau, officiel, force, matin, p90, orient, versants, accu, hn72, fonte, pluie, vent_dir, piege, tranche, echeance."""
    sortie = []

    def ligne(code, texte, effet):
        sortie.append({"code": code, "texte": texte, "effet": int(round(effet))})

    moment = "le matin" if x["matin"] else "l'après-midi"
    if x["force"]:
        ligne("bera", f"Pas de bulletin valide : risque {x['niveau']} supposé par prudence", effets["bera"])
    elif x["officiel"]:
        ligne("bera", f"Risque {x['niveau']} sur 5 {moment}{x['tranche']} (Météo-France)", effets["bera"])
    else:
        ligne("bera", f"Risque {x['niveau']} sur 5 estimé{x['tranche']}, pas encore publié", effets["bera"])
    p = round(x["p90"])
    if effets["pente"] >= 0.5:
        # p90 : la pente des 10 % les plus raides. Jamais « jusqu'à » ni « au plus » : il y a toujours quelques mètres de pire.
        ligne("pente", f"Passages raides, autour de {p}°", effets["pente"])
    elif effets["pente"] <= -0.5:
        ligne("pente", f"Pente modérée, autour de {p}° dans ses parties raides", effets["pente"])
    if effets["garde_fou"] >= 0.5:
        if x["reduction"]:
            ligne("pente", f"Méthode de réduction : {p}° en risque {x['niveau']}, on renonce", effets["garde_fou"])
        elif x["niveau"] == 5:
            ligne("bera", "Risque 5 : on ne sort pas", effets["garde_fou"])
        else:
            ligne("donnees", "Sans bulletin, aucune pente de plus de 30° n'est jugée favorable", effets["garde_fou"])
    if effets["versant"] <= -0.5:
        ligne("versant", f"Versant {NOMS[x['orient']]}, hors des versants visés", effets["versant"])
    if effets["vent"] >= 0.5:
        charge = "Neige accumulée sous le" if x["face_vent"] > 0.3 else "Neige déplacée par le"
        ligne("vent", f"{charge} {vent_de(x['vent_dir'])} depuis 48 h", effets["vent"])
    if effets["neige_fraiche"] >= 0.5:
        ligne("neige_fraiche", f"Jusqu'à {round(x['hn72'])} cm de neige en 72 h", effets["neige_fraiche"])
    if effets["sous_couche"] >= 0.5:
        ligne("sous_couche", "Vieille poudre sous la neige récente : c'est la couche fragile que cite le bulletin", effets["sous_couche"])
    if effets["redoux"] >= 0.5:
        ligne("redoux", f"Pluie sur la neige ({round(x['pluie'])} mm)" if x["pluie"] >= 2 else "La neige chauffe et s'humidifie au soleil", effets["redoux"])
    if effets["terrain"] >= 0.5:
        ligne("terrain", "Barres, goulet ou replat sous la pente : une chute y aurait de lourdes suites", effets["terrain"])
    if effets["glacier"] >= 0.5:
        ligne("glacier", "Glacier : crevasses possibles", effets["glacier"])
    if effets["donnees"] >= 0.5:
        ligne("donnees", "Données anciennes ou bulletin absent" if x["force"] else "Marge pour l'incertitude de la prévision", effets["donnees"])
    return sorted(sortie, key=lambda f: -f["effet"])
