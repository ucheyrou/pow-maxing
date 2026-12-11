"""Bulletin d'estimation du risque d'avalanche (massif Vanoise, n° 10).

Trois sources, de la plus fraîche à la plus complète :
  - flux EAWS de Météo-France, jour J et J+1 (le fichier du lendemain sort vers 16 h 30 : 404 avant, c'est normal) ;
  - XML de l'archive data.gouv (2 jours de retard) pour l'altitude de coupure, l'enneigement, la neige fraîche ;
  - API officielle Météo-France si METEOFRANCE_API_KEY est défini (facultatif).
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import httpx

from .. import config
from . import _http

ID = "bera"
NOM = "Météo-France, bulletin avalanche"
ROLE = "Risque d'avalanche officiel"
URL = "https://meteofrance.com/meteo-montagne/alpes-du-nord/risques-avalanche"   # page lisible, celle qu'on montre
EAWS = "https://static.avalanche.report/eaws_bulletins/{j}/{j}-FR.json"
ARCHIVE = "https://files.data.gouv.fr/meteofrance/data/BULLETIN/BRA/{d:%Y}/{d:%m}/{d:%d}/xml/"
API_BRA = "https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA"
JOURS_ARCHIVE = 5

NIVEAUX = {"no_snow": 1, "low": 1, "moderate": 2, "considerable": 3, "high": 4, "very_high": 5}
ORIENTATION_FR = {"SW": "SO", "W": "O", "NW": "NO"}
# Codes vérifiés sur 35 bulletins archivés de 2026. Le 6 accompagne les manteaux « plutôt stables » : ce n'est pas une
# situation avalancheuse, on ne l'affiche pas (il pourrait passer pour un feu vert).
SITUATIONS = {1: "Neige fraîche", 2: "Neige ventée", 3: "Sous-couche fragile persistante",
              4: "Neige humide", 5: "Avalanches de glissement"}
# Le code 3 vient du XML, vieux d'un ou deux jours : le texte du jour peut citer la couche fragile avant lui.
COUCHE_FRAGILE = re.compile(r"\bcouches?\s+(?:fragiles?|de\s+faible\s+coh[ée]sion)\b", re.IGNORECASE)


def _niveau(valeur: str | None) -> int:
    # Dans le doute, plus dangereux : une valeur inconnue vaut 3.
    return NIVEAUX.get(valeur or "", 3)


def _orientations(aspects) -> list[str]:
    o = {ORIENTATION_FR.get(a, a) for a in aspects or []}
    o = [a for a in config.ORIENTATIONS if a in o]
    return o or list(config.ORIENTATIONS)   # absent : toutes, par prudence


def _borne(e, cle) -> int | None:
    """Altitude en mètres. Le flux l'écrit en TEXTE ("1800"). Toute autre valeur : pas de borne, donc partout."""
    try:
        return int(float((e or {}).get(cle)))
    except (TypeError, ValueError):
        return None


def _paliers(notes: list[tuple]) -> list[dict]:
    """Notes (de, a, période, niveau) → tranches d'altitude disjointes et sans trou, du bas vers le haut.

    Plusieurs notes sur une même tranche : on garde la plus forte. Une période ou une tranche sans note prend, elle
    aussi, le niveau le plus fort disponible.
    """
    seuils = sorted({x for de, a, _, _ in notes for x in (de, a) if x is not None})
    bords = [None, *seuils, None]
    plus_fort = max(n for *_, n in notes)
    tranches: list[dict] = []
    for bas, haut in zip(bords[:-1], bords[1:]):
        ici = [(periode, n) for de, a, periode, n in notes
               if (de is None or (bas is not None and bas >= de)) and (a is None or (haut is not None and haut <= a))]
        matin = max((n for periode, n in ici if periode != "later"), default=None)
        apres = max((n for periode, n in ici if periode != "earlier"), default=None)
        if matin is None:
            matin = apres if apres is not None else plus_fort
        if apres is None:
            apres = matin
        if tranches and (tranches[-1]["matin"], tranches[-1]["apres_midi"]) == (matin, apres):
            tranches[-1]["a"] = haut                 # même risque que la tranche du dessous : une seule tranche
        else:
            tranches.append({"de": bas, "a": haut, "matin": matin, "apres_midi": apres})
    return tranches


def analyser_eaws(data: dict) -> dict | None:
    """Extrait le bulletin FR-10 d'un fichier EAWS. None s'il n'y est pas."""
    candidats = [b for b in data.get("bulletins", [])
                 if any(r.get("regionID") == config.REGION_EAWS for r in b.get("regions", []))]
    if not candidats:
        return None
    b = max(candidats, key=lambda x: x.get("publicationTime", ""))
    notes, aspects = [], set()
    for dr in b.get("dangerRatings", []):
        e = dr.get("elevation")
        notes.append((_borne(e, "lowerBound"), _borne(e, "upperBound"), dr.get("validTimePeriod"),
                      _niveau(dr.get("mainValue"))))
        aspects.update(dr.get("aspects") or [])
    if not notes:
        return None                                  # un bulletin sans niveau vaut un bulletin absent
    paliers = _paliers(notes)
    prone = (((b.get("customData") or {}).get("MeteoFrance") or {}).get("avalancheProneLocation") or {}).get("aspects")
    return {
        "emis_le": b.get("publicationTime"),
        "debut": (b.get("validTime") or {}).get("startTime"),
        "fin": (b.get("validTime") or {}).get("endTime"),
        "niveau_max": max(max(p["matin"], p["apres_midi"]) for p in paliers),
        "orientations": _orientations(prone or aspects),
        "paliers": paliers,
        "stabilite": (b.get("avalancheActivity") or {}).get("comment"),
        "qualite": (b.get("snowpackStructure") or {}).get("comment"),
    }


def _entier(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _niveau_xml(v) -> int | None:
    n = _entier(v)
    return n if n is not None and 1 <= n <= 5 else None


def analyser_xml(texte: str) -> dict | None:
    try:
        racine = ET.fromstring(texte)
    except ET.ParseError:
        return None
    if racine.tag != "BULLETINS_NEIGE_AVALANCHE":
        return None
    risque = racine.find("CARTOUCHERISQUE/RISQUE")
    pente = racine.find("CARTOUCHERISQUE/PENTE")
    ens = racine.find("ENNEIGEMENT")
    j2 = racine.findtext("CARTOUCHERISQUE/CommentaireRisqueJ2")
    sat = racine.find("STABILITE/SitAvalTyp")
    return {
        "date": (racine.get("DATEBULLETIN") or "")[:10],
        "valide_jusqu_a": racine.get("DATEVALIDITE"),
        "altitude_coupure": _entier(risque.get("ALTITUDE")) if risque is not None else None,
        "risque_bas": _niveau_xml(risque.get("RISQUE1")) if risque is not None else None,
        "evolution_bas": _niveau_xml(risque.get("EVOLURISQUE1")) if risque is not None else None,
        "risque_haut": _niveau_xml(risque.get("RISQUE2")) if risque is not None else None,
        "evolution_haut": _niveau_xml(risque.get("EVOLURISQUE2")) if risque is not None else None,
        "niveau_max": _niveau_xml(risque.get("RISQUEMAXI")) if risque is not None else None,
        "niveau_j2": _niveau_xml(risque.get("RISQUEMAXIJ2")) if risque is not None else None,
        "commentaire_j2": (j2 or "").strip() or None,
        "orientations": [ORIENTATION_FR.get(k, k) for k, v in (pente.attrib.items() if pente is not None else [])
                         if k != "COMMENTAIRE" and v == "true"],
        "situations": [{"code": c, "libelle": SITUATIONS[c]} for c in dict.fromkeys(
            _entier(v) for k, v in (sat.attrib.items() if sat is not None else [])) if c in SITUATIONS],
        "neige_fraiche": [{"date": n.get("DATE", "")[:10], "min_cm": _entier(n.get("SS24Min")),
                           "max_cm": _entier(n.get("SS24Max")),
                           "prevu": n.get("DATE", "")[:10] > (racine.get("DATEBULLETIN") or "")[:10]}
                          for n in racine.findall("NEIGEFRAICHE/NEIGE24H")],
        "enneigement": [{"alt": _entier(n.get("ALTI")), "nord_cm": _entier(n.get("N")), "sud_cm": _entier(n.get("S"))}
                        for n in (ens.findall("NIVEAU") if ens is not None else [])],
        "limite_skiable": ({"nord": _entier(ens.get("LimiteNord")), "sud": _entier(ens.get("LimiteSud"))}
                           if ens is not None else None),
        "historique": [{"date": r.get("DATE", "")[:10], "niveau": _entier(r.get("RISQUEMAXI"))}
                       for r in racine.findall("BSH/RISQUES/RISQUE") if _entier(r.get("RISQUEMAXI")) is not None],
    }


def _iso(s: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(s) if s else None
    except ValueError:
        return None
    return d.replace(tzinfo=config.PARIS) if d and d.tzinfo is None else d


def assembler(eaws: dict[str, dict], xml: dict | None, maintenant: datetime, urls: dict) -> dict:
    """eaws : jour -> résultat de analyser_eaws. Renvoie le contenu de bera.json."""
    jours = {}
    for j, b in sorted(eaws.items()):
        jours[j] = {"niveau_max": b["niveau_max"], "orientations": b["orientations"], "commentaire": None,
                    "paliers": b["paliers"]}
    # Repli sur le XML pour son propre jour de validité, si le flux EAWS ne le couvre pas.
    if xml and xml.get("valide_jusqu_a") and xml.get("niveau_max") is not None:
        jv = xml["valide_jusqu_a"][:10]
        if jv not in jours and jv >= maintenant.date().isoformat():
            alt, bas, haut = xml["altitude_coupure"], xml["risque_bas"], xml["risque_haut"]
            # Évolution en cours de journée : l'heure n'est pas donnée, l'après-midi prend le plus fort des deux.
            p = [{"de": None, "a": alt, "matin": bas, "apres_midi": max(bas, xml["evolution_bas"] or bas)},
                 {"de": alt, "a": None, "matin": haut, "apres_midi": max(haut, xml["evolution_haut"] or haut)}] \
                if alt and bas is not None and haut is not None else \
                [{"de": None, "a": None, "matin": xml["niveau_max"], "apres_midi": xml["niveau_max"]}]
            jours[jv] = {"niveau_max": xml["niveau_max"], "orientations": _orientations(xml["orientations"]),
                         "commentaire": "Bulletin XML (archive), plus ancien que le flux EAWS", "paliers": p}

    en_cours = [b for b in eaws.values()
                if _iso(b["debut"]) and _iso(b["fin"]) and _iso(b["debut"]) <= maintenant <= _iso(b["fin"])]
    if en_cours:
        ref, etat = max(en_cours, key=lambda b: b["emis_le"] or ""), "a_jour"
    elif eaws:
        ref = max(eaws.values(), key=lambda b: b["emis_le"] or "")
        etat = "perime" if maintenant - (_iso(ref["emis_le"]) or maintenant) < timedelta(hours=72) else "absent"
    else:
        ref, etat = None, "absent"
    if etat == "absent" and xml and xml.get("date"):
        d = _iso(xml["valide_jusqu_a"])
        if d and maintenant - d < timedelta(hours=72):
            etat = "perime" if maintenant > d else "a_jour"
    situations = list(xml["situations"]) if xml else []
    # Le texte ajoute, jamais il ne retire : dans le doute, plus dangereux.
    if ref and COUCHE_FRAGILE.search(ref["stabilite"] or "") and not any(x["code"] == 3 for x in situations):
        situations.append({"code": 3, "libelle": SITUATIONS[3]})
    xml_sortie = None
    if xml:
        xml_sortie = {"date": xml["date"], "altitude_coupure": xml["altitude_coupure"], "niveau_j2": xml["niveau_j2"],
                      "commentaire_j2": xml["commentaire_j2"], "neige_fraiche": xml["neige_fraiche"],
                      "enneigement": xml["enneigement"], "limite_skiable": xml["limite_skiable"],
                      "historique": xml["historique"]}
    return {
        "etat": etat,
        "source": "Météo-France (flux EAWS)" if eaws else "Météo-France (XML)",
        "url": URL,
        "emis_le": ref["emis_le"] if ref else (xml or {}).get("date"),
        "debut": ref["debut"] if ref else None,
        "fin": ref["fin"] if ref else (xml or {}).get("valide_jusqu_a"),
        "jours": jours,
        "textes": {"resume": None, "stabilite": ref["stabilite"] if ref else None,
                   "qualite": ref["qualite"] if ref else None, "tendance": None},
        "situations": situations,
        "xml": xml_sortie,
    }


# --- réseau --------------------------------------------------------------------------------

async def _eaws(client: httpx.AsyncClient, j: date) -> tuple[dict | None, str]:
    url = EAWS.format(j=j.isoformat())
    rep = await _http.lire(client, url, brut=f"eaws_{j}.json")
    if rep.statut == 404:
        return None, url
    try:
        return rep.json(), url
    except ValueError:
        raise _http.ErreurSource("flux EAWS illisible")


async def _xml_archive(client: httpx.AsyncClient, aujourdhui: date) -> tuple[str | None, str | None]:
    """Dernier XML Vanoise de l'archive, en remontant jusqu'à 5 jours. Renvoie (texte, url)."""
    for k in range(JOURS_ARCHIVE + 1):
        d = aujourdhui - timedelta(days=k)
        base = ARCHIVE.format(d=d)
        rep = await _http.lire(client, base, brut=f"bra_index_{d}.html")
        if rep.statut != 200:
            continue
        liens = re.findall(r'href="([^"]*Vanoise[^"]*\.xml)"', rep.texte, flags=re.I)
        if not liens:
            continue
        url = httpx.URL(base).join(liens[-1])
        x = await _http.lire(client, str(url), brut=f"bra_vanoise_{d}.xml")
        if x.statut == 200:
            return x.texte, str(url)
    return None, None


async def _xml_api(client: httpx.AsyncClient, cle: str) -> tuple[str | None, str | None]:
    rep = await _http.lire(client, API_BRA, params={"id-massif": config.MASSIF_BRA, "format": "xml"},
                           headers={"apikey": cle})
    return (rep.texte, API_BRA) if rep.statut == 200 else (None, None)


async def collecter(client: httpx.AsyncClient):
    maintenant = datetime.now(config.PARIS)
    aujourdhui = maintenant.date()
    notes: list[str] = []
    eaws: dict[str, dict] = {}
    urls: dict[str, str] = {}
    erreur_eaws = None
    for j in (aujourdhui, aujourdhui + timedelta(days=1)):
        try:
            data, url = await _eaws(client, j)
        except _http.ErreurSource as e:
            erreur_eaws = e
            continue
        if data is None:
            if j == aujourdhui + timedelta(days=1):
                continue          # normal avant 16 h 30
            notes.append(f"flux EAWS du {j} absent")
            continue
        b = analyser_eaws(data)
        if b:
            eaws[j.isoformat()] = b
            urls.setdefault("eaws", url)
    if not eaws and erreur_eaws is None:
        # Rien pour aujourd'hui ni demain : essai de la veille, pour au moins un bulletin périmé.
        try:
            data, url = await _eaws(client, aujourdhui - timedelta(days=1))
            b = analyser_eaws(data) if data else None
            if b:
                eaws[(aujourdhui - timedelta(days=1)).isoformat()] = b
                urls["eaws"] = url
        except _http.ErreurSource as e:
            erreur_eaws = e

    xml = None
    cle = os.environ.get("METEOFRANCE_API_KEY")
    texte, url_xml = (None, None)
    if cle:
        try:
            texte, url_xml = await _xml_api(client, cle)
        except _http.ErreurSource as e:
            notes.append(f"API officielle indisponible ({e})")
    if texte is None:
        try:
            texte, url_xml = await _xml_archive(client, aujourdhui)
        except _http.ErreurSource as e:
            notes.append(f"archive XML indisponible ({e})")
    if texte:
        xml = analyser_xml(texte)
        if xml is None:
            notes.append("XML du bulletin illisible")
        else:
            urls["xml"] = url_xml
    elif not notes:
        notes.append("aucun XML trouvé dans l'archive sur 5 jours")

    if not eaws and xml is None:
        ancien = _http.lire_json(config.CACHE / "bera.json")
        raise _http.ErreurSource(str(erreur_eaws) if erreur_eaws else "aucun bulletin disponible") \
            if ancien is None else _http.ErreurSource((str(erreur_eaws) or "aucun bulletin") + " ; cache précédent conservé")

    obj = assembler(eaws, xml, maintenant, urls)
    _http.ecrire_json(config.CACHE / "bera.json", obj)
    detail = "; ".join(notes + ([f"flux EAWS en erreur : {erreur_eaws}"] if erreur_eaws else [])) or None
    return {"date_donnee": obj["emis_le"], "avertissements": [detail] if detail else [],
            "etat_bulletin": obj["etat"], "degrade": bool(erreur_eaws or not eaws)}
