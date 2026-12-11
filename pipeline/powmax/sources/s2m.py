"""S2M : manteau neigeux simulé par Météo-France, massif 10 (Vanoise). Fichier de 11,5 Mo lu en flux."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import httpx

from .. import config
from . import _http

ID = "s2m"
NOM = "Météo-France, simulation S2M"
ROLE = "Hauteur de neige par versant"
URL = "https://www.data.gouv.fr/datasets/donnees-de-modele-de-simulation-nivologique"
FICHIER = "https://files.data.gouv.fr/meteofrance/data/REF_CC/NIVO/donnees_nivologiques_{a}.csv.gz"
ALT_MIN, ALT_MAX = 1200, 3600
EXPO = {0: "N", 45: "NE", 90: "E", 135: "SE", 180: "S", 225: "SO", 270: "O", 315: "NO"}


def lire_lignes(entete: str, lignes: list[str]) -> list[tuple]:
    """(jour, altitude, exposition, pente, cm) pour le massif 10."""
    cols = entete.split(";")
    i = {c: cols.index(c) for c in ("num_massif", "dat", "altitude", "exposition", "pente", "neigetot")}
    sortie = []
    for l in lignes:
        v = l.split(";")
        if len(v) < len(cols) - 1 or v[i["num_massif"]] != str(config.MASSIF_BRA) or not v[i["neigetot"]]:
            continue
        try:
            d = v[i["dat"]]
            sortie.append((date(int(d[:4]), int(d[4:6]), int(d[6:8])), int(v[i["altitude"]]),
                           int(v[i["exposition"]]), int(v[i["pente"]]), round(float(v[i["neigetot"]]))))
        except (ValueError, IndexError):
            continue
    return sortie


def assembler(lignes: list[tuple]) -> dict:
    if not lignes:
        raise _http.ErreurSource("aucune ligne du massif 10 dans le fichier S2M")
    dernier = max(l[0] for l in lignes)
    debut = dernier - timedelta(days=config.JOURS_HISTORIQUE - 1)
    altitudes = sorted({l[1] for l in lignes if ALT_MIN <= l[1] <= ALT_MAX})
    hauteur: dict[str, dict] = {}
    plat: dict[str, int] = {}
    hist: dict[str, list] = {}
    versants: dict[str, dict] = {}                            # les mêmes hauteurs, jour par jour, pour rejouer le passé
    for jour, alt, expo, pente, cm in sorted(lignes):
        if not ALT_MIN <= alt <= ALT_MAX:
            continue
        if expo == -1:                                       # terrain plat
            if jour >= debut:
                hist.setdefault(str(alt), []).append({"date": jour.isoformat(), "cm": cm})
            if jour == dernier:
                plat[str(alt)] = cm
        elif pente in (20, 40) and expo in EXPO:
            if jour >= debut:
                versants.setdefault(jour.isoformat(), {}).setdefault(str(pente), {}).setdefault(str(alt), {})[EXPO[expo]] = cm
            if jour == dernier:
                hauteur.setdefault(str(pente), {}).setdefault(str(alt), {})[EXPO[expo]] = cm
    return {"date": dernier.isoformat(), "altitudes": altitudes, "orientations": list(config.ORIENTATIONS),
            "pentes": [20, 40], "hauteur_cm": hauteur, "plat_cm": plat, "historique_plat_cm": hist, "historique_cm": versants}


async def _annee(client: httpx.AsyncClient, annee: int, conditionnel: bool):
    r = await _http.lignes_csv_gz(client, FICHIER.format(a=annee), conditionnel=conditionnel,
                                  prefiltre=lambda l: l.startswith(f"{config.MASSIF_BRA};"),
                                  brut=f"s2m_{annee}.csv.gz")
    if r is _http.INCHANGE:
        return r
    return lire_lignes(*r)


async def collecter(client: httpx.AsyncClient):
    cache = config.CACHE / "s2m.json"
    annee = datetime.now(config.PARIS).year
    lignes = await _annee(client, annee, conditionnel="historique_cm" in (_http.lire_json(cache) or {}))
    if lignes is _http.INCHANGE:
        ancien = _http.lire_json(cache)
        if ancien:
            return {"date_donnee": ancien["date"], "avertissements": [], "inchange": True}
        lignes = await _annee(client, annee, conditionnel=False)
    if lignes and max(l[0] for l in lignes) - min(l[0] for l in lignes) < timedelta(days=config.JOURS_HISTORIQUE - 1):
        precedent = await _annee(client, annee - 1, conditionnel=False)   # début d'année : historique de l'an passé
        if precedent is not _http.INCHANGE:
            lignes = precedent + lignes
    obj = assembler(lignes)
    _http.ecrire_json(cache, obj)
    return {"date_donnee": obj["date"], "avertissements": []}
