"""Météo : fusion des modèles, température réelle en altitude, vent des crêtes, neige ou pluie.

Deux corrections importantes sur les données brutes :
- Open-Meteo descend ou monte la température d'une maille avec un gradient FIXE (6,5 °C/km). Nos trois
  niveaux par station ne voient donc jamais une inversion. On les recale sur la température de l'air libre
  (850 et 700 hPa si disponibles, sinon l'isotherme 0 °C).
- Le vent à 10 m d'une maille de vallée ne dit rien des crêtes : on l'estime depuis le vent à 700 hPa.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

from ..config import JOURS_PREVISION, PARIS, STATION, STATIONS
from . import soleil

UTC = dt.timezone.utc
Z850, Z700 = 1480.0, 3030.0      # repli seulement : altitudes moyennes des niveaux 850 et 700 hPa en hiver (m)
GRADIENT = 0.0065                # °C/m, atmosphère standard, hors de la plage couverte par les modèles
MODELES = ("AROME", "ARPEGE", "ICON", "ECMWF")

CHAMPS = ("hr", "precip_mm", "vent_kmh", "rafales_kmh", "vent_dir", "nebulosite", "dni", "diffus", "global",
          "vent700_kmh", "dir700", "t700", "t850", "z700", "z850")
DEFAUTS = {"hr": 70.0, "precip_mm": 0.0, "vent_kmh": 5.0, "rafales_kmh": 10.0, "vent_dir": 270.0, "nebulosite": 50.0,
           "dni": 0.0, "diffus": 0.0, "global": 0.0, "vent700_kmh": 20.0, "dir700": 270.0}


# ───────────────────────────── physique ─────────────────────────────

def pression_vapeur(t):
    """Pression de vapeur saturante sur l'eau (hPa), formule de Magnus."""
    return 6.112 * np.exp(17.62 * t / (243.12 + t))


def thermometre_mouille(t, hr):
    """Température du thermomètre mouillé (°C), formule de Stull (2011)."""
    hr = np.clip(hr, 5, 99)
    return (t * np.arctan(0.151977 * np.sqrt(hr + 8.313659)) + np.arctan(t + hr) - np.arctan(hr - 1.676331)
            + 0.00391838 * hr ** 1.5 * np.arctan(0.023101 * hr) - 4.686035)


def part_neige(tw):
    """Part de neige dans les précipitations : 1 sous 0 °C mouillé, 0 au-dessus de 1,2 °C."""
    return np.clip((1.2 - tw) / 1.2, 0, 1)


def densite_neige(t, vent_ms):
    """Densité de la neige fraîche (kg/m³), Pahaut 1976, celle de Crocus (modèle de Météo-France)."""
    return np.maximum(50.0, 109 + 6 * t + 26 * np.sqrt(np.maximum(vent_ms, 0)))


def facteur_vent_altitude(z):
    """Part du vent à 700 hPa ressentie sur une pente exposée à l'altitude z.

    Calé sur le bulletin du 8/12/2026 (25–30 km/h à 2 500 m, 50–55 à 3 500 m, pour ~47 km/h à 700 hPa)
    et sur AROME à 10 m au-dessus de Val Thorens (27 km/h au même moment).
    """
    return np.interp(z, [1500, 2000, 2500, 3000, 3500], [0.25, 0.45, 0.63, 0.85, 1.0])


def facteur_altitude_pluie(z):
    """Les précipitations augmentent d'environ 25 % par 1 000 m dans les Alpes du Nord en hiver."""
    return np.clip(1 + 0.00025 * (np.asarray(z, float) - 2100), 0.85, 1.3)


# ───────────────────────────── séries ─────────────────────────────

def _tableau(v, n, defaut=None):
    """Liste JSON → tableau sans trou. Les trous sont interpolés, ou remplis par le défaut si tout manque."""
    a = np.full(n, np.nan)
    if v:
        src = np.array([np.nan if x is None else x for x in v], float)[:n]
        a[: len(src)] = src
    ok = ~np.isnan(a)
    if not ok.any():
        return None if defaut is None else np.full(n, float(defaut))
    if not ok.all():
        i = np.arange(n)
        a[~ok] = np.interp(i[~ok], i[ok], a[ok])
    return a


def _brut(v, n):
    a = np.full(n, np.nan)
    if v:
        src = np.array([np.nan if x is None else x for x in v], float)[:n]
        a[: len(src)] = src
    return a


def couvre(p) -> bool:
    """Un modèle compte pour une période s'il en prévoit les trois quarts au moins. Au dernier jour de son échéance
    il lui manque quelques heures : l'écarter cacherait un désaccord (ARPEGE seul voyait 12 mm le 14/12/2026)."""
    return len(p) > 0 and np.isnan(p).mean() <= 0.25


class MeteoStation:
    """Séries d'une station. Tout ce qui dépend de l'altitude est une méthode."""

    def __init__(self, ident: str, points: list[dict], n: int):
        self.id = ident
        st = STATION[ident]
        self.lon, self.lat = st.meteo
        points = sorted(points, key=lambda p: p["alt"])
        self.z = np.array([p["alt"] for p in points], float)
        self.niveaux = [p["niveau"] for p in points]
        self.t = np.array([_tableau(p["serie"].get("t"), n, -3.0) for p in points])      # (3, n)
        mid = points[len(points) // 2]
        s = mid["serie"]
        for c in CHAMPS:
            setattr(self, c, _tableau(s.get(c), n, DEFAUTS.get(c)))
        self.precip_mm = np.clip(self.precip_mm, 0, None)
        self.t_mid, self.z_mid = self.t[len(points) // 2], self.z[len(points) // 2]
        self.iso0_brut = _brut(s.get("iso0"), n)       # null = inconnue, jamais comblée
        self.z700 = np.full(n, Z700) if self.z700 is None else self.z700
        self.z850 = np.full(n, Z850) if self.z850 is None else self.z850
        # modèles séparés, pour l'incertitude : température (niveau milieu) et précipitations, nan hors échéance
        self.modeles = {}
        for nom in MODELES:
            m = (mid.get("modeles") or {}).get(nom)
            if m and m.get("precip_mm"):
                self.modeles[nom] = {"t": _brut(m.get("t"), n), "p": _brut(m["precip_mm"], n)}

    # — température —
    def air_libre(self, z):
        """Température de l'air libre (n, len(z)) d'après 850/700 hPa, sinon l'isotherme 0 °C. nan si inconnue."""
        z = np.atleast_1d(np.asarray(z, float))[None, :]
        if self.t700 is not None and self.t850 is not None:
            t7, t8 = self.t700[:, None], self.t850[:, None]
            z7, z8 = self.z700[:, None], self.z850[:, None]
            milieu = t8 + (t7 - t8) * (z - z8) / (z7 - z8)
            haut = t7 - GRADIENT * (z - z7)
            bas = t8 + 0.005 * (z8 - z)            # sous 850 hPa : gradient d'hiver de basse couche, plus faible
            return np.where(z > z7, haut, np.where(z < z8, bas, milieu))
        iso = self.iso0_brut[:, None]
        # au-dessus de l'iso 0 : 6 °C/km ; en dessous : 4,5 °C/km, plafonné (couche stable)
        return np.where(z > iso, -0.006 * (z - iso), np.minimum(0.0045 * (iso - z), 8.0))

    def temperature(self, z):
        """Température de l'air à 2 m à l'altitude z : maille du modèle recalée sur l'air libre. (n, len(z))"""
        z = np.atleast_1d(np.asarray(z, float))
        pente = (self.t[-1] - self.t[0]) / (self.z[-1] - self.z[0])
        maille = self.t_mid[:, None] + pente[:, None] * (z - self.z_mid)[None, :]
        libre = self.air_libre(z)
        # Poids de l'air libre, calé sur les postes du 16/11 au 9/12/2026 : en fond de vallée l'air froid stagne
        # (la maille a raison), sur les pentes hautes il s'écoule (l'air libre a raison), de jour plus que de nuit.
        poids = np.interp(z, [1700, 2300, 2900], [0.35, 0.5, 0.8])[None, :] + np.where(self.jour_clair, 0.15, 0.0)[:, None]
        return np.where(np.isnan(libre), maille, maille + poids * (np.nan_to_num(libre) - maille))

    def vapeur(self, z):
        """Pression de vapeur de l'air (hPa) : mesurée au niveau milieu, elle diminue d'un facteur e en 2 500 m."""
        z = np.atleast_1d(np.asarray(z, float))
        e = self.hr / 100 * pression_vapeur(self.t_mid)
        return e[:, None] * np.exp(-(z - self.z_mid) / 2500)[None, :]

    def humidite(self, z, t=None):
        t = self.temperature(z) if t is None else t
        # La maille est saturée quand il précipite : on garde alors cette information plutôt que la vapeur reconstituée.
        hr = np.clip(100 * self.vapeur(z) / pression_vapeur(t), 5, 100)
        return np.where(self.precip_mm[:, None] > 0.1, np.maximum(hr, self.hr[:, None]), hr)

    # — vent —
    def vent(self, z):
        """Vent moyen (km/h) sur une pente exposée. (n, len(z))"""
        f = facteur_vent_altitude(np.atleast_1d(z))
        return np.maximum(self.vent_kmh[:, None], f[None, :] * self.vent700_kmh[:, None])

    def rafales(self, z):
        # 1,45 : rapport rafale / vent moyen usuel en montagne
        return np.maximum(self.rafales_kmh[:, None], 1.45 * self.vent(z))

    @property
    def direction(self):
        """Direction d'où vient le vent, en altitude (les brises de vallée à 10 m ne transportent pas la neige)."""
        return self.dir700

    def iso0(self):
        """Isotherme 0 °C : celle du modèle, sinon celle de l'air libre, sinon celle de la maille."""
        z = np.arange(400, 4601, 100.0)
        prof = self.air_libre(z)
        if np.isnan(prof).all(axis=1).any():
            pente = (self.t[-1] - self.t[0]) / (self.z[-1] - self.z[0])
            maille = self.t_mid[:, None] + pente[:, None] * (z - self.z_mid)[None, :]
            prof = np.where(np.isnan(prof), maille, prof)
        pos = prof > 0
        k = np.where(pos.any(axis=1), len(z) - 1 - np.argmax(pos[:, ::-1], axis=1), 0)
        est = z[k]
        return np.where(np.isnan(self.iso0_brut), est, self.iso0_brut)

    def neige_pluie(self, z, p, decalage=0.0, sans_vent=False):
        """(neige cm, pluie mm, part de neige) à l'altitude z pour une série de précipitations p (n,).

        sans_vent : densité sur une parcelle de mesure abritée (2 m/s). C'est la bonne mesure pour le danger : le vent
        tasse la neige (moins de centimètres) mais ne retire pas un gramme de surcharge.
        """
        t = self.temperature(z) + (decalage if np.ndim(decalage) == 0 else np.asarray(decalage)[:, None])
        hr = self.humidite(z, t)
        # La neige qui fond en tombant refroidit l'air : sous une averse franche, la limite pluie-neige descend bien
        # sous l'isotherme 0 °C (1 400 m pour 1 800 m dans le bulletin du 9/12/2026 ; postes 1 à 2 °C sous le modèle).
        froid = 0.8 * np.clip(np.nan_to_num(p), 0, 1)[:, None]
        fn = part_neige(thermometre_mouille(t, hr) - froid)
        eau = np.nan_to_num(p)[:, None] * facteur_altitude_pluie(np.atleast_1d(z))[None, :]
        rho = densite_neige(np.minimum(t, 1.0), 2.0 if sans_vent else self.vent(z) / 3.6 * 0.5)
        return eau * fn * 100 / rho, eau * (1 - fn), fn


class Meteo:
    """Toutes les stations, sur la même échelle de temps locale."""

    def __init__(self, brut: dict, maintenant: dt.datetime):
        self.maintenant = maintenant.astimezone(PARIS)
        self.aujourdhui = self.maintenant.date()
        self.jours = [(self.aujourdhui + dt.timedelta(d)).isoformat() for d in range(JOURS_PREVISION)]
        temps = [t[:16] for t in brut["temps"]]
        n0 = len(temps)
        # Cache trop vieux pour couvrir J+6 : on prolonge l'échelle de temps, les séries répètent leur dernière
        # valeur, et `couvert` fait tomber la confiance de ces jours-là à presque rien.
        fin = f"{self.jours[-1]}T23:00"
        t = dt.datetime.fromisoformat(temps[-1])
        while temps[-1] < fin:
            t += dt.timedelta(hours=1)
            temps.append(t.strftime("%Y-%m-%dT%H:%M"))
        self.temps, self.n, self.n_reel = temps, len(temps), n0
        local = [dt.datetime.fromisoformat(x) for x in temps]
        self.utc = np.array([np.datetime64(x.replace(tzinfo=PARIS).astimezone(UTC).replace(tzinfo=None), "s") for x in local])
        self.iso = [x.replace(tzinfo=PARIS).isoformat(timespec="seconds") for x in local]
        self.date = np.array([x[:10] for x in temps])
        self.heure = np.array([x.hour for x in local])
        self.index = {(d, int(h)): i for i, (d, h) in enumerate(zip(self.date, self.heure))}
        cle = self.maintenant.strftime("%Y-%m-%d"), self.maintenant.hour
        self.i0 = self.index.get(cle, min(int(brut.get("maintenant") or 0), self.n - 1))
        try:
            recu = dt.datetime.fromisoformat(brut["recupere_le"])
            self.age_h = max(0.0, (self.maintenant - recu).total_seconds() / 3600)
        except (KeyError, ValueError, TypeError):
            self.age_h = 24.0
        self.couvert = [f"{j}T23:00" <= temps[n0 - 1] for j in self.jours]

        par_station: dict[str, list] = {}
        for p in brut["points"]:
            par_station.setdefault(p["station"], []).append(p)
        manquantes = [s.id for s in STATIONS if s.id not in par_station]
        if manquantes:
            raise RuntimeError(f"météo absente pour {manquantes}")
        self.stations = {s.id: MeteoStation(s.id, par_station[s.id], self.n) for s in STATIONS}
        milieu_heure = self.utc - np.timedelta64(30, "m")     # rayonnement et pluie : moyenne de l'heure écoulée
        for st in self.stations.values():
            st.hauteur_soleil, st.azimut = soleil.position(milieu_heure, st.lon, st.lat)
            st.dni, st.dni_brut = soleil.direct_sous_nuages(st.dni, st.nebulosite), st.dni
            setattr(st, "global", np.minimum(getattr(st, "global"), st.diffus + st.dni * np.maximum(np.sin(np.radians(st.hauteur_soleil)), 0)))
            st.jour_clair = (self.heure >= 10) & (self.heure <= 17)
            st.precip_mm[n0:] = 0
            for m in st.modeles.values():
                m["p"][n0:] = np.nan
            st.precip_sim, st.precip_pess = self._fusion(st)

    def masque_jour(self, j: int, futur_seulement: bool = False):
        m = self.date == self.jours[j]
        if futur_seulement:
            m = m & (np.arange(self.n) > self.i0)
        return m

    def totaux_modeles(self, st: MeteoStation, masque) -> dict[str, float]:
        """Cumul de précipitations par modèle sur un masque, seulement si le modèle couvre l'essentiel de la période."""
        sortie = {}
        for nom, m in st.modeles.items():
            p = m["p"][masque]
            if couvre(p):
                sortie[nom] = float(np.nansum(p))
        return sortie

    def _fusion(self, st: MeteoStation):
        """Précipitations horaires pour la simulation : médiane des modèles (qualité) et pire modèle (danger).

        On garde le déroulé heure par heure de la meilleure série et on l'ajuste au total du jour. Le danger,
        lui, est calculé avec le modèle le plus neigeux : dans le doute, plus dangereux.
        """
        sim, pess = st.precip_mm.copy(), st.precip_mm.copy()
        for j in range(len(self.jours)):
            m = self.masque_jour(j, futur_seulement=True)
            tot = self.totaux_modeles(st, m)
            if not m.any() or not tot:
                continue
            base = float(st.precip_mm[m].sum())
            for cible, serie in ((float(np.median(list(tot.values()))), sim), (max([*tot.values(), base]), pess)):
                if base > 0.5:
                    serie[m] = st.precip_mm[m] * min(cible / base, 4.0)
                elif cible > 0.3:
                    # la meilleure série est sèche mais d'autres modèles voient de la neige : on prend leur déroulé
                    nom = min(tot, key=lambda k: abs(tot[k] - cible))
                    serie[m] = st.modeles[nom]["p"][m] * (cible / tot[nom] if tot[nom] > 0 else 0)
        return sim, pess
