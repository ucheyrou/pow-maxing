"""Open-Meteo : J-30 à J+6 horaire, 5 stations x 3 niveaux, série fusionnée sans trou.

Deux requêtes seulement :
  - 5 points au niveau milieu, toutes variables, tous modèles ;
  - 10 points (bas et haut), température seule : le paramètre `elevation` ne corrige que la température.
Les autres variables des niveaux bas et haut reprennent celles du niveau milieu.
"""
from __future__ import annotations

from datetime import datetime

import httpx

from .. import config
from . import _http

ID = "meteo"
NOM = "Open-Meteo (AROME, ARPEGE, ICON, ECMWF)"
ROLE = "Prévisions météo"
URL = "https://open-meteo.com"
API = "https://api.open-meteo.com/v1/forecast"

# Ordre de priorité de la fusion : AROME, ICON-D2, ARPEGE, ICON-EU, ECMWF.
MODELES = ("meteofrance_arome_france_hd", "meteofrance_arome_france", "icon_d2",
           "meteofrance_arpege_europe", "icon_eu", "ecmwf_ifs025")
GROUPES = {
    "AROME": ("meteofrance_arome_france_hd", "meteofrance_arome_france"),
    "ARPEGE": ("meteofrance_arpege_europe",),
    "ICON": ("icon_d2", "icon_eu"),
    "ECMWF": ("ecmwf_ifs025",),
}
# nom du contrat -> variable Open-Meteo
VARIABLES = {
    "t": "temperature_2m", "hr": "relative_humidity_2m", "precip_mm": "precipitation",
    "vent_kmh": "wind_speed_10m", "rafales_kmh": "wind_gusts_10m", "vent_dir": "wind_direction_10m",
    "nebulosite": "cloud_cover", "dni": "direct_normal_irradiance", "diffus": "diffuse_radiation",
    "global": "shortwave_radiation", "iso0": "freezing_level_height",
    "vent700_kmh": "wind_speed_700hPa", "dir700": "wind_direction_700hPa",
    # inversions : `elevation` applique un gradient fixe, ces niveaux de pression les montrent
    "t700": "temperature_700hPa", "z700": "geopotential_height_700hPa",
    "t850": "temperature_850hPa", "z850": "geopotential_height_850hPa",
}
# iso0 : seule série autorisée à contenir des null. Modèles réels d'abord, puis best_match d'Open-Meteo.
MODELES_ISO0 = MODELES + ("best_match",)
# Variables dont un petit trou peut être comblé par interpolation linéaire (pas les directions ni les cumuls).
INTERPOLABLES = {"t", "hr", "vent_kmh", "rafales_kmh", "nebulosite", "vent700_kmh", "t700", "z700", "t850", "z850"}


def _vide(v) -> bool:
    return v is None


def fusionner(brut: dict, variable: str, n: int, modeles=MODELES) -> list:
    """Premier modèle (dans l'ordre) qui a une valeur pour chaque heure."""
    sortie = [None] * n
    for m in modeles:
        serie = brut.get(f"{variable}_{m}")
        if not serie:
            continue
        for i, v in enumerate(serie[:n]):
            if sortie[i] is None and v is not None:
                sortie[i] = v
    return sortie


def combler(serie: list, max_trou: int = 3) -> int:
    """Interpole les trous courts entre deux valeurs. Renvoie le nombre de trous restants."""
    n = len(serie)
    i = 0
    while i < n:
        if serie[i] is None:
            j = i
            while j < n and serie[j] is None:
                j += 1
            if i > 0 and j < n and j - i <= max_trou:
                a, b = serie[i - 1], serie[j]
                for k in range(i, j):
                    serie[k] = round(a + (b - a) * (k - i + 1) / (j - i + 1), 2)
            i = j
        else:
            i += 1
    return sum(1 for v in serie if v is None)


def _requete(points: list[tuple[float, float, int]], variables: list[str]) -> dict:
    return {
        "latitude": ",".join(str(p[1]) for p in points),
        "longitude": ",".join(str(p[0]) for p in points),
        "elevation": ",".join(str(p[2]) for p in points),
        "hourly": ",".join(variables),
        "models": ",".join(MODELES + ("best_match",)) if len(variables) > 1 else ",".join(MODELES),
        "past_days": config.JOURS_HISTORIQUE,
        "forecast_days": config.JOURS_PREVISION,
        "timezone": "Europe/Paris",
    }


async def _appel(client: httpx.AsyncClient, points, variables, brut: str) -> list[dict]:
    rep = await _http.lire(client, API, params=_requete(points, variables), brut=brut)
    if rep.statut != 200:
        raise _http.ErreurSource(f"Open-Meteo a répondu HTTP {rep.statut}")
    data = rep.json()
    return data if isinstance(data, list) else [data]


def assembler(milieu: list[dict], extremes: list[dict], maintenant: datetime | None = None):
    """Construit meteo.json à partir des réponses. Renvoie (objet, avertissements)."""
    avert: list[str] = []
    temps = milieu[0]["hourly"]["time"]
    n = len(temps)
    maintenant = maintenant or datetime.now(config.PARIS)
    cle = maintenant.strftime("%Y-%m-%dT%H:00")
    idx = temps.index(cle) if cle in temps else None
    if idx is None:
        avert.append("heure courante absente de la série")
        idx = 0
    jours = {t[:10] for t in temps}
    if n != 24 * len(jours) or len(jours) < config.JOURS_HISTORIQUE + config.JOURS_PREVISION:
        avert.append(f"série incomplète : {len(jours)} jours, {n} heures")

    points = []
    trous_total: dict[str, int] = {}
    for i, st in enumerate(config.STATIONS):
        hm = milieu[i]["hourly"]
        if hm["time"] != temps:
            raise _http.ErreurSource("séries Open-Meteo non alignées entre les points")
        serie_mid = {}
        for nom, var in VARIABLES.items():
            s = fusionner(hm, var, n, MODELES_ISO0 if nom == "iso0" else MODELES)
            if nom in INTERPOLABLES:
                combler(s)
            serie_mid[nom] = s
        for j, niveau in enumerate(("bas", "milieu", "haut")):
            if niveau == "milieu":
                h = hm
            else:
                h = extremes[i * 2 + (0 if niveau == "bas" else 1)]["hourly"]
            serie = dict(serie_mid)
            if niveau != "milieu":
                t = fusionner(h, "temperature_2m", n)
                combler(t)
                serie["t"] = t
            modeles = {}
            for g, noms in GROUPES.items():
                tt = fusionner(h, "temperature_2m", n, noms)
                pp = fusionner(hm, "precipitation", n, noms)
                modeles[g] = (None if all(v is None for v in tt) and all(v is None for v in pp)
                              else {"t": tt, "precip_mm": pp})
            for nom, s in serie.items():
                if nom == "iso0":
                    continue          # seule série autorisée à contenir des null
                k = sum(1 for v in s if v is None)
                if k:
                    trous_total[nom] = trous_total.get(nom, 0) + k
            points.append({
                "station": st.id, "niveau": niveau, "alt": st.niveaux[j],
                "lon": st.meteo[0], "lat": st.meteo[1], "serie": serie, "modeles": modeles,
            })
    if trous_total:
        avert.append("trous restants (heures x points) : " + ", ".join(f"{k} {v}" for k, v in trous_total.items()))
    return {"recupere_le": maintenant.isoformat(timespec="seconds"), "temps": temps,
            "maintenant": idx, "points": points}, avert


async def collecter(client: httpx.AsyncClient):
    mids = [(s.meteo[0], s.meteo[1], s.niveaux[1]) for s in config.STATIONS]
    ext = []
    for s in config.STATIONS:
        ext += [(s.meteo[0], s.meteo[1], s.niveaux[0]), (s.meteo[0], s.meteo[1], s.niveaux[2])]
    import asyncio
    milieu, extremes = await asyncio.gather(
        _appel(client, mids, list(VARIABLES.values()), "openmeteo_milieu.json"),
        _appel(client, ext, ["temperature_2m"], "openmeteo_extremes.json"),
    )
    obj, avert = assembler(milieu, extremes)
    _http.ecrire_json(config.CACHE / "meteo.json", obj)
    fin = obj["temps"][-1]
    return {"date_donnee": obj["recupere_le"], "avertissements": avert, "derniere_heure": fin,
            "degrade": bool(avert)}
