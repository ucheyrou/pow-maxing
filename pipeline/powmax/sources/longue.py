"""Open-Meteo, scénarios à quinze jours : J+6 à J+15, pour la fin de la frise.

Personne ne sait ce qui tombera dans dix jours. Les centres météo relancent donc leur modèle des dizaines de fois, en
changeant un rien le point de départ : 51 scénarios pour l'européen, 31 pour l'américain. Le modèle de neige les rejoue
un par un (modele/frise.py) : leur moyenne dit ce qu'on attend, leur écart ce qui reste possible.

Si ces scénarios manquent, on se rabat sur six modèles mondiaux lancés une seule fois chacun.

longue.json : {"recupere_le", "temps", "dernier_jour", "jours": {scénario: [jours complets]},
               "points": [{"station" (null = tout le domaine), "alt", "modeles": {scénario: {variable: série}}}]}
Un scénario s'appelle « ECMWF/07 », ou « ECMWF » quand le modèle n'est lancé qu'une fois.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import httpx

from .. import config
from . import _http, openmeteo

ID = "longue"
NOM = "Open-Meteo, scénarios à 15 jours (ECMWF, GFS)"
ROLE = "Tendance à 15 jours"
URL = "https://open-meteo.com"
# Le robots.txt de ce serveur écarte les robots, mais ses conditions autorisent l'usage non commercial : choix assumé le
# 11 décembre 2026, pour cette adresse et celle de saison.py, et abandonné au premier refus.
API = "https://ensemble-api.open-meteo.com/v1/ensemble"
ENSEMBLES = {"ECMWF": "ecmwf_ifs025_ensemble", "GFS": "ncep_gefs_seamless"}
# Mailles de 25 km : un seul point pour tout le domaine, au milieu.
POINT, ALTITUDE = (6.57, 45.32), 2300
# Ce que le modèle de neige ne lit pas, on ne le demande pas : 82 scénarios, c'est déjà lourd.
VARIABLES = {c: v for c, v in openmeteo.VARIABLES.items() if c not in ("iso0", "rafales_kmh", "vent_dir")}
ATTENTE = 35.0                             # secondes, avant de passer aux six modèles

# nom affiché -> modèle Open-Meteo. « IA » : modèle appris par réseau de neurones, indépendant du modèle physique.
MODELES = {"ECMWF": "ecmwf_ifs025", "ECMWF IA": "ecmwf_aifs025_single", "GFS": "gfs_seamless", "GFS IA": "ncep_aigfs025",
           "GEM": "gem_global", "JMA": "jma_gsm"}
# Les modèles à réseau de neurones ne donnent ni le rayonnement ni toujours l'humidité : on les prend ailleurs.
SECOURS = ("ecmwf_ifs025", "gfs_seamless")
ESSENTIELLES = ("t", "precip_mm")          # propres à chaque modèle, jamais empruntées
HEURES_MIN = 18                            # un jour compte si le modèle en prévoit les trois quarts
SCENARIOS_MIN = 2                          # en dessous, plus d'écart à montrer


def _jours_complets(temps: list[str], serie: dict) -> set[str]:
    connues = dict.fromkeys((t[:10] for t in temps), 0)
    for t, p, temp in zip(temps, serie["precip_mm"], serie["t"]):
        connues[t[:10]] += p is not None and temp is not None
    return {j for j, k in connues.items() if k >= HEURES_MIN}


def _objet(temps, complets: dict[str, set], points: list[dict], fin: str, avert: list[str], maintenant: datetime):
    jours = sorted({t[:10] for t in temps})
    dernier = max((j for j in jours if sum(j in c for c in complets.values()) >= SCENARIOS_MIN), default=None)
    if dernier is None:
        raise _http.ErreurSource("aucun modèle mondial exploitable")
    if dernier < fin:
        avert.append(f"les modèles s'arrêtent au {dernier}")
    return {"recupere_le": maintenant.isoformat(timespec="seconds"), "temps": temps, "dernier_jour": dernier,
            "jours": {nom: sorted(c) for nom, c in complets.items() if c}, "points": points}, avert


def _fin(maintenant: datetime) -> str:
    return (maintenant.date() + timedelta(config.JOURS_FRISE)).isoformat()


def assembler(reponses: list[dict], maintenant: datetime):
    """Six modèles, une réponse par station. Renvoie (objet, avertissements)."""
    temps = reponses[0]["hourly"]["time"]
    n = len(temps)
    points, complets = [], {nom: {t[:10] for t in temps} for nom in MODELES}
    for st, rep in zip(config.STATIONS, reponses, strict=True):
        h = rep["hourly"]
        if h["time"] != temps:
            raise _http.ErreurSource("séries Open-Meteo non alignées entre les points")
        modeles = {}
        for nom, m in MODELES.items():
            series = {}
            for cle, var in openmeteo.VARIABLES.items():
                s = openmeteo.fusionner(h, var, n, (m,) if cle in ESSENTIELLES else (m, *SECOURS))
                if cle in openmeteo.INTERPOLABLES:
                    openmeteo.combler(s)
                series[cle] = s
            complets[nom] &= _jours_complets(temps, series)
            if any(v is not None for v in series["precip_mm"]) and any(v is not None for v in series["t"]):
                modeles[nom] = series
        points.append({"station": st.id, "alt": st.niveaux[1], "modeles": modeles})
    avert = [f"modèle absent : {nom}" for nom in MODELES if not complets[nom]]
    return _objet(temps, complets, points, _fin(maintenant), avert, maintenant)


def assembler_scenarios(reponses: dict[str, dict], maintenant: datetime):
    """Les scénarios de chaque modèle, un seul point pour tout le domaine. Renvoie (objet, avertissements)."""
    temps = next(iter(reponses.values()))["hourly"]["time"]
    modeles, complets = {}, {}
    for nom, rep in reponses.items():
        h = rep["hourly"]
        if h["time"] != temps:
            raise _http.ErreurSource("séries Open-Meteo non alignées entre les modèles")
        # « precipitation » est le scénario de référence, « precipitation_member07 » l'un des autres
        for k, suffixe in enumerate([""] + sorted(c.removeprefix("precipitation") for c in h if c.startswith("precipitation_member"))):
            serie = {cle: h.get(var + suffixe) or [None] * len(temps) for cle, var in VARIABLES.items()}
            if entiers := _jours_complets(temps, serie):
                modeles[f"{nom}/{k:02d}"], complets[f"{nom}/{k:02d}"] = serie, entiers
    avert = [f"scénarios absents : {nom}" for nom in ENSEMBLES if not any(s.startswith(f"{nom}/") for s in modeles)]
    return _objet(temps, complets, [{"station": None, "alt": ALTITUDE, "modeles": modeles}], _fin(maintenant), avert, maintenant)


async def _lire(client: httpx.AsyncClient, url: str, brut: str, **params):
    rep = await _http.lire(client, url, brut=brut, params={"timezone": "Europe/Paris", **params})
    if rep.statut != 200:
        raise _http.ErreurSource(f"Open-Meteo a répondu HTTP {rep.statut}")
    return rep.json()


async def _scenarios(client: httpx.AsyncClient, maintenant: datetime):
    """Une requête par modèle. Un seul suffit à continuer."""
    issues = await asyncio.gather(*(_lire(
        client, API, f"openmeteo_{m}.json", latitude=POINT[1], longitude=POINT[0], elevation=ALTITUDE, models=m, hourly=",".join(VARIABLES.values()),
        start_date=(maintenant.date() + timedelta(config.JOURS_PREVISION - 1)).isoformat(), end_date=_fin(maintenant),
    ) for m in ENSEMBLES.values()), return_exceptions=True)
    reponses = {nom: r for nom, r in zip(ENSEMBLES, issues) if not isinstance(r, BaseException)}
    if not reponses:
        raise issues[0]
    return assembler_scenarios(reponses, maintenant)


async def _six_modeles(client: httpx.AsyncClient, maintenant: datetime):
    return assembler(await _lire(
        client, openmeteo.API, "openmeteo_longue.json", latitude=",".join(str(s.meteo[1]) for s in config.STATIONS),
        longitude=",".join(str(s.meteo[0]) for s in config.STATIONS), elevation=",".join(str(s.niveaux[1]) for s in config.STATIONS),
        hourly=",".join(openmeteo.VARIABLES.values()), models=",".join(MODELES.values()), forecast_days=config.JOURS_FRISE + 1,
    ), maintenant)


async def collecter(client: httpx.AsyncClient):
    maintenant = datetime.now(config.PARIS)
    try:
        obj, avert = await asyncio.wait_for(_scenarios(client, maintenant), ATTENTE)
    except Exception as e:  # noqa: BLE001 - quelle que soit la panne, les six modèles prennent le relais
        obj, avert = await _six_modeles(client, maintenant)
        raison = str(e) if isinstance(e, _http.ErreurSource) else "trop long" if isinstance(e, TimeoutError) else type(e).__name__
        avert.insert(0, f"scénarios indisponibles ({raison}), remplacés par {len(obj['jours'])} modèles seuls")
    _http.ecrire_json(config.CACHE / "longue.json", obj)
    return {"date_donnee": obj["recupere_le"], "avertissements": avert, "degrade": bool(avert)}
