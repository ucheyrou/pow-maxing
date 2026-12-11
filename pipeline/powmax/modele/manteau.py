"""Surface neigeuse heure par heure, pour toutes les colonnes à la fois (une colonne = un point de pente).

La température de surface suit un bilan d'énergie (soleil, infrarouge, échange avec l'air, évaporation) : c'est
lui qui décide de la fonte, du regel et des croûtes. Le reste (tassement, vent) est plus empirique.
La hauteur totale n'est PAS simulée : elle vient de S2M (Météo-France), voir hauteur_totale().
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import ORIENTATIONS, STATION, STATIONS
from . import soleil
from .meteo import Meteo

SIGMA = 5.67e-8            # constante de Stefan-Boltzmann
FUSION = 334e3             # chaleur de fusion de la glace (J/kg) : 1 kg/m² = 1 mm d'eau
CAPACITE = 4.0e4           # capacité thermique des ~10 premiers cm de neige (J/m²/K)
CONDUCTION = 1.0           # flux de chaleur venant du manteau (W/m²/K) : ~0,2 W/m/K sur 20 cm
SEUIL_VENT_FRAIS = 20.0    # km/h : au-delà, une neige fraîche est transportée
SEUIL_VENT_VIEUX = 26.0    # km/h : idem pour une vieille poudre à faces planes, sans cohésion
ETATS = ("frais", "vieux", "eau", "croute", "cycles", "vente", "accu", "gel_h", "ts", "age")


@dataclass
class Colonnes:
    station: np.ndarray       # index dans STATIONS
    alt: np.ndarray
    orient: np.ndarray        # degrés
    pente: np.ndarray
    horizon: np.ndarray       # (C, 36)

    def __len__(self):
        return len(self.alt)


@dataclass
class Forcage:
    """Conditions à la surface de chaque colonne, formes (heures, colonnes)."""
    ta: np.ndarray            # air, °C
    ea: np.ndarray            # vapeur de l'air, hPa
    hr: np.ndarray
    vent: np.ndarray          # km/h, pente exposée
    face_vent: np.ndarray     # cosinus : +1 plein sous le vent, −1 plein au vent
    neige: np.ndarray         # cm/h
    charge: np.ndarray        # cm/h, comme s'il n'y avait pas de vent : la surcharge, pour le danger
    pluie: np.ndarray         # mm/h
    sw: np.ndarray            # W/m² solaire reçu
    lw: np.ndarray            # W/m² infrarouge reçu
    au_soleil: np.ndarray     # bool : soleil direct prévu
    expose: np.ndarray        # bool : soleil direct si le ciel est clair


def forcer(meteo: Meteo, cols: Colonnes, pessimiste: bool = False) -> Forcage:
    n, c = meteo.n, len(cols)
    champs = {k: np.empty((n, c), bool if k in ("au_soleil", "expose") else np.float32) for k in Forcage.__dataclass_fields__}
    for i, s in enumerate(STATIONS):
        k = np.flatnonzero(cols.station == i)
        if not len(k):
            continue
        st = meteo.stations[s.id]
        z, p = cols.alt[k], cols.pente[k]
        ta = st.temperature(z)
        hr = st.humidite(z, ta)
        sw, lum, expo = soleil.eclairement(st.hauteur_soleil, st.azimut, st.dni, st.diffus, getattr(st, "global"),
                                     p, cols.orient[k], cols.horizon[k])
        ea = hr / 100 * 6.112 * np.exp(17.62 * ta / (243.12 + ta))
        tk = ta + 273.15
        # Infrarouge du ciel : Brutsaert (1975) par ciel clair, puis les nuages. Un ciel bas et humide rayonne
        # presque comme un corps noir, un voile d'altitude beaucoup moins : l'humidité de l'air les départage.
        clair = np.clip(1.24 * (ea / tk) ** (1 / 7), 0.6, 0.85)
        neb = (st.nebulosite / 100)[:, None] ** 2
        couvert = 0.86 + 0.12 * np.clip((hr - 55) / 35, 0, 1)
        emis = clair + (couvert - clair) * neb
        vs = soleil.ciel_visible(p)[None, :]
        lw = vs * emis * SIGMA * tk ** 4 + (1 - vs) * SIGMA * (np.minimum(ta, 1) + 273.15 - 2) ** 4
        neige, pluie, _ = st.neige_pluie(z, st.precip_pess if pessimiste else st.precip_sim)
        charge = st.neige_pluie(z, st.precip_pess if pessimiste else st.precip_sim, sans_vent=True)[0]
        fv = np.cos(np.radians(cols.orient[k][None, :] - (st.direction[:, None] + 180)))
        for nom, v in dict(ta=ta, ea=ea, hr=hr, vent=st.vent(z), face_vent=fv, neige=neige, charge=charge, pluie=pluie, sw=sw, lw=lw, au_soleil=lum, expose=expo).items():
            champs[nom][:, k] = v
    return Forcage(**champs)


def simuler(f: Forcage, instants: list[int]) -> dict[str, np.ndarray]:
    """Rejoue toutes les heures. Renvoie chaque état aux instants demandés (K, C), et fonte/neige horaires (n, C)."""
    n, c = f.ta.shape
    frais, eau, croute, cycles, vente, accu = (np.zeros(c) for _ in range(6))
    vieux = np.full(c, 10.0)               # départ il y a 30 jours : effet oublié depuis longtemps
    ts, td = np.full(c, -5.0), np.full(c, -4.0)
    gel_h, age, mou = np.zeros(c), np.full(c, 240.0), np.zeros(c, bool)
    fonte_h = np.zeros((n, c), np.float32)
    garde = {i: k for k, i in enumerate(instants)}
    sortie = {e: np.zeros((len(instants), c), np.float32) for e in ETATS}
    es0 = 6.112
    for i in range(n):
        hn, pl, u, ta = f.neige[i].astype(float), f.pluie[i].astype(float), f.vent[i].astype(float), f.ta[i].astype(float)
        # 1. Chute : la neige froide enfouit croûte, carton et eau liquide
        age = (age + 1) * np.exp(-hn / 1.5)
        frais += hn
        vente *= np.where(u < 25, np.exp(-hn / 3), np.exp(-hn / 12))
        cycles *= np.exp(-hn / 6)
        enfouie = eau * (1 - np.exp(-hn / 2))
        eau -= enfouie
        croute += enfouie
        # 2. Bilan d'énergie
        couverture = frais + vieux
        # albédo : 0,88 neuf, 0,70 à dix jours ; grains de fonte 0,66 ; mouillé 0,60
        alb = np.clip(0.88 - 0.018 * age / 24, 0.70, 0.88)
        alb = np.where((croute > 1) & (couverture < 3), np.minimum(alb, 0.66), alb)
        alb = np.where(eau > 0.3, np.minimum(alb, 0.60), alb)
        # échange avec l'air : vent réduit de moitié au ras de la pente, amorti quand l'air est plus chaud (stable)
        h = (1.5 + 1.2 * u / 3.6 * 0.5) * np.where(ta > ts, 0.6, 1.0)
        entrant = (1 - alb) * f.sw[i] + 0.98 * f.lw[i] + h * ta + 2 * h * f.ea[i] + CONDUCTION * td
        es = 6.112 * np.exp(22.46 * ts / (272.62 + ts))
        q = entrant - 0.98 * SIGMA * (ts + 273.15) ** 4 - h * ts - 2 * h * es - CONDUCTION * ts
        dq = 4 * 0.98 * SIGMA * (ts + 273.15) ** 3 + h + 2 * h * es * 22.46 * 272.62 / (272.62 + ts) ** 2 + CONDUCTION
        ts1 = ts + q * 3600 / (CAPACITE + dq * 3600)          # implicite : stable au pas d'une heure
        q0 = entrant - 0.98 * SIGMA * 273.15 ** 4 - 2 * h * es0  # bilan d'une surface à 0 °C
        mouille = eau > 1e-3
        fonte = np.where(mouille, np.maximum(q0, 0) * 3600, np.where(ts1 > 0, np.maximum(q0 * 3600 + CAPACITE * ts, 0), 0)) / FUSION
        froid = np.maximum(-q0, 0) * 3600 * mouille
        regel = np.minimum(eau, froid / FUSION)
        reste = froid - regel * FUSION
        fige = mouille & (eau - regel < 1e-3) & (q0 < 0)
        ts = np.where(mouille, np.where(fige, -reste / (CAPACITE + dq * 3600), 0.0), np.minimum(ts1, 0.0))
        td = np.clip(td + (ts - td) / 120, -15, 0)              # le manteau suit la surface en ~5 jours
        eau = np.minimum(eau + fonte + pl - regel, 10.0)        # au-delà de 10 mm, l'eau percole plus bas
        croute = np.minimum(croute + regel, 60.0) * np.where(mouille, 1.0, np.exp(-1 / 480))  # une croûte froide se délite en ~20 jours
        fonte_h[i] = fonte
        # 3. La neige qui a pris l'eau n'est plus de la poudre
        detruit = np.exp(-(fonte + pl) / 0.45)          # 0,5 mm d'eau suffit à emprisonner l'essentiel sous une croûte
        frais *= detruit
        vieux *= detruit
        mou |= eau > 0.3
        gele = eau <= 1e-3
        cycles = np.where(mou & gele, cycles + 1, cycles)
        mou &= ~gele
        gel_h = np.where(gele & (ts < -0.5), 0.0, gel_h + 1)
        # 4. Tassement : 80 h à −10 °C, 30 h à 0 °C ; la moitié de l'épaisseur reste en vieille poudre
        tasse = frais * (1 - np.exp(-1 / (30 + 5 * np.clip(-ts, 0, 10))))
        frais -= tasse
        vieux = np.minimum(vieux + 0.5 * tasse, 35.0) * np.exp(-1 / 600)   # 25 jours
        # 5. Vent
        meuble = frais + 0.6 * vieux
        seuil = np.where(frais > 2, SEUIL_VENT_FRAIS, SEUIL_VENT_VIEUX)
        transport = np.clip((u - seuil) / 25, 0, 2) ** 1.5 * ((ts < -0.3) & (eau < 0.05) & (meuble > 1))
        dispo = np.minimum(meuble / 6, 1)
        fv = f.face_vent[i]
        vente += (1 - vente) * (1 - np.exp(-0.15 * transport * (0.55 + 0.45 * np.abs(fv)) * dispo))
        vente *= np.exp(-1 / 288)                               # un carton se refacette en ~12 jours
        erode = transport * np.maximum(-fv, 0) * 1.8            # cm/h décapés au vent
        pris = np.minimum(frais, erode)
        frais -= pris
        vieux = np.maximum(vieux - 0.4 * (erode - pris), 0)
        # accu : heures de transport (à ~45 km/h) déposées ici, mémoire de 48 h ; même en travers, les creux se chargent
        accu = accu * np.exp(-1 / 48) + transport * (0.25 + 0.75 * np.maximum(fv, 0)) * dispo
        if i in garde:
            k = garde[i]
            for nom, v in zip(ETATS, (frais, vieux, eau, croute, cycles, vente, accu, gel_h, ts, age)):
                sortie[nom][k] = v
    sortie["fonte_h"] = fonte_h
    return sortie


# ───────────────────────────── hauteurs ─────────────────────────────

class Hauteur:
    """Hauteur de neige S2M par altitude × orientation × pente, recalée sur le poste de la station."""

    def __init__(self, s2m: dict | None, postes: dict, meteo: Meteo):
        self.ok = s2m is not None
        self.correction = {}
        if not self.ok:
            # Sans S2M on ne sait pas : seuls les postes renseignent, à plat. Extrapolation prudente.
            mes = [(p["alt"], m["hauteur_cm"]) for p in postes.values() for m in reversed(p["mesures"]) if m.get("hauteur_cm") is not None][:]
            mes = sorted({a: h for a, h in mes}.items())
            if not mes:
                raise RuntimeError("ni S2M ni poste de neige : hauteur de neige inconnue")
            self.secours = mes
            self.date = meteo.jours[0]
            self.passe = {}
            return
        self.date = s2m["date"]
        self.zs = np.array(sorted(s2m["altitudes"]), float)
        ps = sorted(s2m["pentes"])
        self.ps = np.array(ps, float)
        # (pente, altitude, orientation)
        tableau = lambda cm: np.array([[[cm[str(p)][str(int(z))][o] for o in ORIENTATIONS] for z in self.zs] for p in ps], float)
        self.tab = tableau(s2m["hauteur_cm"])
        self.passe = {}                         # les jours d'avant, quand le fichier les donne en entier
        for jour, cm in (s2m.get("historique_cm") or {}).items():
            try:
                self.passe[jour] = tableau(cm)
            except KeyError:
                continue
        plat = s2m.get("plat_cm") or {}
        for ident, p in postes.items():
            recentes = [m for m in p.get("mesures", []) if m.get("hauteur_cm") is not None and m["date"][:10] >= _moins(self.date, 4)]
            if not recentes or ident not in STATION or not plat:
                continue
            zp = sorted((float(z), float(h)) for z, h in plat.items())
            attendu = float(np.interp(p["alt"], *zip(*zp)))
            if attendu < 8:
                continue
            # Racine du rapport, bornée : un poste ne représente pas toutes les pentes autour de lui.
            self.correction[ident] = (p["alt"], float(np.clip((recentes[-1]["hauteur_cm"] / attendu) ** 0.5, 0.75, 1.2)))

    def base(self, cols: Colonnes, jour: str | None = None) -> np.ndarray:
        """Hauteur au matin de `jour` (le dernier connu avant lui) ; sans jour, à la dernière date du fichier."""
        if not self.ok:
            a, h = zip(*self.secours)
            versant = 0.85 + 0.25 * np.cos(np.radians(cols.orient))   # nord plus garni que sud
            return np.interp(cols.alt, a, h) * versant
        iz = np.clip(np.interp(cols.alt, self.zs, np.arange(len(self.zs))), 0, len(self.zs) - 1.001)
        io = (cols.orient % 360) / 45
        # pente : linéaire entre 20 et 40°, prolongée un peu (une pente à 45° garde encore moins de neige au sud)
        fp = np.clip((cols.pente - self.ps[0]) / (self.ps[-1] - self.ps[0]), 0, 1.2)
        z0, o0 = iz.astype(int), io.astype(int) % 8
        fz, fo = iz - z0, io - np.floor(io)
        connu = max((j for j in self.passe if j <= jour), default=min(self.passe, default=None)) if jour and jour < self.date else None
        tab = self.tab if connu is None else self.passe[connu]
        def lire(p):
            t = tab[p]
            return ((t[z0, o0] * (1 - fo) + t[z0, (o0 + 1) % 8] * fo) * (1 - fz)
                    + (t[z0 + 1, o0] * (1 - fo) + t[z0 + 1, (o0 + 1) % 8] * fo) * fz)
        h = lire(0) * (1 - fp) + lire(-1) * fp
        for i, s in enumerate(STATIONS):
            if s.id in self.correction:
                z, r = self.correction[s.id]
                k = cols.station == i
                h[k] *= 1 + (r - 1) * np.exp(-np.abs(cols.alt[k] - z) / 500)   # s'efface loin de l'altitude du poste
        return np.maximum(h, 0)


def _moins(date: str, jours: int) -> str:
    return (np.datetime64(date) - np.timedelta64(jours, "D")).astype(str)


def hauteur_totale(h: Hauteur, cols: Colonnes, f: Forcage, sim: dict, meteo: Meteo, instants: list[int]) -> np.ndarray:
    """S2M prolongée : + neige prévue, − tassement, − fonte. Avant sa date, S2M du jour. (K, C) en cm."""
    base = h.base(cols)
    depart = meteo.index.get((h.date, 7), meteo.i0)          # S2M décrit le matin de sa date
    neuf, reste, socle = np.zeros(len(cols)), np.zeros(len(cols)), base.copy()
    garde = {i: k for k, i in enumerate(instants)}
    out = np.array([h.base(cols, meteo.date[i]) if i <= depart else base for i in instants])
    for i in range(depart + 1, f.ta.shape[0]):
        tasse = neuf * (1 - np.exp(-1 / 50))
        neuf += f.neige[i] - tasse
        reste += 0.45 * tasse
        # le vieux manteau perd ~0,4 % par jour ; 1 mm de fonte ≈ 0,3 cm de neige à 330 kg/m³, qui en grande partie regèle sur place
        socle = np.maximum(socle * (1 - 0.004 / 24) - 0.15 * sim["fonte_h"][i], 0)
        if i in garde:
            out[garde[i]] = neuf + reste + socle
    return out


def cumul(neige: np.ndarray, instants: list[int], heures: int) -> np.ndarray:
    """Neige tombée dans les `heures` précédant chaque instant, tassement compris. (K, C)"""
    poids = np.exp(-np.arange(heures) / 120.0)               # ~18 % de tassement en 24 h
    return np.array([(neige[max(0, i - heures + 1): i + 1][::-1] * poids[: min(heures, i + 1), None]).sum(0) for i in instants])
