"""Position du soleil et énergie reçue par une pente."""
from __future__ import annotations

import numpy as np

J2000 = np.datetime64("2000-01-01T12:00:00")


def position(utc: np.ndarray, lon: float, lat: float) -> tuple[np.ndarray, np.ndarray]:
    """(hauteur, azimut) du soleil en degrés, azimut 0 = nord, sens horaire. Précision ~0,1°, largement assez."""
    d = (utc - J2000) / np.timedelta64(1, "s") / 86400.0
    g = np.radians(357.529 + 0.98560028 * d)                 # anomalie moyenne
    q = 280.459 + 0.98564736 * d
    l = np.radians(q + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))  # longitude écliptique
    e = np.radians(23.439 - 3.6e-7 * d)                      # obliquité
    asc = np.arctan2(np.cos(e) * np.sin(l), np.cos(l))
    dec = np.arcsin(np.sin(e) * np.sin(l))
    gmst = 18.697374558 + 24.06570982441908 * d              # temps sidéral, heures
    ha = np.radians((gmst * 15 + lon) % 360) - asc
    phi = np.radians(lat)
    h = np.arcsin(np.sin(phi) * np.sin(dec) + np.cos(phi) * np.cos(dec) * np.cos(ha))
    az = np.arctan2(-np.sin(ha), np.tan(dec) * np.cos(phi) - np.sin(phi) * np.cos(ha))
    return np.degrees(h), np.degrees(az) % 360


def cos_incidence(hauteur, azimut, pente, orientation):
    """Cosinus de l'angle soleil / perpendiculaire à la pente. Formes : (n,) et (C,) → (n, C)."""
    h, a = np.radians(hauteur)[:, None], np.radians(azimut)[:, None]
    p, o = np.radians(pente)[None, :], np.radians(orientation)[None, :]
    return np.sin(h) * np.cos(p) + np.cos(h) * np.sin(p) * np.cos(a - o)


def hauteur_horizon(azimut, horizon):
    """Hauteur de l'horizon (C, 36) dans la direction du soleil (n,) → (n, C)."""
    x = np.asarray(azimut) / 10.0
    i = np.floor(x).astype(int) % 36
    f = (x - np.floor(x))[:, None]
    hz = np.asarray(horizon, float)
    return (hz[:, i] * (1 - f.T) + hz[:, (i + 1) % 36] * f.T).T


def ciel_visible(pente):
    """Part de ciel vue par la pente (le reste est du terrain, donc de la neige qui réfléchit)."""
    return (1 + np.cos(np.radians(pente))) / 2


def direct_sous_nuages(dni, nebulosite):
    """Rayonnement direct (W/m²) borné par la nébulosité (%).

    Open-Meteo annonce 150 à 260 W/m² de « direct » à midi sous un ciel couvert où il neige. Sous 60 % de nuages on le
    croit ; au-delà, il faut un direct franc (400 W/m² à 100 % : un voile de cirrus) pour que le soleil perce vraiment,
    sinon on n'en garde que la part de ciel libre.
    """
    nuages = np.clip((nebulosite - 60) / 40, 0, 1)
    return np.where(dni >= 120 + 280 * nuages, dni, dni * (1 - nuages))


def eclairement(hauteur, azimut, dni, diffus, total, pente, orientation, horizon):
    """Énergie solaire reçue (W/m²), « au soleil » (pour de vrai), « exposée » (si le ciel était clair). (n, C)"""
    ci = cos_incidence(hauteur, azimut, pente, orientation)
    visible = (hauteur[:, None] > hauteur_horizon(azimut, horizon)) & (hauteur[:, None] > 0) & (ci > 0)
    vs = ciel_visible(pente)[None, :]
    direct = dni[:, None] * np.where(visible, ci, 0)
    # 0,6 : albédo moyen du paysage (neige, rochers, forêt) qui renvoie vers la pente le rayonnement reçu au sol
    sw = direct + diffus[:, None] * vs + 0.6 * total[:, None] * (1 - vs)
    # 120 W/m² : seuil de l'Organisation météorologique mondiale pour dire « il y a du soleil »
    expose = visible & (ci > 0.05)
    return sw, expose & (dni[:, None] > 120), expose
