"""Indice de danger 0–100 d'une pente : bulletin officiel × raideur, puis corrections lisibles, puis garde-fous.

La base est la méthode graphique de réduction (SLF) : vert sous 40, orange de 40 à 60, rouge au-delà. Le bulletin a
déjà compté la neige fraîche, le vent et la douceur du jour : les corrections locales ne servent qu'à distinguer les
faces entre elles. Les garde-fous s'appliquent APRÈS et ne font que monter.
"""
from __future__ import annotations

import numpy as np

from ..config import ORIENTATIONS

# Par niveau 0–5 (0 inutilisé) : pente où l'indice vaut 40, pente où il vaut 60, plancher des pentes douces
ANCRE_40 = np.array([40, 40, 35, 30, 25, 25], float)
ANCRE_60 = np.array([48, 48, 40, 35, 30, 30], float)
PLANCHER = np.array([8, 8, 15, 25, 45, 90], float)
PENTE_REF = 30.0         # ° : « bera » est l'indice d'une pente de 30°, « pente » l'écart dû à la raideur
SEUIL_REDUCTION = np.array([99, 99, 40, 35, 30, 0], float)  # méthode élémentaire de Munter, pente interdite par niveau
MARGE_PENTE = 1.5        # ° : le relief lissé à 10 m adoucit les raidillons, 33,5° mesurés peuvent en faire 35 sur le terrain
MARGE_ALTITUDE = 100     # m : la limite entre deux paliers du bulletin n'est pas un trait
MARGE_VERSANT = 35       # ° : à moins de 35° de l'axe d'un versant cité, on est dedans (un secteur fait ±22,5°)
PLANCHER_REDUCTION, PLANCHER_5, PLANCHER_SANS_BULLETIN = 62, 90, 50
# Poids d'une sous-couche fragile citée par le bulletin, par niveau. À partir de 3, elle part sous un seul skieur et
# parfois à distance : en nord, là où la vieille poudre est restée, elle décide à elle seule des faces à éviter.
POIDS_SOUS_COUCHE = np.array([5, 5, 5, 9, 9, 9], float)


def indice_base(niveau, p):
    """Indice d'une pente p (°) à un niveau donné : droite entre les deux ancres, −4 par degré en dessous jusqu'au
    plancher, +2 par degré au-dessus. Niveau 5 : 90 au moins partout."""
    niveau = np.asarray(niveau, int)
    a, b, fond = ANCRE_40[niveau], ANCRE_60[niveau], PLANCHER[niveau]
    entre = 40 + 20 * (p - a) / (b - a)
    x = np.where(p < a, 40 - 4 * (a - p), np.where(p > b, 60 + 2 * (p - b), entre))
    return np.where(niveau == 5, 90 + 0.5 * np.clip(p - 30, 0, 20), np.maximum(x, fond))


def part_pente(p):
    """Une accumulation ou un redoux ne compte que si la pente peut partir : 0 à 25°, plein effet à 35°."""
    return np.clip((np.asarray(p, float) - 25) / 10, 0, 1)


def ecart_versant(orient_deg, versants: list[str]):
    """Écart angulaire (°) à l'axe du versant cité le plus proche. 0 si le bulletin n'en cite aucun : partout."""
    o = np.atleast_1d(np.asarray(orient_deg, float))
    if not versants:
        return np.zeros(len(o))
    axes = np.array([ORIENTATIONS.index(v) * 45 for v in versants], float)
    return np.abs((o[:, None] - axes[None, :] + 180) % 360 - 180).min(1)


def niveau_bulletin(jour: dict, bas: float, haut: float, matin: bool) -> int:
    """Niveau le plus fort parmi les paliers d'altitude que touche la pente."""
    cle = "matin" if matin else "apres_midi"
    touches = [p[cle] for p in jour["paliers"]
               if haut >= (p["de"] - MARGE_ALTITUDE if p["de"] is not None else -1)
               and bas <= (p["a"] + MARGE_ALTITUDE if p["a"] is not None else 9999)]
    return int(max(touches or [p[cle] for p in jour["paliers"]] or [3]))


def effet_vent(accu):
    """Accumulation sous le vent : sature à +10 (8 = huit heures de transport franc)."""
    return 10 * (1 - np.exp(-np.maximum(accu, 0) / 8))


def effet_neige(hn72, officiel):
    """Neige de 72 h (médiane des modèles) : +3 à 30 cm, +5 à 50 cm. Moitié moins quand le bulletin est officiel :
    il l'a déjà comptée, et il ne reste que l'écart d'une face à l'autre."""
    return np.interp(hn72, [10, 30, 50], [0, 3, 5]) * np.where(officiel, 0.5, 1.0)


def effet_redoux(fonte_jour, pluie12, hn5j):
    """Fonte du jour (mm), pluie de 12 h (mm). Le premier redoux après une chute est le plus dangereux."""
    e = 15 * np.clip(fonte_jour / 6, 0, 1) + np.where((hn5j >= 20) & (fonte_jour > 0.3), 5, 0) + 1.5 * pluie12
    return np.clip(e, 0, 15)


def calculer(niveau, p90, ecart, accu, hn72, hn5j, fonte, pluie, piege, glacier, incertitude, sans_bulletin, officiel, fragile=0.0):
    """Indice (K, F) et détail des effets. niveau, accu, hn72, fragile… sont (K, F) ; p90, ecart, piege, glacier (F,) ;
    incertitude, sans_bulletin et officiel (K,). fragile : 0–1, vieille poudre enfouie quand le bulletin cite une
    sous-couche fragile persistante."""
    niveau = np.asarray(niveau, int)
    k, f = niveau.shape
    plein = lambda x: np.broadcast_to(np.asarray(x, float), (k, f))
    sb = np.asarray(sans_bulletin, bool)[:, None]
    niveau = np.where(sb, np.maximum(niveau, 3), niveau)
    ecart, p = plein(ecart), plein(p90)
    s, reference = part_pente(p), indice_base(niveau, np.full((k, f), PENTE_REF))
    effets = {
        "bera": reference,
        "pente": indice_base(niveau, p) - reference,
        # Hors des versants cités : remise partielle en bordure, et jamais à partir du niveau 4
        "versant": np.where(niveau >= 4, 0.0, np.where(ecart <= MARGE_VERSANT, 0.0, np.where(ecart <= 65, -4.0, -8.0))),
        "vent": s * effet_vent(accu),
        "neige_fraiche": s * effet_neige(hn72, np.asarray(officiel, bool)[:, None]),
        "redoux": s * effet_redoux(fonte, pluie, hn5j),
        "sous_couche": s * POIDS_SOUS_COUCHE[niveau] * plein(fragile),
        "terrain": plein(8 * np.asarray(piege, float)),        # sans s : une pente douce sous une pente raide reste exposée
        "glacier": plein(4 * np.asarray(glacier, float)),
        "donnees": plein(np.where(sb, 10.0, np.asarray(incertitude, float)[:, None])),
    }
    brut = sum(effets.values())

    # ── Garde-fous : après le calcul, jamais avant, et seulement vers le haut ──
    p = p + MARGE_PENTE
    # Hors des versants du bulletin, Munter retire un degré ; en niveau 4 la pente est interdite partout.
    n_red = np.where((ecart <= MARGE_VERSANT) | (niveau >= 4), niveau, np.maximum(niveau - 1, 1))
    seuil = SEUIL_REDUCTION[n_red]
    reduction = p >= seuil
    plancher = np.where(reduction, PLANCHER_REDUCTION + np.clip(p - MARGE_PENTE - seuil, 0, 20) * 0.5, 0)
    plancher = np.where(niveau == 5, np.maximum(plancher, PLANCHER_5), plancher)
    plancher = np.where(sb & (p >= 30), np.maximum(plancher, PLANCHER_SANS_BULLETIN), plancher)
    d = np.clip(np.maximum(brut, plancher), 1, 100)
    effets["garde_fou"] = np.maximum(d - brut, 0) * (plancher > brut)
    return d, effets, reduction, niveau, n_red


def pente_limite(n_red) -> int | None:
    """Pente (°) à ne pas dépasser dans la journée d'après la méthode élémentaire, au pire créneau. None en niveau 1."""
    n = int(np.max(n_red))
    return None if n <= 1 else int(SEUIL_REDUCTION[n])


def facteur_score(d):
    """1 jusqu'à 30 de danger, 0,7 à 60, 0 au-delà. Plus sévère, une neige médiocre à danger limité passerait devant
    une très bonne neige à danger marqué : le classement ne dirait plus où la neige est bonne."""
    return np.where(np.asarray(d) >= 60, 0.0, np.interp(d, [30, 60], [1.0, 0.7]))
