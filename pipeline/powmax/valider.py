"""Contrôle des données publiées : forme (contrats.ts) et, surtout, règles de sécurité (CLAUDE.md).

    uv run python -m powmax.valider

Une erreur bloque la publication (voir maj.py) : mieux vaut afficher les données d'il y a trois heures,
avec leur heure, que des données fausses. Un avertissement se signale sans bloquer.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

from .config import DIRECT, EMPRISE, HEURES_CRENEAUX, JOURS_FRISE, JOURS_PREVISION, ORIENTATIONS, PARIS, STATIONS, STATIQUE

GENRES_CHUTE = ("legere", "dense", "lourde", "ventee", "mouillee")
TYPES_NEIGE = ("poudreuse", "fraiche", "froide", "ventee", "printemps", "croute", "dure", "humide", "insuffisante")
CONSEILS = ("favorable", "prudence", "a_eviter", "non_skiable")
IDS = tuple(s.id for s in STATIONS)
NB_CRENEAUX = JOURS_PREVISION * len(HEURES_CRENEAUX)

# Méthode de réduction élémentaire : niveau BERA -> pente (p90) à partir de laquelle on renonce.
SEUIL_PENTE = {2: 40.0, 3: 35.0, 4: 30.0, 5: 0.0}
# Recopiées du modèle à dessein : le contrôle refait le raisonnement de son côté, il ne croit pas le calcul sur parole.
MARGE_ALTITUDE, MARGE_VERSANT = 100, 35
COUVERTURE_MIN = 0.95       # part des faces qui doivent avoir des conditions
AGE_MAX = dt.timedelta(hours=24)
# Aucune pente n'est jamais « sûre » : ces mots ne doivent apparaître dans aucun texte généré.
MOTS_INTERDITS = re.compile(r"\bsûre?s?\b|sans danger|sans risque|aucun (danger|risque)|risque nul|en toute sécurité", re.IGNORECASE)


class Rapport:
    def __init__(self) -> None:
        self.erreurs: list[str] = []
        self.avertissements: list[str] = []
        # Fichiers annexes (frise, tendance) où l'on a trouvé des erreurs : maj.py les retire au lieu de tout bloquer.
        self.a_retirer: dict[str, list[str]] = {}

    def exiger(self, condition: bool, message: str) -> bool:
        if not condition:
            self.erreurs.append(message)
        return bool(condition)

    def souhaiter(self, condition: bool, message: str) -> None:
        if not condition:
            self.avertissements.append(message)


def _lire(dossier: Path, nom: str, r: Rapport, bloquant: bool = True):
    f = dossier / nom
    if not f.exists():
        (r.erreurs if bloquant else r.avertissements).append(f"{nom} : fichier absent")
        return None
    try:
        # NaN et Infinity passent en Python mais font échouer JSON.parse dans le navigateur.
        def refuser(c: str):
            raise ValueError(f"valeur {c} interdite en JSON")
        return json.loads(f.read_text(encoding="utf-8"), parse_constant=refuser)
    except ValueError as e:
        r.erreurs.append(f"{nom} : JSON illisible ({e})")
        return None


def _bornes(v, lo, hi) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


# ─────────────────────────────── statique ───────────────────────────────


def controler_faces(faces, r: Rapport) -> dict[str, dict]:
    par_id: dict[str, dict] = {}
    if not faces:
        return par_id
    for f in faces["features"]:
        p = f["properties"]
        i = p.get("id", "?")
        r.exiger(i not in par_id, f"faces : identifiant en double {i}")
        par_id[i] = p
        r.exiger(p.get("station") in IDS, f"faces {i} : station inconnue {p.get('station')!r}")
        r.exiger(p.get("orientation") in ORIENTATIONS, f"faces {i} : orientation {p.get('orientation')!r}")
        r.exiger(_bornes(p.get("pente_p90"), 10, 75), f"faces {i} : pente_p90 {p.get('pente_p90')!r}")
        r.exiger(_bornes(p.get("alt_min"), 800, 3600) and _bornes(p.get("alt_max"), 800, 3650) and p["alt_min"] < p["alt_max"], f"faces {i} : altitudes")
        r.exiger(len(p.get("horizon") or []) == 36, f"faces {i} : horizon doit avoir 36 valeurs")
        lon, lat = p["centre"]
        r.exiger(EMPRISE[0] <= lon <= EMPRISE[2] and EMPRISE[1] <= lat <= EMPRISE[3], f"faces {i} : centre hors emprise")
        r.exiger(p["entree"][2] > p["sortie"][2], f"faces {i} : l'entrée doit être plus haute que la sortie")
        r.exiger("interdite" in p and (p["interdite"] is None or bool(p["interdite"])), f"faces {i} : on ne sait pas si le ski y est interdit, relancer powmax.terrain.zones")
    noms = [p["nom"] for p in par_id.values()]
    r.souhaiter(len(noms) == len(set(noms)), f"faces : {len(noms) - len(set(noms))} noms en double")
    for s in IDS:
        r.souhaiter(any(p["station"] == s for p in par_id.values()), f"faces : aucune face pour {s}")
    return par_id


def controler_acces(acces, faces: dict, remontees, r: Rapport) -> None:
    if acces is None:
        return
    ids = {f["properties"]["id"] for f in remontees["features"]} if remontees else None
    manquantes = [i for i in faces if i not in acces]
    r.souhaiter(not manquantes, f"acces : {len(manquantes)} faces sans entrée (ex. {manquantes[:3]})")
    r.souhaiter(not [i for i in acces if i not in faces], "acces : des entrées visent des faces qui n'existent plus, relancer powmax.itineraires")
    for i, a in acces.items():
        r.exiger(not a["options"] or not (faces.get(i) or {}).get("interdite"), f"acces {i} : un itinéraire mène à une face où le ski est interdit")
        for o in a["options"]:
            for x in o["remontees"]:
                r.exiger(ids is None or x in ids, f"acces {i} : remontée inconnue {x}")
            r.exiger(bool(o["segments"]) and bool(o["etapes"]), f"acces {i} : option vide")
            r.exiger(o["origine"] != "calcule" or any("non vérifié" in t for t in o["avertissements"]), f"acces {i} : tracé calculé sans la mention « non vérifié sur le terrain »")
            r.exiger(isinstance(o.get("engage"), bool), f"acces {i} : on ne sait pas si cet accès est engagé, relancer powmax.itineraires")
            r.exiger(_bornes(o["montee_a_pied_m"], 0, 450), f"acces {i} : montée à pied de {o['montee_a_pied_m']} m")
            # Sans ces pentes, l'interface ne peut pas signaler un trajet trop raide pour le risque du jour.
            if r.exiger(_bornes(o.get("pente_max_approche"), 0, 60) and _bornes(o.get("pente_max_descente"), 0, 75), f"acces {i} : pentes du trajet absentes ou aberrantes"):
                vue = max((s["pente_max"] for s in o["segments"] if s.get("type") in ("traversee", "montee")), default=0)
                r.exiger(o["pente_max_approche"] >= vue - 0.5, f"acces {i} : approche annoncée à {o['pente_max_approche']}°, un passage à {vue}°")
            # Sans ce relevé, l'interface ne peut pas signaler un chemin qui passe sous une pente dangereuse.
            dessus = o.get("domine_par")
            r.exiger(isinstance(dessus, list) and all(x["face"] in faces and x["m"] > 0 for x in dessus), f"acces {i} : on ne sait pas quelles faces dominent ce trajet, relancer powmax.itineraires")


def _anneaux_ok(liste) -> list[int]:
    """Rangs des polygones mal codés : anneaux d'entiers, au moins trois points, par paires (forets.json, batiments.json)."""
    entier = lambda v: isinstance(v, int) and not isinstance(v, bool)
    anneau_ok = lambda a: isinstance(a, list) and len(a) >= 6 and len(a) % 2 == 0 and all(entier(v) for v in a)
    return [i for i, f in enumerate(liste) if not (isinstance(f, list) and f and all(anneau_ok(a) for a in f))]


def _origine_ok(x) -> bool:
    o, pas = x.get("origine"), x.get("pas")
    return isinstance(o, list) and len(o) == 2 and _bornes(o[0], -180, 180) and _bornes(o[1], -90, 90) and _bornes(pas, 1e-7, 1e-3)


def controler_forets(forets, r: Rapport) -> None:
    """Fond « Hiver simulé » : sans forêts lisibles, il peindrait de la neige sur les arbres. Un avertissement seulement :
    le fond affiche alors sa panne, et les conditions du jour doivent paraître quand même."""
    if forets is None:
        return
    if not _origine_ok(forets):
        r.souhaiter(False, "forets : origine ou pas absents")
        return
    for cle in ("fermees", "ouvertes"):
        liste = forets.get(cle)
        if not isinstance(liste, list):
            r.souhaiter(False, f"forets : liste {cle} absente")
            continue
        mal = _anneaux_ok(liste)
        r.souhaiter(not mal, f"forets : {len(mal)} {cle} mal formées, dont la n° {mal[0] if mal else ''}")
    r.souhaiter(bool(forets.get("fermees")), "forets : aucune forêt fermée, le fond « Hiver simulé » serait faux")


def controler_batiments(batiments, r: Rapport) -> None:
    """Bâtiments du relief 3D : un défaut les retire de la carte, pas plus. Avertissement seulement."""
    if batiments is None:
        return
    if not _origine_ok(batiments):
        r.souhaiter(False, "batiments : origine ou pas absents")
        return
    h, c = batiments.get("hauteurs"), batiments.get("contours")
    if not (isinstance(h, list) and isinstance(c, list) and len(h) == len(c)):
        r.souhaiter(False, "batiments : hauteurs et contours absents ou de longueurs différentes")
        return
    r.souhaiter(all(_bornes(x, 1, 120) for x in h), "batiments : hauteur hors de 1 à 120 m")
    mal = _anneaux_ok(c)
    r.souhaiter(not mal, f"batiments : {len(mal)} contours mal formés, dont le n° {mal[0] if mal else ''}")


def controler_routes(routes, r: Rapport, nom: str = "routes") -> None:
    """Routes déneigées et chemins du fond « Hiver simulé » : un défaut les retire du décor, pas plus. Avertissement seulement."""
    if routes is None:
        return
    if not _origine_ok(routes):
        r.souhaiter(False, f"{nom} : origine ou pas absents")
        return
    l, t = routes.get("largeurs"), routes.get("traces")
    if not (isinstance(l, list) and isinstance(t, list) and len(l) == len(t)):
        r.souhaiter(False, f"{nom} : largeurs et traces absentes ou de longueurs différentes")
        return
    r.souhaiter(all(_bornes(x, 1, 40) for x in l), f"{nom} : largeur hors de 1 à 40 m")
    entier = lambda v: isinstance(v, int) and not isinstance(v, bool)
    mal = [i for i, a in enumerate(t) if not (isinstance(a, list) and len(a) >= 4 and len(a) % 2 == 0 and all(entier(v) for v in a))]
    r.souhaiter(not mal, f"{nom} : {len(mal)} tracés mal formés, dont le n° {mal[0] if mal else ''}")


def controler_zones(zones, r: Rapport) -> None:
    for z in (zones or {}).get("features", []):
        p = z["properties"]
        r.exiger(all(p.get(c) for c in ("nom", "regle", "source")), f"zones : {p.get('nom')!r} sans règle ou sans texte officiel")


# ─────────────────────────────── direct ───────────────────────────────


def niveau_attendu(jour: dict, face: dict) -> int:
    """Niveau le plus fort de la journée parmi les paliers d'altitude que touche la face, à 100 m près."""
    fort = lambda p: max(p["matin"], p["apres_midi"])
    touches = [fort(p) for p in jour["paliers"]
               if (p["de"] is None or face["alt_max"] >= p["de"] - MARGE_ALTITUDE) and (p["a"] is None or face["alt_min"] <= p["a"] + MARGE_ALTITUDE)]
    return max(touches or [fort(p) for p in jour["paliers"]] or [3])


def versant_vise(jour: dict, face: dict, niveau: int) -> bool:
    """La face est-elle dans les versants du bulletin ? Toujours à partir du niveau 4, ou s'il n'en cite aucun."""
    axes = [ORIENTATIONS.index(o) * 45 for o in jour.get("orientations") or []]
    angle = face.get("orientation_deg", ORIENTATIONS.index(face["orientation"]) * 45)
    return niveau >= 4 or not axes or min(abs((angle - a + 180) % 360 - 180) for a in axes) <= MARGE_VERSANT


def controler_conditions(c, faces: dict, bulletin, r: Rapport) -> None:
    if not c:
        return
    r.exiger(not c.get("maquette"), "conditions : ce sont encore des données de démonstration")
    r.exiger(len(c["jours"]) == JOURS_PREVISION, f"conditions : {len(c['jours'])} jours au lieu de {JOURS_PREVISION}")
    r.exiger(c["jours"][0] == dt.datetime.now(PARIS).date().isoformat(), f"conditions : le premier jour est {c['jours'][0]}, pas aujourd'hui")
    r.exiger(tuple(c["heures"]) == HEURES_CRENEAUX, "conditions : heures de créneau inattendues")
    try:
        age = dt.datetime.now(PARIS) - dt.datetime.fromisoformat(c["genere_le"])
        r.exiger(dt.timedelta(minutes=-5) <= age <= AGE_MAX, f"conditions : calculées il y a {age.total_seconds() / 3600:.0f} h")
    except (KeyError, ValueError, TypeError):
        r.exiger(False, "conditions : heure de calcul absente ou illisible")
    absentes = [i for i in faces if i not in c["faces"]]
    r.exiger(len(absentes) <= (1 - COUVERTURE_MIN) * len(faces), f"conditions : {len(absentes)} faces sur {len(faces)} sans conditions")
    r.souhaiter(not absentes, f"conditions : {len(absentes)} faces sans conditions (ex. {absentes[:3]})")
    nh = len(HEURES_CRENEAUX)
    bj = {b["date"]: b for b in (bulletin or {}).get("jours", [])}
    for i, f in c["faces"].items():
        face = faces.get(i)
        for cle in ("q", "d"):
            r.exiger(len(f[cle]) == NB_CRENEAUX and all(_bornes(v, 0, 100) for v in f[cle]), f"conditions {i} : tableau {cle} invalide")
        r.exiger(len(f["n"]) == NB_CRENEAUX and all(t in TYPES_NEIGE for t in f["n"]), f"conditions {i} : types de neige invalides")
        if not r.exiger([j["date"] for j in f["jours"]] == c["jours"], f"conditions {i} : jours incohérents"):
            continue
        for k, j in enumerate(f["jours"]):
            ou = f"conditions {i} {j['date']}"
            r.exiger(j["conseil"] in CONSEILS, f"{ou} : conseil {j['conseil']!r}")
            r.exiger(j["niveau_bera"] in (1, 2, 3, 4, 5), f"{ou} : niveau BERA {j['niveau_bera']!r}")
            lim = j.get("pente_limite", "absente")
            r.exiger(lim is None or lim in (0, 30, 35, 40), f"{ou} : pente limite {lim!r}")
            r.exiger(_bornes(j["score"], 0, 100), f"{ou} : score {j['score']!r}")
            textes = [j["resume"], *(x["texte"] for x in j["facteurs"])]
            for t in textes:
                m = MOTS_INTERDITS.search(t or "")
                r.exiger(m is None, f"{ou} : formulation interdite « {m and m.group(0)} »")
            r.exiger(bool(j["resume"].strip()), f"{ou} : résumé vide")

            # ── Règles de sécurité ──
            exclue = j["conseil"] in ("a_eviter", "non_skiable")
            d = f["d"][k * nh:(k + 1) * nh]
            r.exiger(not exclue or j["score"] == 0, f"{ou} : {j['conseil']} mais classée (score {j['score']})")
            if not exclue:
                r.exiger(min(d) < 60, f"{ou} : danger ≥ 60 toute la journée mais « {j['conseil']} »")
                r.exiger(j["conseil"] != "favorable" or j["bera_officiel"], f"{ou} : « favorable » sur un danger seulement estimé")
                r.exiger(j["conseil"] != "favorable" or max(d) < 40, f"{ou} : « favorable » alors que le danger atteint {max(d)}")
                if j["meilleure_heure"] in HEURES_CRENEAUX:
                    r.exiger(d[HEURES_CRENEAUX.index(j["meilleure_heure"])] < 60, f"{ou} : meilleure heure à un moment où le danger est ≥ 60")
            if face:
                p90, officiel = face["pente_p90"], bj.get(j["date"])
                if not r.exiger(officiel is not None, f"{ou} : ce jour manque au bulletin"):
                    continue
                attendu = niveau_attendu(officiel, face)
                r.exiger(j["niveau_bera"] >= attendu, f"{ou} : niveau {j['niveau_bera']}, le bulletin dit {attendu} à cette altitude")
                # Hors des versants visés, la méthode retire un degré, jamais plus.
                vise = versant_vise(officiel, face, j["niveau_bera"])
                plafond = SEUIL_PENTE.get(j["niveau_bera"] - (not vise))
                r.exiger(plafond is None or (_bornes(lim, 0, plafond)), f"{ou} : pente limite {lim!r} trop haute pour un risque {j['niveau_bera']}")
                seuil = SEUIL_PENTE.get(j["niveau_bera"])
                if seuil is not None and p90 >= seuil and vise:
                    r.exiger(exclue, f"{ou} : pente {p90:.0f}°, risque {j['niveau_bera']}, versant {face['orientation']} visé, devrait être « à éviter »")
                if (bulletin or {}).get("etat") != "a_jour" and k == 0:
                    r.exiger(j["niveau_bera"] >= 3, f"{ou} : bulletin non à jour, niveau supposé < 3")
                    r.exiger(not (p90 >= 30 and j["conseil"] == "favorable"), f"{ou} : « favorable » à {p90:.0f}° sans bulletin à jour")


def controler_grille(g, r: Rapport) -> None:
    if not g:
        return
    na, no, ns, np_ = len(g["altitudes"]), len(g["orientations"]), len(g["stations"]), len(g["pentes"])
    r.exiger(tuple(g["orientations"]) == ORIENTATIONS, "grille : ordre des orientations")
    r.exiger(g["altitudes"] == sorted(g["altitudes"]), "grille : altitudes non croissantes")
    n = len(g["jours"]) * len(g["heures"])
    r.exiger(len(g["q"]) == len(g["n"]) == n * ns * na * no, f"grille : taille q/n {len(g['q'])} ≠ {n * ns * na * no}")
    r.exiger(len(g["d"]) == n * na * no * np_, f"grille : taille d {len(g['d'])} ≠ {n * na * no * np_}")
    r.exiger(all(_bornes(v, 0, 100) for v in g["q"]) and all(_bornes(v, 0, 100) for v in g["d"]), "grille : valeurs hors 0–100")
    r.exiger(all(_bornes(v, 0, len(TYPES_NEIGE) - 1) for v in g["n"]), "grille : index de type de neige invalide")


def controler_meteo(m, r: Rapport) -> None:
    if not m:
        return
    for s in IDS:
        x = m["stations"].get(s)
        if not r.exiger(x is not None, f"meteo : {s} absente"):
            continue
        r.exiger(len(x["jours"]) == JOURS_PREVISION, f"meteo {s} : {len(x['jours'])} jours")
        r.exiger(len(x["horaire"]["temps"]) == 72, f"meteo {s} : {len(x['horaire']['temps'])} heures au lieu de 72")
        for j in x["jours"]:
            for nv, n in j["neige_cm"].items():
                r.exiger(0 <= n["min"] <= n["med"] <= n["max"] <= 200, f"meteo {s} {j['date']} {nv} : neige {n}")
            for nv in j["t_min"]:
                r.exiger(-45 <= j["t_min"][nv] <= j["t_max"][nv] <= 35, f"meteo {s} {j['date']} {nv} : températures {j['t_min'][nv]} / {j['t_max'][nv]}")


def controler_bulletin(b, r: Rapport) -> None:
    if not b:
        return
    r.exiger(b["etat"] in ("a_jour", "perime", "absent"), f"bulletin : état {b['etat']!r}")
    r.exiger(len(b["jours"]) == JOURS_PREVISION, f"bulletin : {len(b['jours'])} jours")
    frais = b["etat"] == "a_jour"
    for j in b["jours"]:
        niveaux = [p[m] for p in j["paliers"] for m in ("matin", "apres_midi")]
        if r.exiger(bool(niveaux) and all(n in (1, 2, 3, 4, 5) for n in niveaux), f"bulletin {j['date']} : niveaux par altitude absents ou illisibles"):
            r.exiger(j["niveau_max"] == max(niveaux), f"bulletin {j['date']} : niveau {j['niveau_max']!r} annoncé, {max(niveaux)} dans le détail")
        r.exiger(all(o in ORIENTATIONS for o in j["orientations"]), f"bulletin {j['date']} : orientations {j['orientations']}")
        r.exiger(frais or (not j["officiel"] and j["niveau_max"] >= 3), f"bulletin {j['date']} : {b['etat']}, mais donné pour officiel ou sous le niveau 3")
    if frais:
        r.exiger(any(j["officiel"] for j in b["jours"][:2]), "bulletin : « à jour » sans couvrir ni aujourd'hui ni demain")
        try:
            fini = dt.datetime.fromisoformat(b["valide_jusqu_a"]) < dt.datetime.now(PARIS)
        except (KeyError, ValueError, TypeError):
            fini = True
        r.exiger(not fini, "bulletin : « à jour » alors que sa validité est passée ou inconnue")
    r.souhaiter(b["etat"] == "a_jour", f"bulletin avalanche {b['etat']}")


def controler_frise(f, meteo, conditions, faces: dict, r: Rapport) -> None:
    """La frise doit dire la même chose que le reste du site, et ne donner de fourchette qu'à ce qui est à venir."""
    auj = f["aujourdhui"]
    r.exiger(auj == dt.datetime.now(PARIS).date().isoformat(), f"frise : calculée pour le {auj}, pas pour aujourd'hui")
    r.exiger(len(f["scenarios"]) <= f["n_scenarios"], f"frise : {f['n_scenarios']} scénarios pour {len(f['scenarios'])} modèles")
    r.exiger(f["genere_le"] == (meteo or {}).get("genere_le"), "frise : calculée à une autre heure que la météo")
    nh = len(HEURES_CRENEAUX)
    for s in IDS:
        x = f["stations"][s]
        dates = [j["date"] for j in x["jours"]]
        d0 = dt.date.fromisoformat(dates[0])
        r.exiger(dates == [(d0 + dt.timedelta(k)).isoformat() for k in range(len(dates))], f"frise {s} : jours qui ne se suivent pas")
        r.exiger(auj in dates and f["detail_jusqu_au"] in dates, f"frise {s} : aujourd'hui ou J+6 absent")
        r.souhaiter(len(dates) == 2 * JOURS_FRISE + 1, f"frise {s} : {len(dates)} jours au lieu de {2 * JOURS_FRISE + 1}")
        prevu = {j["date"]: j["neige_cm"] for j in ((meteo or {}).get("stations") or {}).get(s, {}).get("jours", [])}
        meteo_t = {j["date"]: {i: {"min": j["t_min"][i], "max": j["t_max"][i]} for i in j["t_min"]}
                   for j in ((meteo or {}).get("stations") or {}).get(s, {}).get("jours", [])}
        for j in x["jours"]:
            ou = f"frise {s} {j['date']}"
            for nv, n in j["neige_cm"].items():
                r.exiger(0 <= n["min"] <= n["med"] <= n["max"] <= 300, f"{ou} {nv} : neige {n}")
                r.exiger(j["date"] >= auj or n["min"] == n["max"], f"{ou} {nv} : une fourchette sur le passé")
            r.exiger(j["date"] not in prevu or prevu[j["date"]] == j["neige_cm"], f"{ou} : la neige n'est pas celle de meteo.json")
            tiers = j.get("tiers_cm") or {}
            r.exiger(set(tiers) == set(j["neige_cm"]), f"{ou} : neige par tiers de journée, altitudes {sorted(tiers)}")
            for nv, t in tiers.items():
                r.exiger(t is None or (len(t) == 3 and all(isinstance(x["med"], int) and 0 <= x["min"] <= x["med"] <= x["max"] <= 300 for x in t)
                                       and sum(x["med"] for x in t) == j["neige_cm"][nv]["med"]
                                       and (j["date"] >= auj or all(x["min"] == x["max"] for x in t))),
                         f"{ou} {nv} : tiers {t}, le jour fait {j['neige_cm'][nv]['med']} cm")
            loin = j["date"] > f["detail_jusqu_au"]
            r.exiger(j["chute"] is None if not loin else all(_bornes(x, 0, 100) for x in j["chute"].values()), f"{ou} : chance d'une vraie chute {j['chute']}")
            if j["t"] is not None:
                r.exiger(set(j["t"]) == set(j["neige_cm"]) and all(-50 <= x["min"] <= x["max"] <= 40 for x in j["t"].values()), f"{ou} : températures {j['t']}")
            r.exiger(j["date"] not in meteo_t or meteo_t[j["date"]] == j["t"], f"{ou} : les températures ne sont pas celles de meteo.json")
            r.exiger(set(j["en_tombant"]) == set(j["neige_cm"]), f"{ou} : neige qui tombe, altitudes {sorted(j['en_tombant'])}")
            for nv, c in j["en_tombant"].items():
                if c is None:
                    continue
                r.exiger(j["neige_cm"][nv]["med"] >= 1, f"{ou} {nv} : une note de neige qui tombe sans neige")
                r.exiger(0 <= c["q_min"] <= c["q"] <= c["q_max"] <= 100 and (c["q_min"] == c["q_max"] or loin), f"{ou} {nv} : neige qui tombe notée {c['q_min']} / {c['q']} / {c['q_max']}")
                r.exiger(c["genre"] in GENRES_CHUTE and -40 <= c["t"] <= 15 and _bornes(c["vent"], 0, 250) and _bornes(c["pluie"], 0, 100), f"{ou} {nv} : neige qui tombe {c}")
            if j["q"] is not None:
                r.exiger(0 <= j["q_min"] <= j["q"] <= j["q_max"] <= 100, f"{ou} : note {j['q_min']} / {j['q']} / {j['q_max']}")
                r.exiger(j["q_min"] == j["q_max"] or loin, f"{ou} : une fourchette sur une note détaillée")
                r.exiger(_bornes(j["mieux"], j["q"] - 1, 100) and _bornes(j["poudre"], 0, 100) and j["type"] in TYPES_NEIGE, f"{ou} : détail de la neige")
        # la note des sept jours est celle de la carte : moyenne des faces au prorata de leur surface
        ici = [(p["surface_ha"], conditions["faces"][i]["q"]) for i, p in faces.items()
               if p["station"] == s and not p.get("interdite") and i in (conditions or {}).get("faces", {})]
        for k, jour in enumerate((conditions or {}).get("jours", [])):
            j = next((j for j in x["jours"] if j["date"] == jour), None)
            if j and j["q"] is not None and ici:
                attendu = sum(ha * sum(q[k * nh:(k + 1) * nh]) / nh for ha, q in ici) / sum(ha for ha, _ in ici)
                r.exiger(abs(j["q"] - attendu) <= 1, f"frise {s} {jour} : note {j['q']}, la carte dit {attendu:.1f}")
        r.exiger([x["semaines"][0]["du"], x["semaines"][-1]["au"]] == [dates[0], dates[-1]], f"frise {s} : semaines incomplètes")
        for w in x["semaines"]:
            for nv, n in w["neige_cm"].items():
                total = sum(j["neige_cm"][nv]["med"] for j in x["jours"] if w["du"] <= j["date"] <= w["au"])
                r.exiger(n["med"] == total and n["min"] <= total <= n["max"], f"frise {s} semaine du {w['du']} : {n}, les jours font {total} cm")


def controler_tendance(t, r: Rapport) -> None:
    """Une tendance n'affirme rien sans assez d'hivers pour le dire, et ses fourchettes sont dans l'ordre."""
    r.exiger(1 <= len(t["periodes"]) <= 5, f"tendance : {len(t['periodes'])} périodes")
    ordre = lambda n: 0 <= n["p10"] <= n["p50"] <= n["p90"] <= 900
    for p in t["periodes"]:
        ou = f"tendance du {p['du']} au {p['au']}"
        r.exiger(dt.date.fromisoformat(p["du"]) < dt.date.fromisoformat(p["au"]), f"{ou} : dates")
        r.exiger(ordre(p["normale"]), f"{ou} : normale {p['normale']}")
        x = p["modele"]
        r.exiger(x is None or (ordre(x) and _bornes(x["part"], 0, 100) and x["scenarios"] >= 30 and (x["ecart_t"] is None or _bornes(x["ecart_t"], -9, 9))), f"{ou} : prévision saisonnière {x}")
        r.exiger(all(p[v] in ("plus", "moins", "partage", None) for v in ("verdict", "verdict_hivers")), f"{ou} : verdict {p['verdict']!r}")
        r.exiger(p["verdict_hivers"] is None or len(p["hivers"]) >= 5, f"{ou} : un verdict sur {len(p['hivers'])} hivers")
        r.exiger((p["verdict"] is None) == (x is None and p["verdict_hivers"] is None), f"{ou} : un verdict sans rien pour le fonder")
        r.exiger(0 <= p["au_dessus"] <= len(p["hivers"]) and all(_bornes(h["cm"], 0, 900) for h in p["hivers"]), f"{ou} : hivers comparables")
    m, n, a = t["manteau"], t["enso"], t["ao"]
    r.exiger(m is None or (_bornes(m["cm"], 0, 700) and ordre(m["normale"]) and 0 <= m["rang"] <= m["sur"]), f"tendance : manteau {m}")
    r.exiger(n is None or (_bornes(n["ecart"], -5, 5) and n["classe"] in (-2, -1, 0, 1, 2)), "tendance : El Niño")
    if a is not None:
        r.exiger(len(a["jours"]) == len(a["bas"]) == len(a["median"]) == len(a["haut"]) >= 5, "tendance : oscillation arctique, jours")
        r.exiger(all(b <= x <= h for b, x, h in zip(a["bas"], a["median"], a["haut"])), "tendance : oscillation arctique, fourchette")


def _annexe(direct: Path, nom: str, controler, r: Rapport) -> None:
    a = Rapport()
    x = _lire(direct, nom, a, bloquant=False)
    if x:
        try:
            controler(x, a)
        except Exception as e:  # noqa: BLE001 - une annexe mal formée ne doit pas arrêter le contrôle du reste
            a.erreurs.append(f"{nom} : mal formé ({type(e).__name__} : {e})")
    r.avertissements += a.avertissements
    if a.erreurs:
        r.a_retirer[nom] = a.erreurs


def valider(direct: Path = DIRECT) -> Rapport:
    """`direct` : dossier des fichiers du modèle. maj.py y met l'essai du jour, avant de le publier."""
    r = Rapport()
    faces = controler_faces(_lire(STATIQUE, "faces.geojson", r), r)
    remontees = _lire(STATIQUE, "remontees.geojson", r)
    for nom in ("pistes.geojson", "reperes.geojson", "terrain.json"):
        _lire(STATIQUE, nom, r, bloquant=False)
    controler_acces(_lire(STATIQUE, "acces.json", r, bloquant=False), faces, remontees, r)
    controler_zones(_lire(STATIQUE, "zones.geojson", r, bloquant=False), r)
    controler_forets(_lire(STATIQUE, "forets.json", r, bloquant=False), r)
    controler_batiments(_lire(STATIQUE, "batiments.json", r, bloquant=False), r)
    controler_routes(_lire(STATIQUE, "routes.json", r, bloquant=False), r)
    controler_routes(_lire(STATIQUE, "chemins.json", r, bloquant=False), r, "chemins")
    bulletin = _lire(direct, "bulletin.json", r)
    controler_bulletin(bulletin, r)
    conditions = _lire(direct, "conditions.json", r)
    controler_conditions(conditions, faces, bulletin, r)
    controler_grille(_lire(direct, "grille.json", r, bloquant=False), r)
    meteo = _lire(direct, "meteo.json", r)
    controler_meteo(meteo, r)
    _annexe(direct, "frise.json", lambda x, a: controler_frise(x, meteo, conditions, faces, a), r)
    _annexe(direct, "tendance.json", controler_tendance, r)
    domaine = _lire(DIRECT, "domaine.json", r, bloquant=False)
    if domaine:
        r.souhaiter(all(s in domaine["stations"] for s in IDS), "domaine : station manquante")
    for s in _lire(DIRECT, "sources.json", r, bloquant=False) or []:
        r.souhaiter(s["etat"] == "ok", f"source {s['nom']} : {s['etat']} ({s.get('detail') or 'sans détail'})")
    for d in (STATIQUE, DIRECT):
        for f in d.glob(".maquette-*"):
            r.souhaiter(False, f"{f.name.removeprefix('.maquette-')} : encore une maquette")
    return r


def main() -> int:
    r = valider()
    for m in r.avertissements:
        print("  attention :", m)
    r.erreurs += [m for erreurs in r.a_retirer.values() for m in erreurs]
    # Une même faute se répète souvent sur 150 faces : on montre les premières.
    for m in r.erreurs[:40]:
        print("  ERREUR :", m)
    if len(r.erreurs) > 40:
        print(f"  … et {len(r.erreurs) - 40} autres erreurs")
    print(f"{len(r.erreurs)} erreur(s), {len(r.avertissements)} avertissement(s)")
    return 1 if r.erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
