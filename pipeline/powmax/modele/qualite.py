"""État de surface → type de neige et note 0–100."""
from __future__ import annotations

import numpy as np

TYPES = ("poudreuse", "fraiche", "froide", "ventee", "printemps", "croute", "dure", "humide", "insuffisante")
POUDREUSE, FRAICHE, FROIDE, VENTEE, PRINTEMPS, CROUTE, DURE, HUMIDE, INSUFFISANTE = range(9)
# fourchettes du skill nivologie-3vallees : neige intacte, avant pénalités (vent, croûte dessous, fond, visibilité)
FOURCHETTES = np.array([(80, 100), (62, 80), (45, 65), (20, 45), (70, 88), (8, 28), (15, 35), (12, 42), (0, 10)], float)

HAUTEUR_MIN = 30.0        # cm : en dessous, on touche
HAUTEUR_PLEINE = 70.0     # cm : au-dessus, le fond ne compte plus
VENT_SEUIL = 0.45         # indice de ventage à partir duquel on skie du carton
CROUTE_MASQUEE = 25.0     # cm de neige meuble qu'il faut pour ne plus sentir la croûte en dessous


def classer(e: dict, hn72, hauteur, alt, ta, visibilite, trace=0.0):
    """Tout est (K, C) sauf alt et trace (C,). Renvoie (type, note, note de visibilité non déduite)."""
    frais, vieux, eau, croute, cycles, vente, gel_h, age = (e[k] for k in ("frais", "vieux", "eau", "croute", "cycles", "vente", "gel_h", "age"))
    meuble = frais + vieux
    neuf = np.minimum(hn72, meuble)                       # neige de moins de 72 h encore froide et en place
    # Neige de printemps : gelée il y a moins de 8 h, au moins 3 cycles fonte-regel, portante, juste décaillée.
    moquette = (eau > 0.15) & (eau <= 4.5) & (gel_h <= 8) & (cycles >= 2.5) & (croute >= 4) & (meuble < 4) & (hn72 < 3)
    cas = [
        hauteur < HAUTEUR_MIN,
        moquette,
        eau > 0.4,
        (vente >= VENT_SEUIL) & (meuble >= 3),
        (neuf >= 15) & (meuble >= 15) & ((croute < 1) | (meuble >= CROUTE_MASQUEE)),
        neuf >= 5,
        (meuble >= 5),
        (croute >= 8) & (cycles >= 3.5),                  # plusieurs cycles : la croûte porte, c'est du béton
        croute >= 1,
        vente >= 0.15,                                    # plus rien de meuble et du vent : décapé jusqu'au vieux fond
    ]
    quoi = [INSUFFISANTE, PRINTEMPS, HUMIDE, VENTEE, POUDREUSE, FRAICHE, FROIDE, DURE, CROUTE, DURE]
    t = np.select(cas, quoi, FROIDE)

    jours = age / 24
    note = np.select([t == k for k in range(9)], [
        80 + (neuf - 15) * 0.6,
        62 + (neuf - 5) * 1.8,
        65 - np.clip(jours - 2, 0, 14) * 1.3 + np.clip((meuble - 12) * 0.4, -4, 5),
        45 - 35 * (vente - VENT_SEUIL) + np.clip((meuble - 10) * 0.3, 0, 5),
        # optimum de la moquette : 0,5 à 2,5 mm d'eau ; plus de cycles = plus lisse
        84 - 10 * np.clip(0.5 - eau, 0, 0.5) / 0.35 - 6 * np.clip(eau - 2.5, 0, 2) + np.clip(cycles - 4, -1.5, 3) * 1.5,
        10 + np.clip(croute, 0, 12) * 0.9 + np.clip(cycles, 0, 4) * 1.5 + np.clip(meuble - 2, 0, 3) * 2 + np.clip(eau, 0, 0.4) * 10,
        30 - np.clip(croute - 8, 0, 20) * 0.3 - 8 * vente,
        42 - 5 * np.clip(eau - 0.4, 0, 6),
        hauteur / HAUTEUR_MIN * 10,
    ])
    note = np.clip(note, FOURCHETTES[t, 0], FOURCHETTES[t, 1])
    froid = (t == POUDREUSE) | (t == FRAICHE) | (t == FROIDE)
    note = note - np.where(froid, 45 * vente, 0)                                             # un peu travaillée par le vent
    sentie = np.clip((CROUTE_MASQUEE - meuble) / 13, 0, 1.4)
    note = note - np.where(froid & (croute >= 1), 12 * sentie, 0)                            # on sent la croûte dessous
    note = note - np.where(froid, 2 * np.clip(ta + 3, 0, 4), 0)                              # elle s'alourdit près de 0 °C
    note = note - np.where(froid, 8 * trace * np.clip(jours / 2, 0, 1), 0)                   # bord de piste : tracée en deux jours
    note = np.where(froid, np.maximum(note, 35), note)                                       # reste meilleure qu'un vrai carton
    # Fond mince : les cailloux, surtout en altitude où rien ne les recouvre (pas d'herbe)
    mince = np.clip((HAUTEUR_PLEINE - hauteur) / (HAUTEUR_PLEINE - HAUTEUR_MIN), 0, 1)
    note = note - np.where(t == INSUFFISANTE, 0, mince * np.where(alt > 2300, 22, 14))
    brute = note
    note = np.clip(note - np.where(t == INSUFFISANTE, 0, visibilite), np.where(t == INSUFFISANTE, 0, 3), 100)
    return t, note, brute


def gene_visibilite(nebulosite, hr, precip, vent):
    """Points perdus (0–15) : jour blanc, neige qui tombe, tempête."""
    g = np.where((nebulosite >= 95) & (hr >= 92), 7.0, np.where(nebulosite >= 90, 3.0, 0.0))
    g = g + np.where(precip >= 1, 6, np.where(precip >= 0.3, 4, 0)) + np.clip((vent - 45) / 25, 0, 1) * 6
    return np.where(vent > 70, 15.0, np.minimum(g, 15.0))


def composantes(e, hn72, hauteur, visibilite):
    """Cinq notes 0–100 qui expliquent la qualité (100 = parfait)."""
    meuble = e["frais"] + e["vieux"]
    neuf = np.minimum(hn72, meuble)
    abime = np.clip(np.where(meuble >= 8, 0, e["croute"] / 6 * np.clip((8 - meuble) / 8, 0, 1)) + e["eau"] / 1.5, 0, 1)
    return {
        "fraicheur": np.clip(neuf / 30 * 75 + np.clip(meuble, 0, 20) * 1.25 * np.exp(-e["age"] / 240), 0, 100),
        "conservation": 100 * (1 - abime),
        "vent": 100 * (1 - np.clip(e["vente"], 0, 1)),
        "fond": np.clip((hauteur - HAUTEUR_MIN) / (HAUTEUR_PLEINE + 20 - HAUTEUR_MIN), 0, 1) * 100,
        "visibilite": 100 * (1 - visibilite / 15),
    }
