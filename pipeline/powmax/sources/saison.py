"""Open-Meteo, prévision saisonnière du centre européen (ECMWF) : les six semaines qui viennent, puis les mois d'après.

Deux prévisions mises bout à bout, de 51 scénarios chacune : EC46, refaite chaque jour, pour six semaines ; SEAS5,
refaite chaque mois, pour sept mois. Elles ne disent pas quel jour il neigera, seulement si une période penche vers plus
ou moins que d'habitude. Leurs millimètres ne valent que comparés à leur propre normale, qui change d'une prévision à
l'autre : elle est donnée par semaine (EC46) et par mois (SEAS5).

saison.json : {"recupere_le", "premier_jour", "membres": [[mm de chaque jour] par scénario],
               "normales": [{"du", "au", "mm": total normal, "ecart_t": °C d'écart}]}, les semaines avant les mois.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import httpx

from .. import config
from . import _http

ID = "saison"
NOM = "Open-Meteo, prévision saisonnière (ECMWF)"
ROLE = "Tendance au-delà de 15 jours"
URL = "https://open-meteo.com/en/docs/seasonal-forecast-api"
API = "https://seasonal-api.open-meteo.com/v1/seasonal"      # même accord d'usage que longue.py
MODELE = "ecmwf_seasonal_seamless"
JOURS = 180
MEMBRES_MIN = 30                           # sur 51 : en dessous, la part des scénarios ne veut plus rien dire
STATISTIQUES = "precipitation_mean,precipitation_anomaly,temperature_2m_anomaly"


def _normales(bloc: dict, fin) -> list[dict]:
    """Une normale par semaine ou par mois : la moyenne prévue, moins son écart à la normale."""
    sortie = []
    for du, moyenne, ecart, ecart_t in zip(bloc["time"], *(bloc[v] for v in STATISTIQUES.split(","))):
        if moyenne is not None and ecart is not None and moyenne - ecart > 0:
            sortie.append({"du": du, "au": fin(date.fromisoformat(du)).isoformat(), "mm": round(moyenne - ecart, 2), "ecart_t": ecart_t})
    return sortie


def assembler(rep: dict, maintenant: datetime) -> dict:
    d = rep["daily"]
    membres = [v for c, v in d.items() if c.startswith("precipitation_sum")]
    # jusqu'au premier jour que tous les scénarios ne connaissent pas
    n = next((i for i, jour in enumerate(zip(*membres)) if None in jour), len(d["time"]))
    normales = (_normales(rep["weekly"], lambda j: j + timedelta(6))
                + _normales(rep["monthly"], lambda j: (j.replace(day=28) + timedelta(4)).replace(day=1) - timedelta(1)))
    if len(membres) < MEMBRES_MIN or n <= config.JOURS_FRISE or not normales:
        raise _http.ErreurSource("prévision saisonnière incomplète")
    return {"recupere_le": maintenant.isoformat(timespec="seconds"), "premier_jour": d["time"][0],
            "membres": [v[:n] for v in membres], "normales": normales}


async def collecter(client: httpx.AsyncClient):
    rep = await _http.lire(client, API, brut="openmeteo_saison.json", params={
        "latitude": 45.32, "longitude": 6.57, "models": MODELE, "daily": "precipitation_sum", "weekly": STATISTIQUES, "monthly": STATISTIQUES,
        "forecast_days": JOURS, "timezone": "Europe/Paris",
    })
    if rep.statut != 200:
        raise _http.ErreurSource(f"Open-Meteo a répondu HTTP {rep.statut}")
    obj = assembler(rep.json(), datetime.now(config.PARIS))
    _http.ecrire_json(config.CACHE / "saison.json", obj)
    return {"date_donnee": obj["recupere_le"], "avertissements": []}
