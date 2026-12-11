"""Grands indices du climat, publiés par la NOAA (service météo américain), pour la tendance au-delà de 15 jours.

- AO, l'oscillation arctique : 31 scénarios jusqu'à J+15, calculés une fois par jour (2,7 Mo, lus seulement s'ils changent) ;
- ONI : la température du Pacifique, trois mois par trois mois depuis 1950, qui dit El Niño ou La Niña.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime

import httpx

from .. import config
from . import _http

ID = "indices"
NOM = "NOAA, indices du climat (El Niño, oscillation arctique)"
ROLE = "Tendance au-delà de 15 jours"
URL = "https://www.cpc.ncep.noaa.gov/products/precip/CWlink/daily_ao_index/teleconnections.shtml"
# L'oscillation nord-atlantique (NAO), souvent citée, n'a aucun lien avec la neige de Vanoise (r = 0,05 depuis 1958).
GEFS = {"ao": "https://ftp.cpc.ncep.noaa.gov/cwlinks/norm.daily.ao.gefs.z1000.120days.csv"}
ONI = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
SAISONS = ("DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ")
MEMBRES_MIN = 15                           # sur 31 : en dessous, on ne parle pas de fourchette


def lire_gefs(texte: str) -> dict:
    """Dernière prévision du fichier : {"date", "jours": [...], "membres": [[valeur par jour] par scénario]}."""
    lignes = texte.splitlines()
    cols = lignes[0].split(",")
    i = {c: cols.index(c) for c in ("member", "time", "valid_time")}
    iv = next(k for k, c in enumerate(cols) if c.endswith("_index"))
    par_date: dict[str, dict[str, dict[int, float]]] = {}
    for l in lignes[1:]:
        v = l.split(",")
        if len(v) != len(cols):
            continue
        try:
            x = float(v[iv])
        except ValueError:
            continue
        if x == x and abs(x) < 20:
            par_date.setdefault(v[i["time"]], {}).setdefault(v[i["valid_time"]], {})[int(v[i["member"]])] = x
    if not par_date:
        raise _http.ErreurSource("fichier d'indices de la NOAA illisible")
    derniere = max(par_date)
    prevu = par_date[derniere]
    jours = sorted(j for j, m in prevu.items() if len(m) >= MEMBRES_MIN)
    membres = sorted(set.intersection(*(set(prevu[j]) for j in jours))) if jours else []
    if len(membres) < MEMBRES_MIN:
        raise _http.ErreurSource("trop peu de scénarios dans les indices de la NOAA")
    return {"date": date.fromisoformat(derniere).isoformat(), "jours": jours,
            "membres": [[round(prevu[j][m], 2) for j in jours] for m in membres]}


def lire_oni(texte: str) -> list[dict]:
    """Écart de température du Pacifique (°C), par saison de trois mois, dans l'ordre du temps."""
    sortie = []
    for l in texte.splitlines():
        v = l.split()
        if len(v) == 4 and v[0] in SAISONS:
            sortie.append({"saison": v[0], "annee": int(v[1]), "ecart": float(v[3])})
    if len(sortie) < 100:
        raise _http.ErreurSource("table El Niño de la NOAA illisible")
    return sorted(sortie, key=lambda x: (x["annee"], SAISONS.index(x["saison"])))


async def collecter(client: httpx.AsyncClient):
    cache = config.CACHE / "indices.json"
    obj = {c: v for c, v in (_http.lire_json(cache) or {}).items() if c in ("oni", *GEFS)}
    ancien = dict(obj)

    async def un(cle: str, url: str, analyser):
        rep, memoriser = await _http.lire_si_change(client, url, conditionnel=cle in ancien, brut=f"noaa_{cle}.txt")
        if rep is not _http.INCHANGE:
            obj[cle] = analyser(rep.texte)
            memoriser()

    taches = [*((c, u, lire_gefs) for c, u in GEFS.items()), ("oni", ONI, lire_oni)]
    issues = await asyncio.gather(*(un(*t) for t in taches), return_exceptions=True)
    echecs = {t[0]: e for t, e in zip(taches, issues) if isinstance(e, BaseException)}
    if len(echecs) == len(taches):
        raise next(iter(echecs.values()))
    obj["recupere_le"] = datetime.now(config.PARIS).isoformat(timespec="seconds")
    _http.ecrire_json(cache, obj)
    avert = [f"indice {c} non actualisé ({e})" for c, e in echecs.items()]
    dates = [obj[c]["date"] for c in GEFS if c in obj]
    return {"date_donnee": min(dates) if dates else None, "avertissements": avert, "degrade": bool(avert)}
