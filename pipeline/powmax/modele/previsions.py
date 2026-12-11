"""Niveaux d'avalanche des jours sans bulletin, bulletin.json et meteo.json."""
from __future__ import annotations

import datetime as dt

import numpy as np

from ..config import ORIENTATIONS, STATIONS
from .meteo import MODELES, Meteo, couvre, part_neige, thermometre_mouille

URL_BULLETIN = "https://meteofrance.com/meteo-montagne/alpes-du-nord/risques-avalanche"
CONFIANCE = (90, 82, 70, 60, 48, 38, 30)     # par échéance, avant désaccord des modèles
INCERTITUDE = (1, 1, 1, 2, 2, 3, 3)          # points de danger ajoutés quand le niveau est estimé, par échéance


# ───────────────────────────── bulletin ─────────────────────────────

def etat_bulletin(bera: dict | None, meteo: Meteo) -> str:
    """Ne pas croire sur parole l'état écrit par la collecte : il a pu être vrai il y a six heures."""
    if not bera or bera.get("etat") == "absent" or not bera.get("jours"):
        return "absent"
    jours = bera["jours"]
    auj, demain = meteo.jours[0], meteo.jours[1]
    try:
        fini = bool(bera.get("fin")) and dt.datetime.fromisoformat(bera["fin"]) < meteo.maintenant
    except ValueError:
        fini = True
    if bera.get("etat") == "a_jour" and (demain in jours or (auj in jours and not fini)):
        return "a_jour"
    return "perime" if any(j >= (meteo.aujourdhui - dt.timedelta(3)).isoformat() for j in jours) else "absent"


def _paliers(bruts) -> list[dict]:
    n = lambda v: int(np.clip(int(v or 3), 1, 5))
    return [{"de": p.get("de"), "a": p.get("a"), "matin": n(p.get("matin")), "apres_midi": n(p.get("apres_midi"))} for p in bruts]


def _moyenne(meteo: Meteo, fonction) -> np.ndarray:
    return np.mean([fonction(st) for st in meteo.stations.values()], axis=0)


def indices_jour(meteo: Meteo, fonte_sud: np.ndarray) -> list[dict]:
    """Neige, vent et fonte de chaque journée de risque (16 h la veille → 16 h), moyenne des cinq stations."""
    z = np.array([1800.0, 2500.0])
    mixte = lambda s: s.neige_pluie(z, 0.5 * (s.precip_sim + s.precip_pess), sans_vent=True)
    neige = _moyenne(meteo, lambda s: mixte(s)[0])             # (n, 2), entre la médiane et le pire modèle : fait monter
    pluie = _moyenne(meteo, lambda s: mixte(s)[1])[:, 0]       # à 1 800 m
    mediane = _moyenne(meteo, lambda s: s.neige_pluie(z, s.precip_sim, sans_vent=True)[0])[:, 1]     # dit si un jour est calme
    vent = _moyenne(meteo, lambda s: s.vent(np.array([2700.0]))[:, 0])
    vent6 = np.convolve(vent, np.ones(6) / 6, mode="same")     # vent soutenu six heures, pas une pointe
    sortie = []
    for j, jour in enumerate(meteo.jours):
        i16 = meteo.index[(jour, 16)]
        tr = lambda h: slice(max(0, i16 - h + 1), i16 + 1)
        k = int(np.argmax(vent6[tr(24)])) + max(0, i16 - 23)
        mod = [[n[0] for n, _ in neige_par_modele(meteo, s, j, z[1:]).values()] for s in meteo.stations.values()]
        mod = [v for v in mod if v] or [[0.0]]
        dirs = np.radians([s.direction[k] for s in meteo.stations.values()])
        sortie.append(dict(
            hn24=neige[tr(24)].sum(0), hn72=neige[tr(72)].sum(0), hn5j=float(neige[tr(120), 1].sum()),
            vent=float(vent6[tr(24)].max()), dir=float(np.degrees(np.arctan2(np.sin(dirs).mean(), np.cos(dirs).mean())) % 360),
            fonte=float(fonte_sud[meteo.masque_jour(j)].sum()), pluie=float(pluie[tr(24)].sum()), med24=float(mediane[tr(24)].sum()),
            # ce que dit meteo.json ce jour-là (jour civil, mêmes modèles) : c'est ce que le texte doit répéter
            jour_min=float(np.mean([min(v) for v in mod])), jour_med=float(np.mean([np.median(v) for v in mod])), jour_max=float(np.mean([max(v) for v in mod])),
        ))
    return sortie


def niveaux(bera: dict | None, meteo: Meteo, indices: list[dict]) -> tuple[list[dict], str]:
    """Les sept jours : officiels quand Météo-France a publié, estimés ensuite."""
    etat = etat_bulletin(bera, meteo)
    officiels = (bera or {}).get("jours") or {}
    force = etat != "a_jour"
    sortie: list[dict] = []
    if force:
        # Sans bulletin valide : au moins 3, partout, et jamais de baisse tant que l'officiel n'est pas revenu.
        dernier = officiels[max(officiels)] if officiels else None
        depart = [max(3, p["matin"], p["apres_midi"]) for p in _paliers(dernier["paliers"])] if dernier else [3]
        courant = {"paliers": [{"de": None, "a": None, "matin": max(depart), "apres_midi": max(depart)}], "orientations": list(ORIENTATIONS)}
    else:
        prem = min((j for j in officiels if j >= meteo.jours[0]), default=max(officiels))
        courant = {"paliers": _paliers(officiels[prem]["paliers"]), "orientations": list(officiels[prem]["orientations"])}
    xml = (bera or {}).get("xml") or {}
    j2 = None
    if xml.get("date") and xml.get("niveau_j2"):
        j2 = ((dt.date.fromisoformat(xml["date"]) + dt.timedelta(2)).isoformat(), int(xml["niveau_j2"]))
    calme = 0                              # jours calmes et froids déjà écoulés
    passe = [(dt.date.fromisoformat(h["date"]), int(h["niveau"])) for h in xml.get("historique") or [] if h.get("niveau")]
    dernier_3 = max((d for d, n in passe if n >= 3), default=dt.date(2000, 1, 1))
    for j, jour in enumerate(meteo.jours):
        if not force and jour in officiels:
            o = officiels[jour]
            pal = _paliers(o["paliers"]) or [{"de": None, "a": None, "matin": int(o["niveau_max"]), "apres_midi": int(o["niveau_max"])}]
            courant = {"paliers": pal, "orientations": [v for v in o["orientations"] if v in ORIENTATIONS]}
            sortie.append(dict(date=jour, officiel=True, force=False, commentaire=o.get("commentaire"), **courant))
            calme = 0
            if max(max(p["matin"], p["apres_midi"]) for p in pal) >= 3:
                dernier_3 = dt.date.fromisoformat(jour)
            continue
        x = indices[j]
        chaud = x["fonte"] >= 3 or (x["fonte"] >= 0.8 and x["hn5j"] >= 20)
        # Un niveau de moins APRÈS deux jours calmes et froids, si le jour même n'apporte ni neige ni vent. Jamais sous 2
        # dans les cinq jours qui suivent un niveau 3 : une couche fragile enfouie met plus longtemps à se souder.
        tranquille = x["med24"] < 5 and x["vent"] < 45
        baisse = calme >= 2 and tranquille and x["hn24"][1] < 5 and j > 0       # pas de baisse si un modèle voit de la neige
        calme = 0 if (baisse or chaud or not tranquille) else calme + 1
        mini = 2 if (dt.date.fromisoformat(jour) - dernier_3).days <= 5 else 1
        pal, raisons = [], []
        for p in courant["paliers"]:
            k = 0 if (p["de"] is None and p["a"] is not None) else 1
            n = max(p["matin"], p["apres_midi"])
            hn24, hn72 = float(x["hn24"][k]), float(x["hn72"][k])
            if j > 0 or not sortie:
                hausse = 2 if (hn72 >= 60 and hn24 >= 15) else 1 if (hn24 >= 30 or (hn24 >= 20 and x["vent"] >= 50)) else 0
                # Seuils critiques de neige fraîche (école suisse) : 15 cm avec du vent suffisent pour un niveau 3
                cible = (5 if hn72 >= 120 else 4 if (hn72 >= 60 or (hn72 >= 40 and x["vent"] >= 50))
                         else 3 if (hn72 >= 30 or (hn24 >= 15 and x["vent"] >= 45)) else 1)
                plafond = 5 if hn72 >= 100 else max(4, n)      # le niveau 5 suppose une chute exceptionnelle
                n = min(max(n + hausse, cible, n), plafond)
                if baisse:
                    n = max(n - 1, min(n, mini))
            if force:
                n = max(n, 3)
            if j2 and j2[0] == jour:
                n = max(n, j2[1])                              # tendance officielle à deux jours : un plancher
            # Un redoux ne mène pas tout le massif au-dessus de 3, sauf pluie ou beaucoup de neige récente : le reste
            # passe par la correction « redoux » de chaque face ensoleillée.
            apm = max(n, min(n + 1, 4 if (x["pluie"] >= 2 or x["hn5j"] >= 40) else 3)) if chaud else n
            pal.append({"de": p["de"], "a": p["a"], "matin": n, "apres_midi": apm})
        if x["jour_max"] - x["jour_med"] >= 8:
            raisons.append(f"les modèles divergent, de {round(x['jour_min'])} à {round(x['jour_max'])} cm attendus à 2 500 m")
        elif x["jour_med"] >= 5:
            raisons.append(f"environ {round(x['jour_med'])} cm attendus à 2 500 m")
        if x["vent"] >= 45:
            raisons.append(f"vent soutenu jusqu'à {round(x['vent'] / 5) * 5} km/h en altitude")
        if chaud:
            raisons.append("réchauffement au soleil l'après-midi")
        if baisse:
            raisons.append("plusieurs jours calmes, le manteau se stabilise lentement")
        if max(max(p["matin"], p["apres_midi"]) for p in pal) >= 3:
            dernier_3 = dt.date.fromisoformat(jour)
        versants = set(courant["orientations"])
        if x["vent"] >= 35 and x["hn24"][1] >= 5:
            versants |= {o for i, o in enumerate(ORIENTATIONS) if np.cos(np.radians(i * 45 - x["dir"] - 180)) > -0.1}
        if chaud:
            versants |= {"E", "SE", "S", "SO", "O"}
        base = "Bulletin officiel indisponible, niveau supposé par prudence" if force else "Niveau estimé par notre calcul, pas encore publié par Météo-France"
        courant = {"paliers": [dict(p, apres_midi=p["matin"]) for p in pal], "orientations": [o for o in ORIENTATIONS if o in versants]}
        sortie.append(dict(date=jour, officiel=False, force=force, paliers=pal, orientations=courant["orientations"],
                           commentaire=base + (" : " + ", ".join(raisons) if raisons else "") + "."))
    return sortie, etat


def json_bulletin(bera: dict | None, jours: list[dict], etat: str) -> dict:
    b = bera or {}
    xml = b.get("xml") or {}
    textes = b.get("textes") or {}
    return {
        "massif": "Vanoise",
        "etat": etat,
        "source": b.get("source") or "Météo-France",
        "url": URL_BULLETIN,
        "emis_le": b.get("emis_le"),
        "valide_jusqu_a": b.get("fin"),
        "jours": [{
            "date": j["date"], "officiel": j["officiel"],
            "niveau_max": max(max(p["matin"], p["apres_midi"]) for p in j["paliers"]),
            "paliers": j["paliers"], "orientations": j["orientations"], "commentaire": j["commentaire"],
        } for j in jours],
        "textes": {k: textes.get(k) for k in ("resume", "stabilite", "qualite", "tendance")},
        "situations": b.get("situations") or [],
        "complements_du": xml.get("date"),            # l'archive a un à deux jours de retard : la dire, pas la cacher
        "neige_fraiche": xml.get("neige_fraiche") or [],
        "enneigement": xml.get("enneigement") or [],
        "limite_skiable": xml.get("limite_skiable"),
    }


# ───────────────────────────── météo ─────────────────────────────

def neige_par_modele(meteo: Meteo, st, j: int, z) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """{modèle: (neige cm, pluie mm) du jour à chaque altitude}. Un modèle qui ne couvre pas l'essentiel du jour est écarté."""
    m = meteo.masque_jour(j)
    sortie = {}
    for nom, mod in st.modeles.items():
        p = mod["p"][m]
        if not couvre(p):
            continue
        # Écart de température de ce modèle à la série retenue : décide neige ou pluie. Borné, car deux mailles
        # d'altitudes différentes divergent sans que ce soit de l'incertitude.
        dec = np.clip(np.nan_to_num(mod["t"] - st.t_mid), -2, 2)
        neige, pluie, _ = st.neige_pluie(z, np.nan_to_num(mod["p"]), dec)
        sortie[nom] = (neige[m].sum(0), pluie[m].sum(0))
    return sortie


def confiance_jour(meteo: Meteo, j: int, ecart_cm: float, officiel: bool) -> int:
    c = CONFIANCE[j] - min(22.0, ecart_cm * 1.1) - (0 if officiel else 6 if j < 2 else 0)
    if meteo.age_h > 9:                       # plus d'une mise à jour manquée
        c -= min(25, (meteo.age_h - 9) * 1.5)
    if not meteo.couvert[j]:
        c = 5
    return int(np.clip(round(c), 5, 95))


def _ciel(neige, pluie, soleil_h, possible, neb) -> str:
    if neige >= 10:
        return "neige_forte"
    if neige >= 1:
        return "neige"
    if pluie >= 1:
        return "pluie"
    part = soleil_h / max(possible, 1)
    if part >= 0.75:
        return "soleil" if neb < 60 else "voile"
    if part >= 0.35:
        return "variable"
    return "couvert"


def ecarts_modeles(meteo: Meteo) -> dict[str, list[float]]:
    """Désaccord (cm) entre modèles, par station et par jour, au niveau milieu."""
    sortie = {}
    for ident, st in meteo.stations.items():
        z = np.array([st.z_mid])
        v = []
        for j in range(len(meteo.jours)):
            x = [float(n[0]) for n, _ in neige_par_modele(meteo, st, j, z).values()]
            v.append(max(x) - min(x) if len(x) > 1 else 6.0)    # un seul modèle : désaccord inconnu, on suppose 6 cm
        sortie[ident] = v
    return sortie


def json_meteo(meteo: Meteo, jours_bera: list[dict], ecarts: dict) -> dict:
    r1 = lambda a: [round(float(x), 1) + 0.0 for x in a]
    stations = {}
    for s in STATIONS:
        st = meteo.stations[s.id]
        ids, z = st.niveaux, st.z
        t, vent, raf = st.temperature(z), st.vent(z)[:, -1], st.rafales(z)[:, -1]
        iso0 = st.iso0()
        neige, pluie, _ = st.neige_pluie(z, st.precip_sim)
        zs = np.arange(600, 3600, 100.0)
        tzs = st.temperature(zs)
        tw = thermometre_mouille(tzs, st.humidite(zs, tzs))
        jours, cumuls = [], {nom: 0.0 for nom in MODELES}
        courbes = {nom: [] for nom in MODELES}
        for j, jour in enumerate(meteo.jours):
            m = meteo.masque_jour(j)
            mod = neige_par_modele(meteo, st, j, z)
            for nom in MODELES:
                if nom in mod and cumuls[nom] is not None:
                    cumuls[nom] += float(mod[nom][0][1])
                    courbes[nom].append(round(cumuls[nom], 1))
                else:
                    cumuls[nom] = None
                    courbes[nom].append(None)
            nc, pc = {}, {}
            for i, ident in enumerate(ids):
                v = [float(a[0][i]) for a in mod.values()] or [float(neige[m, i].sum())]
                lo, med, hi = min(v), float(np.median(v)), max(v)
                if len(v) == 1:               # un seul modèle : fourchette élargie, on ne prétend pas être précis
                    lo, hi = med * 0.5, med * 1.6
                nc[ident] = dict(min=round(lo), med=min(max(round(med), round(lo)), round(hi)), max=round(hi))
                pl = [float(a[1][i]) for a in mod.values()] or [float(pluie[m, i].sum())]
                pc[ident] = round(float(np.median(pl)), 1)
            k = np.flatnonzero(m)
            iv = k[np.argmax(vent[k])]
            p = st.precip_sim[k]
            limite = None
            if p.sum() >= 0.5:
                # altitude où la précipitation est à moitié neige, moyenne pondérée par l'intensité (même correction
                # de refroidissement par l'averse que dans neige_pluie)
                moitie = part_neige(tw[k] - 0.8 * np.clip(p, 0, 1)[:, None]) >= 0.5                      # (h, altitudes)
                alt = np.where(moitie.any(1), zs[np.argmax(moitie, axis=1)], 3600)
                limite = int(round(float((alt * p).sum() / p.sum()) / 50) * 50)
            jourh = k[(meteo.heure[k] >= 8) & (meteo.heure[k] <= 18)]
            sol = float((st.dni[k] > 120).sum())
            possible = float((st.hauteur_soleil[k] > 6).sum())     # 6° : le relief cache le soleil plus bas
            jours.append(dict(
                date=jour, neige_cm=nc, pluie_mm=pc,
                t_min={i: round(float(t[k, n].min())) for n, i in enumerate(ids)},
                t_max={i: round(float(t[k, n].max())) for n, i in enumerate(ids)},
                vent_kmh=round(float(vent[iv])), rafales_kmh=round(float(raf[k].max())), vent_dir=round(float(st.direction[iv])) % 360,
                iso0_min=int(round(iso0[k].min() / 50) * 50), iso0_max=int(round(iso0[k].max() / 50) * 50),
                limite_pluie_neige=limite, soleil_h=round(min(sol, possible)),
                ciel=_ciel(nc[ids[1]]["med"], pc[ids[1]], min(sol, possible), possible, float(st.nebulosite[jourh].mean())),
                confiance=confiance_jour(meteo, j, ecarts[s.id][j], jours_bera[j]["officiel"]),
            ))
        h = slice(meteo.i0, meteo.i0 + 72)
        stations[s.id] = dict(
            niveaux=[dict(id=i, alt=int(a), libelle={"bas": "Bas", "milieu": "Milieu", "haut": "Haut"}[i]) for i, a in zip(ids, z)],
            jours=jours,
            horaire=dict(
                temps=meteo.iso[h],
                t={i: r1(t[h, n]) for n, i in enumerate(ids)},
                neige_cm={i: r1(neige[h, n]) for n, i in enumerate(ids)},
                pluie_mm={i: r1(pluie[h, n]) for n, i in enumerate(ids)},
                vent_kmh=[round(float(x)) for x in vent[h]], rafales_kmh=[round(float(x)) for x in raf[h]],
                vent_dir=[round(float(x)) % 360 for x in st.direction[h]], nebulosite=[round(float(x)) for x in st.nebulosite[h]],
                iso0=[int(round(x / 10) * 10) for x in iso0[h]],
            ),
            modeles=[dict(nom=nom, cumul_cm=courbes[nom]) for nom in MODELES],
        )
    return dict(genere_le=meteo.maintenant.isoformat(timespec="seconds"), jours=meteo.jours, stations=stations)
