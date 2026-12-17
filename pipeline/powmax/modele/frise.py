"""La frise : neige tombée et qualité de la neige, jour par jour, de J−15 à J+15.

- Avant aujourd'hui : le passé, rejoué par le modèle de neige avec la météo constatée et les hauteurs S2M de chaque jour.
- D'aujourd'hui à J+6 : les chiffres du reste du site, repris tels quels (meteo.json et conditions.json).
- La neige du jour est aussi notée au moment où elle tombe (modele/chute.py) : froide et légère, lourde, ventée…
- Ensuite : personne ne sait. On prolonge la météo avec chacun des scénarios des modèles mondiaux, on rejoue la neige
  pour chacun : leur moyenne donne la valeur centrale, leur écart la fourchette. C'est une tendance, et le site le dit.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

from ..config import HEURES_CRENEAUX, JOURS_FRISE, PARIS, STATIONS
from . import chute, qualite
from .calcul import NH, colonnes_faces, noter_faces, surface
from .entrees import Entrees
from .manteau import Hauteur
from .meteo import GRADIENT, Meteo, couvre

AGE_MAX = dt.timedelta(hours=36)     # au-delà, les modèles mondiaux en cache ne valent plus rien
SCENARIOS_MIN = 2                    # en dessous, aucun écart à montrer : la frise s'arrête
NOMBREUX = 10                        # scénarios ; en dessous, ils ne disent pas tout ce qui est possible :
POIDS_VOISIN = 0.5                   # une chute se trompe souvent d'un jour, la fourchette regarde la veille et le lendemain
FOURCHETTE = (0.1, 0.9)              # huit scénarios sur dix
VRAIE_CHUTE = 10                     # cm dans la journée
MEILLEURES = 0.2                     # « les meilleures faces » : le cinquième de la surface le mieux noté
POUDRE = (qualite.POUDREUSE, qualite.FRAICHE)
TIERS = 3                            # la neige du jour en trois : 0–8 h, 8–16 h, 16–24 h


# ───────────────────────────── outils ─────────────────────────────

def arrondi(x) -> int:
    """Arrondi de l'interface (0,5 monte) : le même chiffre partout."""
    return int(np.floor(float(x) + 0.5))


def quantile(valeurs, poids, p: float) -> float:
    """Quantile pondéré."""
    v, w = np.asarray(valeurs, float), np.asarray(poids, float)
    o = np.argsort(v)
    v, w = v[o], w[o]
    return float(np.interp(p, (np.cumsum(w) - w / 2) / w.sum(), v))


def plus(jour: str, n: int) -> str:
    return (dt.date.fromisoformat(jour) + dt.timedelta(n)).isoformat()


def prolonger(brut: dict, longue: dict, scenario: str) -> dict | None:
    """La météo du site, suivie de celle d'un scénario lointain. None si les deux ne se rejoignent pas."""
    fin = dt.datetime.fromisoformat(brut["temps"][-1][:16])
    couverts = set(longue["jours"].get(scenario, ()))
    suite, attendu = [], fin + dt.timedelta(hours=1)
    for i, t in enumerate(longue["temps"]):
        t = dt.datetime.fromisoformat(t[:16])
        if t < attendu:
            continue
        if t > attendu or t.date().isoformat() not in couverts:
            break
        suite.append(i)
        attendu += dt.timedelta(hours=1)
    loin = {p["station"]: p for p in longue["points"]}       # station nulle : un seul point pour tout le domaine
    loin = [loin.get(p["station"], loin.get(None)) for p in brut["points"]]
    if not suite or any(q is None or scenario not in q["modeles"] for q in loin):
        return None
    points = []
    for p, q in zip(brut["points"], loin):
        serie = {}
        for cle, avant in p["serie"].items():
            prevu = q["modeles"][scenario].get(cle)
            apres = [prevu[i] if prevu else None for i in suite]
            if cle == "t":          # Open-Meteo change d'altitude avec ce même gradient fixe
                apres = [None if x is None else x + GRADIENT * (q["alt"] - p["alt"]) for x in apres]
            if cle == "precip_mm":  # une heure inconnue ne recopie pas l'averse d'avant
                apres = [x or 0.0 for x in apres]
            serie[cle] = list(avant) + apres
        points.append({**p, "serie": serie})
    return {**brut, "temps": list(brut["temps"]) + [longue["temps"][i] for i in suite], "points": points}


# ───────────────────────────── moyennes ─────────────────────────────

class Domaine:
    """Les faces de chaque station, et leurs moyennes au prorata de la surface : celles de la carte (moyennesStations)."""

    def __init__(self, faces: list[dict]):
        self.faces = faces
        self.ha = np.array([float(f.get("surface_ha") or 0) for f in faces])
        self.de = {s.id: np.array([f["station"] == s.id and not f.get("interdite") for f in faces]) for s in STATIONS}

    def bilan(self, station: str, q: np.ndarray, t: np.ndarray) -> dict | None:
        """q, t : notes et types d'une journée, (créneaux, faces)."""
        k = self.de[station]
        ha = self.ha[k]
        if ha.sum() <= 0:
            return None
        note = q[:, k].mean(0)
        ordre = np.argsort(-note)
        avant = np.cumsum(ha[ordre]) - ha[ordre]
        tete = np.clip(MEILLEURES * ha.sum() - avant, 0, ha[ordre])
        votes = np.array([((t[:, k] == n) * ha).sum() for n in range(len(qualite.TYPES))]) / (len(t) * ha.sum())
        return dict(q=float((note * ha).sum() / ha.sum()), mieux=float((note[ordre] * tete).sum() / tete.sum()),
                    poudre=float(100 * votes[list(POUDRE)].sum()), votes=votes)


def _neige_par_jour(meteo: Meteo, station: str) -> dict[str, np.ndarray]:
    """Neige tombée chaque jour aux trois altitudes (cm)."""
    st = meteo.stations[station]
    neige = st.neige_pluie(st.z, st.precip_sim)[0]
    return {j: neige[meteo.date == j].sum(0) for j in sorted(set(meteo.date))}


def _neige_par_tiers(meteo: Meteo, station: str) -> dict[str, np.ndarray]:
    """Neige tombée chaque jour, par tiers de journée (TIERS, altitudes), en cm, heure de Paris."""
    st = meteo.stations[station]
    neige = st.neige_pluie(st.z, st.precip_sim)[0]
    tiers = meteo.heure // (24 // TIERS)
    return {j: np.array([neige[(meteo.date == j) & (tiers == t)].sum(0) for t in range(TIERS)])
            for j in sorted(set(meteo.date))}


def _tiers_par_modele(meteo: Meteo, station: str) -> dict[str, np.ndarray]:
    """Jours détaillés : neige de chaque modèle par tiers de journée (modèles, TIERS, altitudes), comme la fourchette
    du jour dans meteo.json (modele/previsions.py, neige_par_modele)."""
    st = meteo.stations[station]
    tiers = meteo.heure // (24 // TIERS)
    sortie: dict[str, list] = {}
    for mod in st.modeles.values():
        dec = np.clip(np.nan_to_num(mod["t"] - st.t_mid), -2, 2)
        neige = st.neige_pluie(st.z, np.nan_to_num(mod["p"]), dec)[0]
        for j in meteo.jours:
            m = meteo.date == j
            if couvre(mod["p"][m]):
                sortie.setdefault(j, []).append([neige[m & (tiers == t)].sum(0) for t in range(TIERS)])
    return {j: np.array(v) for j, v in sortie.items()}


def tiers_fourchette(meds: list[int] | None, vus: np.ndarray | None, seul_ecart: bool = True) -> list[dict] | None:
    """Chaque tiers : sa part du total affiché (med), et jusqu'où il peut aller d'après les modèles ou les scénarios
    `vus` (n, TIERS). Un seul modèle : la même fourchette élargie que pour le jour. Pas de `vus` : le passé, sans écart."""
    if meds is None:
        return None
    if vus is None or len(vus) == 0:
        return [dict(min=m, med=m, max=m) for m in meds]
    if len(vus) == 1 and seul_ecart:
        bas, haut = [m * 0.5 for m in meds], [m * 1.6 for m in meds]
    elif len(vus) == 1:
        bas = haut = list(vus[0])
    else:
        poids = [1.0] * len(vus)
        bas = [quantile(vus[:, t], poids, FOURCHETTE[0]) for t in range(TIERS)] if len(vus) >= NOMBREUX else list(vus.min(0))
        haut = [quantile(vus[:, t], poids, FOURCHETTE[1]) for t in range(TIERS)] if len(vus) >= NOMBREUX else list(vus.max(0))
    return [dict(min=min(arrondi(b), m), med=m, max=max(arrondi(h), m)) for m, b, h in zip(meds, bas, haut)]


def repartir(total: int, parts) -> list[int] | None:
    """Le total affiché du jour, réparti entre les tiers au prorata du modèle, en entiers qui le refont exactement
    (plus forts restes). None si le modèle ne voit rien tomber là où le total dit le contraire."""
    p = np.clip(np.nan_to_num(np.asarray(parts, float)), 0, None)
    if total <= 0:
        return [0] * TIERS
    if p.sum() <= 0:
        return None
    x = total * p / p.sum()
    n = np.floor(x).astype(int)
    for k in np.argsort(-(x - n), kind="stable")[: total - int(n.sum())]:
        n[k] += 1
    return [int(v) for v in n]


def _temperatures(meteo: Meteo, station: str) -> dict[str, list[tuple[float, float]]]:
    """Température la plus basse et la plus haute de chaque jour aux trois altitudes (°C), comme meteo.json."""
    st = meteo.stations[station]
    t = st.temperature(st.z)
    return {j: [(float(t[m, k].min()), float(t[m, k].max())) for k in range(len(st.z))]
            for j in sorted(set(meteo.date)) if (m := meteo.date == j).any()}


def _mesures(poste: dict | None) -> dict[str, dict]:
    """Neige fraîche mesurée le matin par la station, par jour."""
    sortie = {}
    for m in (poste or {}).get("mesures") or []:
        if m.get("fraiche_cm") is None:
            continue
        d = dt.datetime.fromisoformat(m["date"].replace("Z", "+00:00"))
        sortie[(d if d.tzinfo is None else d.astimezone(PARIS)).date().isoformat()] = {"alt": int(poste["alt"]), "cm": arrondi(m["fraiche_cm"])}
    return sortie


# ───────────────────────────── calcul ─────────────────────────────

def _notes(meteo: Meteo, hauteur: Hauteur, faces: list[dict], jours: list[str]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """{jour: (notes, types)} de toutes les faces, rejoués par le modèle de neige."""
    instants = [meteo.index[(j, h)] for j in jours for h in HEURES_CRENEAUX]
    v = surface(meteo, colonnes_faces(faces), hauteur, instants, np.repeat([f["part_piste"] for f in faces], 3))
    q, t, _ = noter_faces(v, len(faces))
    return {j: (q[i * NH:(i + 1) * NH], t[i * NH:(i + 1) * NH]) for i, j in enumerate(jours)}


def _scenarios(e: Entrees, hauteur: Hauteur, apres: str, jusqua: str) -> dict[str, dict]:
    """{scénario: {"neige": {station: {jour: [bas, milieu, haut]}}, "notes": {jour: (notes, types)}}} après `apres`."""
    longue = e.longue
    if not longue:
        return {}
    try:
        if e.maintenant - dt.datetime.fromisoformat(longue["recupere_le"]) > AGE_MAX:
            return {}
    except (KeyError, ValueError, TypeError):
        return {}
    sortie = {}
    for nom in longue["jours"]:
        brut = prolonger(e.meteo, longue, nom)
        if brut is None:
            continue
        m = Meteo(brut, e.maintenant)
        couverts = set(longue["jours"][nom])
        jours = [j for j in sorted(set(m.date)) if apres < j <= jusqua and j in couverts and (j, HEURES_CRENEAUX[-1]) in m.index]
        if jours:
            sortie[nom] = {"neige": {s.id: _neige_par_jour(m, s.id) for s in STATIONS}, "notes": _notes(m, hauteur, e.faces, jours),
                           "tiers": {s.id: _neige_par_tiers(m, s.id) for s in STATIONS},
                           "chute": {s.id: chute.par_jour(m, s.id) for s in STATIONS},
                           "temp": {s.id: _temperatures(m, s.id) for s in STATIONS}}
    return sortie


def fourchette(valeurs, poids, milieu: float) -> dict[str, int]:
    """Huit scénarios sur dix, de part et d'autre de leur moyenne."""
    bas, haut = (quantile(valeurs, poids, p) for p in FOURCHETTE)
    return {"min": arrondi(min(bas, milieu)), "med": arrondi(milieu), "max": arrondi(max(haut, milieu))}


def _neige_lointaine(scen: dict, station: str, jour: str, niveau: int) -> tuple[dict[str, int], int]:
    """(neige attendue et sa fourchette, part des scénarios qui voient une vraie chute, en %)."""
    cm = lambda j: [float(s["neige"][station][j][niveau]) for s in scen.values() if j in s["notes"]]
    centre = cm(jour)
    v, w = list(centre), [1.0] * len(centre)
    if len(scen) < NOMBREUX:
        for j in (plus(jour, -1), plus(jour, 1)):
            v += cm(j)
            w += [POIDS_VOISIN] * (len(v) - len(w))
    return fourchette(v, w, float(np.mean(centre))), arrondi(100 * np.mean(np.array(centre) >= VRAIE_CHUTE))


def en_tombant(vus: list[dict | None]) -> dict | None:
    """La neige qui tombe, d'après un ou plusieurs scénarios : chacun compte au prorata de ce qu'il voit tomber."""
    vus = [x for x in vus if x and x["cm"] >= chute.CM_MIN / 2]
    if not vus:
        return None
    w = [x["cm"] for x in vus]
    moy = {c: float(np.average([x[c] for x in vus], weights=w)) for c in ("q", "t", "vent", "pluie")}
    q = fourchette([x["q"] for x in vus], w, moy["q"])
    pluie = arrondi(100 * moy["pluie"])
    return dict(q=q["med"], q_min=q["min"], q_max=q["max"], genre=chute.genre(moy["t"], moy["vent"], pluie),
                t=arrondi(moy["t"]), vent=arrondi(moy["vent"]), pluie=pluie)


def construire(e: Entrees, sorties: dict[str, dict]) -> dict:
    """`sorties` : les fichiers du jour, pour reprendre leurs chiffres d'aujourd'hui à J+6."""
    meteo = Meteo(e.meteo, e.maintenant)
    hauteur = Hauteur(e.s2m, e.postes, meteo)
    cond, met = sorties["conditions"], sorties["meteo"]
    aujourdhui, fin_detail = met["jours"][0], met["jours"][-1]
    debut, fin = plus(aujourdhui, -JOURS_FRISE), plus(aujourdhui, JOURS_FRISE)
    domaine = Domaine(e.faces)

    # — le passé —
    connus = [j for j in sorted(set(meteo.date)) if j < aujourdhui and all((j, h) in meteo.index for h in HEURES_CRENEAUX)]
    passes = [j for j in connus if j >= debut]
    notes = _notes(meteo, hauteur, e.faces, passes) if passes else {}
    # — les sept jours du site —
    if cond.get("faces"):
        rang = {nom: n for n, nom in enumerate(qualite.TYPES)}
        q = np.array([cond["faces"][f["id"]]["q"] for f in e.faces]).T
        t = np.array([[rang[x] for x in cond["faces"][f["id"]]["n"]] for f in e.faces]).T
        notes |= {j: (q[i * NH:(i + 1) * NH], t[i * NH:(i + 1) * NH]) for i, j in enumerate(cond["jours"])}
    # — la tendance —
    scen = _scenarios(e, hauteur, fin_detail, fin)
    loin = []
    while (j := plus(fin_detail, len(loin) + 1)) <= fin and sum(j in s["notes"] for s in scen.values()) >= SCENARIOS_MIN:
        loin.append(j)

    jours = passes + met["jours"] + loin
    stations = {}
    for s in STATIONS:
        niveaux = met["stations"][s.id]["niveaux"]
        ids = [n["id"] for n in niveaux]
        tombee = _neige_par_jour(meteo, s.id)
        tiers_modele = _neige_par_tiers(meteo, s.id)
        tiers_modeles = _tiers_par_modele(meteo, s.id)
        prevue = {x["date"]: x["neige_cm"] for x in met["stations"][s.id]["jours"]}
        mesures = _mesures(e.postes.get(s.id))
        flocons = chute.par_jour(meteo, s.id)
        temp = _temperatures(meteo, s.id)
        prevue_t = {x["date"]: {i: {"min": x["t_min"][i], "max": x["t_max"][i]} for i in ids} for x in met["stations"][s.id]["jours"]}
        neige: dict[str, dict] = {}
        chutes: dict[str, dict] = {}
        for j in connus + met["jours"] + loin:
            if j in prevue:
                neige[j] = {i: dict(prevue[j][i]) for i in ids}
            elif j < aujourdhui:
                neige[j] = {i: dict.fromkeys(("min", "med", "max"), arrondi(tombee[j][k])) for k, i in enumerate(ids)}
            else:
                vues = {i: _neige_lointaine(scen, s.id, j, k) for k, i in enumerate(ids)}
                neige[j], chutes[j] = {i: x[0] for i, x in vues.items()}, {i: x[1] for i, x in vues.items()}
        lignes = []
        for j in jours:
            if j in loin:
                bilans = [domaine.bilan(s.id, *x["notes"][j]) for x in scen.values() if j in x["notes"]]
            else:
                bilans = [domaine.bilan(s.id, *notes[j])] if j in notes else []
            bilans = [b for b in bilans if b]
            moyenne = lambda cle: arrondi(np.mean([b[cle] for b in bilans])) if bilans else None
            q = [b["q"] for b in bilans]
            q = fourchette(q, [1.0] * len(q), float(np.mean(q))) if q else dict.fromkeys(("min", "med", "max"))
            tombe = {}
            for k, i in enumerate(ids):
                vus = [x["chute"][s.id].get(j, [None] * len(ids))[k] for x in scen.values() if j in x["notes"]] if j in loin else [flocons.get(j, [None] * len(ids))[k]]
                tombe[i] = en_tombant(vus) if neige[j][i]["med"] >= chute.CM_MIN else None
            if j in loin:
                vus = np.array([x["tiers"][s.id][j] for x in scen.values() if j in x["notes"]])
                parts = vus.mean(0) if len(vus) else None
            else:
                vus = tiers_modeles.get(j) if j in prevue else None
                parts = tiers_modele.get(j)
            tiers = {i: tiers_fourchette(repartir(neige[j][i]["med"], parts[:, k]) if parts is not None else None,
                                         vus[:, :, k] if vus is not None else None, seul_ecart=j not in loin)
                     for k, i in enumerate(ids)}
            if j in prevue_t:
                thermo = prevue_t[j]
            else:
                vus = [x["temp"][s.id][j] for x in scen.values() if j in x["notes"]] if j in loin else [temp[j]] if j in temp else []
                thermo = {i: {"min": arrondi(np.mean([v[k][0] for v in vus])), "max": arrondi(np.mean([v[k][1] for v in vus]))}
                          for k, i in enumerate(ids)} if vus else None
            lignes.append(dict(
                date=j, neige_cm=neige[j], tiers_cm=tiers, chute=chutes.get(j), en_tombant=tombe, t=thermo,
                cumul7_cm={i: sum(neige[plus(j, -d)][i]["med"] for d in range(7) if plus(j, -d) in neige) for i in ids},
                q=q["med"], q_min=q["min"], q_max=q["max"], mieux=moyenne("mieux"), poudre=moyenne("poudre"),
                type=qualite.TYPES[int(np.sum([b["votes"] for b in bilans], 0).argmax())] if bilans else None,
                mesure=mesures.get(j) if j <= aujourdhui else None,
            ))
        # ce que chaque scénario voit tomber les jours lointains ; là où il s'arrête, la valeur centrale
        vus = [{j: {i: float(x["neige"][s.id][j][k]) if j in x["notes"] else neige[j][i]["med"] for k, i in enumerate(ids)} for j in loin} for x in scen.values()]
        stations[s.id] = dict(niveaux=niveaux, jours=lignes, semaines=semaines(lignes, ids, aujourdhui, vus))
    utiles = [n for n, s in scen.items() if any(j in s["notes"] for j in loin)]
    return dict(genere_le=met["genere_le"], aujourdhui=aujourdhui, detail_jusqu_au=fin_detail,
                scenarios=list(dict.fromkeys(n.split("/")[0] for n in utiles)), n_scenarios=len(utiles), stations=stations)


def semaines(lignes: list[dict], ids: list[str], aujourdhui: str, vus: list[dict]) -> list[dict]:
    """Du lundi au dimanche. Le total est la somme des jours affichés. Sa fourchette : huit scénarios sur dix, chacun
    additionné sur tous les jours lointains de la semaine, car il se trompe souvent du même côté plusieurs jours de
    suite ; sur les jours proches, les écarts se combinent sans s'ajouter."""
    groupes: dict[tuple, list[dict]] = {}
    for l in lignes:
        groupes.setdefault(dt.date.fromisoformat(l["date"]).isocalendar()[:2], []).append(l)
    sortie = []
    for g in groupes.values():
        neige = {}
        for i in ids:
            v = [x["neige_cm"][i] for x in g]
            total = sum(x["med"] for x in v)
            proche = [x["neige_cm"][i] for x in g if not vus or x["date"] not in vus[0]]
            loin = [x["date"] for x in g if vus and x["date"] in vus[0]]
            sommes = [sum(m[j][i] for j in loin) for m in vus] or [0.0]
            bas, haut = (quantile(sommes, [1.0] * len(sommes), p) for p in FOURCHETTE)
            centre = sum(x["neige_cm"][i]["med"] for x in g if x["date"] in loin)
            moins = np.sqrt(sum((x["med"] - x["min"]) ** 2 for x in proche) + max(centre - bas, 0) ** 2)
            encore = np.sqrt(sum((x["max"] - x["med"]) ** 2 for x in proche) + max(haut - centre, 0) ** 2)
            neige[i] = {"tombe": sum(x["neige_cm"][i]["med"] for x in g if x["date"] < aujourdhui),
                        "min": arrondi(max(total - moins, 0)), "med": total, "max": arrondi(total + encore)}
        q = [x["q"] for x in g if x["q"] is not None]
        sortie.append(dict(du=g[0]["date"], au=g[-1]["date"], neige_cm=neige, q=arrondi(np.mean(q)) if q else None))
    return sortie
