"""Postes de mesure Météo-France en station (OBS/NIVOSE) : kelvins et mètres convertis, fichier non trié."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx

from .. import config
from . import _http

ID = "postes"
NOM = "Météo-France, postes de mesure de neige"
ROLE = "Hauteur de neige mesurée en station"
URL = "https://files.data.gouv.fr/meteofrance/data/OBS/NIVOSE/"
FICHIER = "https://files.data.gouv.fr/meteofrance/data/OBS/NIVOSE/nivo_{a}.csv.gz"
MANQUANT = -99


def _nombre(v: str):
    try:
        x = float(v)
    except ValueError:
        return None
    return None if x <= MANQUANT else x


def analyser(entete: str, lignes: list[str], maintenant: datetime) -> dict:
    cols = entete.split(";")
    ix = {c: cols.index(c) for c in ("name", "Altitude", "validity_time", "t", "ht_neige", "ssfrai")}
    par_nom = {nom: s for s in config.STATIONS for nom in s.postes}
    limite = maintenant - timedelta(days=config.JOURS_HISTORIQUE)
    sortie: dict[str, dict] = {}
    vus: set[tuple] = set()
    for l in lignes:
        v = l.split(";")
        if len(v) < len(cols) - 1:
            continue
        st = par_nom.get(v[ix["name"]])
        if st is None:
            continue
        try:
            quand = datetime.strptime(v[ix["validity_time"]], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if quand < limite or quand > maintenant + timedelta(hours=3) or (st.id, quand) in vus:
            continue
        t, h, f = _nombre(v[ix["t"]]), _nombre(v[ix["ht_neige"]]), _nombre(v[ix["ssfrai"]])
        if t is None and h is None and f is None:
            continue
        vus.add((st.id, quand))
        e = sortie.setdefault(st.id, {"nom": v[ix["name"]], "alt": int(float(v[ix["Altitude"]])), "mesures": []})
        e["mesures"].append({
            "date": quand.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "hauteur_cm": None if h is None else round(h * 100),      # mètres -> cm
            "fraiche_cm": None if f is None else round(f * 100),
            "t": None if t is None else round(t - 273.15, 1),          # kelvins -> °C
        })
    for e in sortie.values():
        e["mesures"].sort(key=lambda m: m["date"])
    return sortie


async def _annee(client: httpx.AsyncClient, annee: int, conditionnel: bool):
    noms = [f";{n};" for s in config.STATIONS for n in s.postes]
    return await _http.lignes_csv_gz(client, FICHIER.format(a=annee), conditionnel=conditionnel,
                                     prefiltre=lambda l: any(n in l for n in noms), brut=f"nivo_{annee}.csv.gz")


async def collecter(client: httpx.AsyncClient):
    cache = config.CACHE / "postes.json"
    maintenant = datetime.now(timezone.utc)
    r = await _annee(client, maintenant.year, conditionnel=cache.exists())
    if r is _http.INCHANGE:
        ancien = _http.lire_json(cache)
        if ancien:
            dates = [m["date"] for e in ancien.values() for m in e["mesures"]]
            return {"date_donnee": max(dates) if dates else None, "avertissements": [], "inchange": True}
        r = await _annee(client, maintenant.year, conditionnel=False)
    entete, lignes = r
    obj = analyser(entete, lignes, maintenant)
    if (maintenant - timedelta(days=config.JOURS_HISTORIQUE)).year < maintenant.year:   # début d'année
        p = await _annee(client, maintenant.year - 1, conditionnel=False)
        if p is not _http.INCHANGE:
            for id_, e in analyser(p[0], p[1], maintenant).items():
                if id_ in obj:
                    obj[id_]["mesures"] = e["mesures"] + obj[id_]["mesures"]
                else:
                    obj[id_] = e
    manquants = [s.id for s in config.STATIONS if s.id not in obj]
    if not obj:
        raise _http.ErreurSource("aucune mesure des postes dans les 30 derniers jours")
    _http.ecrire_json(cache, obj)
    dates = [m["date"] for e in obj.values() for m in e["mesures"]]
    avert = [f"poste sans mesure récente : {', '.join(manquants)}"] if manquants else []
    return {"date_donnee": max(dates), "avertissements": avert}
