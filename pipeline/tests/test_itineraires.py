"""Contrôles du fichier d'accès publié, et du calcul sur des cas tordus."""
import json
import re

import numpy as np
import pytest

from powmax.config import MNT, STATION, STATIQUE

FICHIERS = [STATIQUE / n for n in ("acces.json", "faces.geojson", "remontees.geojson")]
pytestmark = pytest.mark.skipif(
    not MNT.exists() or not all(f.exists() for f in FICHIERS) or (STATIQUE / ".maquette-acces.json").exists(),
    reason="itinéraires pas encore construits")

TYPES = {"remontee", "piste", "traversee", "montee", "descente", "sortie"}


@pytest.fixture(scope="module")
def relief():
    from powmax.itineraires.terrain import Relief
    return Relief()


@pytest.fixture(scope="module")
def calcul(relief):
    from powmax.itineraires.calcul import Calcul
    from powmax.itineraires.reseau import Reseau
    return Calcul(relief, Reseau(relief))


@pytest.fixture(scope="module")
def acces():
    return json.loads((STATIQUE / "acces.json").read_text())


@pytest.fixture(scope="module")
def options(acces):
    return [(f"{i}/{o['id']}", o) for i, a in acces.items() for o in a["options"]]


def l93(coords):
    from powmax.itineraires.terrain import VERS_L93
    c = np.array(coords, float)
    return np.column_stack(VERS_L93(c[:, 0], c[:, 1]))


def test_fichier(acces, options):
    faces = {f["properties"]["id"] for f in json.loads((STATIQUE / "faces.geojson").read_text())["features"]}
    assert set(acces) == faces, "acces.json ne correspond plus aux faces : relancer powmax.itineraires"
    assert (STATIQUE / "acces.json").stat().st_size < 4e6
    assert options and all(len(a["options"]) <= 3 for a in acces.values())


def test_contrat(options):
    ids = {f["properties"]["id"] for f in json.loads((STATIQUE / "remontees.geojson").read_text())["features"]}
    for ou, o in options:
        assert o["origine"] in ("documente", "calcule"), ou
        assert set(o["remontees"]) <= ids, ou
        assert {s["type"] for s in o["segments"]} <= TYPES and sum(s["type"] == "descente" for s in o["segments"]) == 1, ou
        assert 3 <= len(o["etapes"]) <= 7, ou
        assert len(o["profil"]) <= 120 and o["profil"][-1][2] == len(o["segments"]) - 1, ou
        d = [p[0] for p in o["profil"]]
        assert d == sorted(d), ou
        assert o["distance_m"] > 0 and o["duree_min"] > 0 and o["denivele_ski_m"] > 0, ou
        assert 0 <= o["montee_a_pied_m"] <= (450 if o["engage"] else 280), ou


def test_acces_engages(acces):
    """Un accès engagé ne sert que faute de mieux : jamais à côté d'un accès habituel, et pour une minorité de faces."""
    engages = {i for i, a in acces.items() if any(o["engage"] for o in a["options"])}
    assert all(all(o["engage"] for o in acces[i]["options"]) for i in engages)
    assert len(engages) < .25 * len(acces), len(engages)


def test_mentions(options):
    from powmax.valider import MOTS_INTERDITS
    for ou, o in options:
        if o["origine"] == "calcule":
            assert "Tracé calculé, non vérifié sur le terrain." in o["avertissements"], ou
        for t in [o["titre"], *o["etapes"], *o["avertissements"]]:
            assert not MOTS_INTERDITS.search(t), f"{ou} : {t}"
        for t in o["etapes"]:
            assert t[0].isupper() and t.endswith(".") and not re.search(r"None|nan|  |,,|jusqu'(?!à|au)", t), f"{ou} : {t}"


def test_pentes_interdites(options, relief):
    """Hors de la face : jamais plus de 45°, pente annoncée honnête, avertissement au-delà de 30°."""
    for ou, o in options:
        for s in o["segments"]:
            if s["type"] in ("traversee", "montee", "sortie"):
                p = relief.pentes_le_long(l93(s["coords"]))
                assert p.max() <= 46, f"{ou} : {p.max():.0f}° dans « {s['type']} »"
        app = [s for s in o["segments"] if s["type"] in ("traversee", "montee")]
        vu = max((s["pente_max"] for s in app), default=0)
        assert vu <= o["pente_max_approche"] + .1, ou
        if o["pente_max_approche"] >= 32:
            assert any("pente raide" in a for a in o["avertissements"]), ou


def test_pente_de_descente_honnete(options, relief):
    """La pente annoncée est bien celle de la ligne tracée : c'est elle qui fait signaler un trajet selon le risque du jour."""
    from powmax.itineraires.calcul import pente_tenue
    for ou, o in options:
        ligne = next(s for s in o["segments"] if s["type"] == "descente")
        vraie = pente_tenue(relief, l93(ligne["coords"]))
        assert vraie <= o["pente_max_descente"] + .5, f"{ou} : {vraie:.0f}° annoncés {o['pente_max_descente']}°"


def test_ligne_evite_les_poches_raides(acces):
    """Une face douce peut cacher une poche raide : la ligne de descente doit la contourner."""
    faces = {f["properties"]["id"]: f["properties"] for f in json.loads((STATIQUE / "faces.geojson").read_text())["features"]}
    douces = [i for i, f in faces.items() if f["pente_p90"] < 35 and acces.get(i, {}).get("options")]
    raides = [i for i in douces if min(o["pente_max_descente"] for o in acces[i]["options"]) >= 35]
    assert len(raides) <= .1 * len(douces), raides


def test_zones_interdites(options, relief):
    for ou, o in options:
        for s in o["segments"]:
            if s["type"] in ("traversee", "montee"):
                xy = l93(s["coords"])
                r, c = relief.rc(xy[:, 0], xy[:, 1])
                assert relief.reserve[r, c].mean() < .5, f"{ou} : approche dans une réserve"


def test_jamais_hors_piste_en_zone_interdite(options, acces, relief):
    """Réserve de Tuéda : le ski y est interdit hors des pistes. Ni approche, ni descente, ni retour."""
    faces = {f["properties"]["id"]: f["properties"] for f in json.loads((STATIQUE / "faces.geojson").read_text())["features"]}
    assert not [i for i, a in acces.items() if a["options"] and faces[i]["interdite"]]
    for ou, o in options:
        for s in o["segments"]:
            if s["type"] not in ("remontee", "piste"):
                xy = l93(s["coords"])
                r, c = relief.rc(xy[:, 0], xy[:, 1])
                assert relief.interdit[r, c].mean() < .05, f"{ou} : {s['type']} en zone interdite"


def test_faces_qui_dominent_le_trajet(options, acces):
    for ou, o in options:
        ident = ou.split("/")[0]
        assert all(x["face"] in acces and x["face"] != ident and x["m"] >= 50 for x in o["domine_par"]), ou
    domines = sum(bool(o["domine_par"]) for _, o in options)
    assert 0 < domines < .5 * len(options), domines


def test_une_coulee_va_loin_sur_le_raide_et_s_arrete_sur_le_plat():
    """Pente à 38° sur 400 m, puis replat à 5° : l'avalanche atteint le pied, déborde sur le replat, et s'arrête."""
    from powmax.itineraires.exposition import coulee
    from powmax.itineraires.terrain import PAS
    lignes = np.arange(120)
    raide, plat = np.tan(np.radians(38)) * PAS, np.tan(np.radians(5)) * PAS
    z = np.where(lignes < 40, -lignes * raide, -40 * raide - (lignes - 40) * plat)[:, None] + 3000 + np.zeros((120, 15))
    depart = np.zeros_like(z, bool)
    depart[2:20, 7] = True
    touchees = coulee(z, depart)
    bas = max(r for r, _ in touchees)
    assert 42 < bas < 110, bas                                # 400 m plus bas, elle déborde mais ne traverse pas la carte
    assert min(r for r, _ in touchees) == 2                   # elle ne remonte jamais
    assert coulee(z, np.zeros_like(depart)) == set()


def test_sens_des_pistes(options):
    for ou, o in options:
        for s in o["segments"]:
            z = [c[2] for c in s["coords"]]
            if s["type"] == "piste":
                assert z[-1] <= z[0] + 18, f"{ou} : on remonte la piste {s['nom']} ({z[0]} → {z[-1]})"
            if s["type"] == "remontee":
                assert z[-1] > z[0], f"{ou} : on descend en remontée {s['nom']}"
            if s["type"] == "descente":
                assert z[-1] < z[0] - 50, ou


def test_continuite(options):
    for ou, o in options:
        st = [l93(s["coords"]) for s in o["segments"]]
        for k, (a, b) in enumerate(zip(st[:-1], st[1:])):
            e = np.hypot(*(b[0] - a[-1]))
            t = (o["segments"][k]["type"], o["segments"][k + 1]["type"])
            assert e <= (160 if "remontee" in t else 60), f"{ou} : trou de {e:.0f} m entre {t}"


def test_altitudes(options, relief):
    for ou, o in options[::5]:
        for s in o["segments"]:
            xy = l93(s["coords"])
            ecart = np.abs(relief.alt(xy[:, 0], xy[:, 1]) - [c[2] for c in s["coords"]])
            assert ecart.max() < 3, ou


def test_reseau_connexe(calcul):
    """Depuis chaque station on atteint presque tout le domaine (Orelle et Brides, en vallée, sont à part)."""
    N = calcul.N
    for s in STATION:
        d, _ = N.depuis(s)
        perdues = [v.nom for v in N.remontee.values() if v.z[-1] > 2350 and not np.isfinite(d[v.noeuds[1]])]
        assert not perdues, f"{s} n'atteint pas {perdues}"


def carre(lon, lat, cote=.004, **p):
    q = [[lon, lat], [lon + cote, lat], [lon + cote, lat + cote], [lon, lat + cote], [lon, lat]]
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [q]},
            "properties": {"id": "essai", "nom": "Essai", "station": "meribel", "orientation": "N"} | p}


@pytest.mark.parametrize("lon,lat", [(6.632, 45.335), (6.70, 45.25), (6.45, 45.46), (6.0, 44.0)])
def test_face_impossible(calcul, lon, lat):
    """Cœur du parc, vallée voisine, hors de la carte : rien à proposer, et pas d'exception."""
    assert calcul.face(carre(lon, lat)) == []
