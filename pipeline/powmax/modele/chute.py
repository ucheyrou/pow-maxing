"""La neige au moment où elle tombe : légère et froide, plus dense, lourde, ventée ou mêlée de pluie.

Ce n'est pas la note des faces. Celle-là dit ce que l'on skiera, une fois le soleil, le vent et les jours passés
dessus. Celle-ci dit ce qui arrive du ciel : la matière première. Heure par heure, chaque centimètre tombé est noté
d'après l'air où il tombe (froid : léger ; près de 0 °C : lourd et collant) et le vent qui souffle (au-delà de
25 km/h, il casse les flocons et tasse la neige). La pluie du même jour la mouille. La note du jour est la moyenne
des heures, au prorata des centimètres.
"""
from __future__ import annotations

import numpy as np

from .meteo import Meteo, facteur_altitude_pluie

CM_MIN = 1.0                                             # en dessous, rien ne tombe vraiment : pas de note
# température de l'air pendant la chute (°C) → note : vers −8 °C, la plus légère ; très froid, un peu moins de tenue
T_NOTE = ([-15, -8, -5, -3, -1, 0.5], [94, 100, 92, 80, 58, 38])
# vent moyen sur une pente exposée (km/h) → points perdus : la neige transportée arrive en grains, tassée
VENT_PERTE = ([20, 28, 35, 45, 60, 80], [0, 10, 24, 36, 47, 56])
# part de l'eau du jour tombée en pluie → points perdus : la neige est mouillée, alourdie
PLUIE_PERTE = ([0.0, 0.1, 0.3, 0.6], [0, 12, 30, 50])

GENRES = ("legere", "dense", "lourde", "ventee", "mouillee")
PLUIE_MOUILLEE = 15      # % de pluie à partir duquel on dit « mêlée de pluie »
VENT_VENTEE = 35         # km/h à partir duquel on dit « ventée »
T_LOURDE = -2            # °C au-dessus desquels on dit « lourde »
T_DENSE, VENT_DENSE = -5, 25


def noter(t, vent, pluie):
    """Note de 0 à 100 d'une neige qui tombe à t °C, par vent de `vent` km/h, `pluie` étant la part de pluie (0–1)."""
    return np.clip(np.interp(t, *T_NOTE) - np.interp(vent, *VENT_PERTE) - np.interp(pluie, *PLUIE_PERTE), 0, 100)


def genre(t: float, vent: float, pluie_pct: float) -> str:
    """Le mot qui la décrit. Le défaut le plus grave l'emporte : la pluie, puis le vent, puis la douceur."""
    if pluie_pct >= PLUIE_MOUILLEE:
        return "mouillee"
    if vent >= VENT_VENTEE:
        return "ventee"
    if t > T_LOURDE:
        return "lourde"
    if t > T_DENSE or vent >= VENT_DENSE:
        return "dense"
    return "legere"


def par_jour(meteo: Meteo, station: str) -> dict[str, list[dict | None]]:
    """{jour: [bas, milieu, haut]} : centimètres tombés, note, température, vent et part de pluie (0–1), au prorata
    des centimètres. None là où il n'est presque rien tombé."""
    st = meteo.stations[station]
    neige, pluie, _ = st.neige_pluie(st.z, st.precip_sim)          # les mêmes centimètres que meteo.json
    eau = np.nan_to_num(st.precip_sim)[:, None] * facteur_altitude_pluie(st.z)[None, :]
    t, vent = st.temperature(st.z), st.vent(st.z)
    sortie = {}
    for j in sorted(set(meteo.date)):
        m = meteo.date == j
        jour = []
        for k in range(len(st.z)):
            cm = neige[m, k]
            total = float(cm.sum())
            if total < 0.3:
                jour.append(None)
                continue
            part = float(pluie[m, k].sum() / max(eau[m, k].sum(), 1e-9))
            q = noter(t[m, k], vent[m, k], part)
            jour.append(dict(cm=total, q=float(np.average(q, weights=cm)), t=float(np.average(t[m, k], weights=cm)),
                             vent=float(np.average(vent[m, k], weights=cm)), pluie=min(part, 1.0)))
        sortie[j] = jour
    return sortie
