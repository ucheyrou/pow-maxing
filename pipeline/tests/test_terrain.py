"""Contrôle des fichiers statiques produits par `python -m powmax.terrain`."""
import json
import re

import numpy as np
import pytest
import shapely
from PIL import Image
from shapely.geometry import Point, shape

from powmax.config import DONNEES, EMPRISE, ORIENTATIONS, STATIONS, STATIQUE
from powmax.terrain.commun import en_l93, lire_entites
from powmax.terrain.zones import SECTEURS_PERMIS

IDS = [s.id for s in STATIONS]
CLES = {"id", "nom", "station", "secteur", "orientation", "orientation_deg", "alt_min", "alt_max", "alt_moy", "denivele", "pente_moy",
        "pente_p90", "pente_max", "surface_ha", "centre", "entree", "sortie", "glacier", "zone_protegee", "part_piste", "pistes",
        "piege_terrain", "horizon", "c2c", "interdite"}
pytestmark = pytest.mark.skipif(not (STATIQUE / "faces.geojson").exists() or (STATIQUE / ".maquette-faces.geojson").exists(),
                                reason="lancer d'abord python -m powmax.terrain")


def lire(nom):
    return json.loads((STATIQUE / nom).read_text())


@pytest.fixture(scope="module")
def faces():
    return lire("faces.geojson")["features"]


@pytest.fixture(scope="module")
def polys(faces):
    return [shapely.transform(shape(f["geometry"]), en_l93) for f in faces]


def test_nombre_et_repartition(faces):
    assert 120 <= len(faces) <= 200
    for s in IDS:
        assert sum(f["properties"]["station"] == s for f in faces) >= (8 if s == "orelle" else 15), s
    douces = sum(f["properties"]["pente_p90"] < 34 for f in faces)
    assert douces >= 0.25 * len(faces), "pas assez de faces praticables quand le danger est marqué"


def test_ids_et_noms(faces):
    for cle in ("id", "nom"):
        v = [f["properties"][cle] for f in faces]
        assert len(set(v)) == len(v)
    for f in faces:
        p = f["properties"]
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", p["id"]) and p["id"].startswith(p["station"])
        # fautes de français typiques d'un nom assemblé par programme
        assert not re.search(r"\bde le\b|\bde les\b|\bdu la\b|\bde (Aig|Arê|Épa|Anc)|\bd'Ancien|\(\d\)", p["nom"]), p["nom"]


def test_contrat_et_plages(faces):
    pistes = {f["properties"]["id"] for f in lire("pistes.geojson")["features"]}
    for f in faces:
        p = f["properties"]
        assert set(p) == CLES
        assert p["orientation"] == ORIENTATIONS[int(((p["orientation_deg"] % 360 + 22.5) % 360) // 45)] or (p["orientation_deg"] % 45) in (22, 23)
        assert 1600 <= p["alt_min"] < p["alt_moy"] < p["alt_max"] < 3700
        assert p["denivele"] == p["alt_max"] - p["alt_min"] >= 150
        assert 5 <= p["surface_ha"] <= 80
        assert 18 < p["pente_moy"] <= p["pente_p90"] <= p["pente_max"] < 85
        assert len(p["horizon"]) == 36 and all(0 <= h < 75 for h in p["horizon"])
        assert 0 <= p["part_piste"] <= 1 and 0 <= p["piege_terrain"] <= 1
        assert p["entree"][2] > p["sortie"][2] + 60
        assert set(p["pistes"]) <= pistes and len(p["c2c"]) <= 3


def test_geometrie(faces, polys):
    for f, g in zip(faces, polys):
        assert g.geom_type == "Polygon" and g.is_valid and not g.interiors, f["properties"]["nom"]
        assert len(g.exterior.coords) <= 81, f["properties"]["nom"]
        for cle in ("entree", "sortie", "centre"):
            xy = en_l93(np.array([f["properties"][cle][:2]]))[0]
            assert g.distance(Point(xy)) < 30


def test_sans_chevauchement(polys):
    arbre = shapely.STRtree(polys)
    for i, g in enumerate(polys):
        for j in arbre.query(g):
            if j != i:
                assert g.intersection(polys[j]).area < 0.01 * min(g.area, polys[j].area)


def test_zones_interdites(faces, polys):
    """Toute face à plus d'un cinquième dans la réserve de Tuéda est marquée interdite, sauf Bois Marin, et aucune autre."""
    zones = [shapely.transform(shape(f["geometry"]), en_l93).buffer(0) for f in lire("zones.geojson")["features"]]
    assert zones and all(f["properties"]["source"].startswith("https://") for f in lire("zones.geojson")["features"])
    for f, g in zip(faces, polys):
        part = max(g.intersection(z).area for z in zones) / g.area
        if abs(part - .2) > .02:                    # le contour publié est simplifié de quelques mètres
            attendue = part > .2 and f["properties"]["secteur"] not in SECTEURS_PERMIS
            assert bool(f["properties"]["interdite"]) == attendue, f"{f['properties']['nom']} : {part:.0%}"


@pytest.mark.skipif(not (DONNEES / "osm" / "ign_foret.json").exists(), reason="lancer d'abord outils/foret.py")
def test_hors_foret(faces, polys):
    natures = lire_entites("ign_foret.json")
    dense = [shapely.transform(shapely.force_2d(shape(f["geometry"])), en_l93) for f in natures
             if f["geometry"] and f["properties"]["nature"].startswith(("Forêt fermée", "Bois"))]
    dense = [g if g.is_valid else g.buffer(0) for g in dense]
    arbre = shapely.STRtree(dense)
    for f, g in zip(faces, polys):
        couvert = sum(g.intersection(dense[j]).area for j in arbre.query(g))
        assert couvert <= 0.15 * g.area, f"{f['properties']['nom']} : {couvert / g.area:.0%} de forêt fermée"


def test_lignes():
    x0, y0, x1, y1 = EMPRISE
    for nom, mini in (("remontees.geojson", 120), ("pistes.geojson", 500)):
        fs = lire(nom)["features"]
        assert len(fs) >= mini and len({f["properties"]["id"] for f in fs}) == len(fs)
        for f in fs:
            p = f["properties"]
            assert len(p["id"]) == 10 and p["station"] in IDS and p["alt_haut"] >= p["alt_bas"]
            lon, lat = f["geometry"]["coordinates"][0]
            assert x0 < lon < x1 and y0 < lat < y1


def test_reperes():
    fs = lire("reperes.geojson")["features"]
    assert 60 <= len(fs) <= 120
    noms = {f["properties"]["nom"] for f in fs}
    assert {"Saulire", "Cime Caron", "Aiguille de Péclet", "Courchevel", "Orelle"} <= noms
    assert all(f["properties"]["rang"] in (1, 2, 3) for f in fs)


def test_raster():
    t = lire("terrain.json")
    assert t["stations"] == IDS and len(t["coins"]) == 4
    a, b = (np.asarray(Image.open(STATIQUE / f"terrain_{k}.png")) for k in "ab")
    assert a.shape == b.shape == (t["hauteur"], t["largeur"], 4)
    assert (a[..., 3] == 255).all() and (b[..., 3] == 255).all()
    assert set(np.unique(b[..., 0])) == {0, 1, 2, 3, 4, 255} and set(np.unique(b[..., 1])) == {0, 255}


def test_grammaire():
    from powmax.terrain.noms import de
    attendus = {"la Saulire": "de la Saulire", "Mont Vallon": "du Mont Vallon", "Aiguille du Fruit": "de l'Aiguille du Fruit",
                "Tougnète": "de Tougnète", "Roc des 3 Marches": "du Roc des 3 Marches", "Creux Noirs": "des Creux Noirs", "Cime Caron": "de la Cime Caron"}
    for nom, forme in attendus.items():
        assert de(nom) == forme


def test_forets_pour_hiver_simule():
    """Le contour des forêts du fond « Hiver simulé » se relit tel qu'il a été écrit, à la précision près."""
    from powmax.terrain.forets import PAS, construire
    carre = [[6.50, 45.30], [6.51, 45.30], [6.51, 45.31], [6.50, 45.31], [6.50, 45.30]]
    trou = [[6.503, 45.303], [6.506, 45.303], [6.506, 45.306], [6.503, 45.303]]
    f = construire([{"geometry": {"type": "Polygon", "coordinates": [carre, trou]}, "properties": {"nature": "Forêt fermée de conifères"}},
                    {"geometry": {"type": "Polygon", "coordinates": [carre]}, "properties": {"nature": "Forêt ouverte"}}])
    assert len(f["fermees"]) == 1 and len(f["ouvertes"]) == 1 and len(f["fermees"][0]) == 2
    a = f["fermees"][0][0]
    x, y, pts = a[0], a[1], [(a[0], a[1])]
    for dx, dy in zip(a[2::2], a[3::2]):
        x, y = x + dx, y + dy
        pts.append((x, y))
    relu = [(f["origine"][0] + px * PAS, f["origine"][1] + py * PAS) for px, py in pts]
    assert all(abs(u - v) <= PAS for p, q in zip(relu, carre) for u, v in zip(p, q))
    # Le fichier publié, lui, couvre bien le domaine.
    publie = lire("forets.json")
    assert publie["origine"] == [EMPRISE[0], EMPRISE[1]] and len(publie["fermees"]) > 500


def test_batiments_pour_relief_3d():
    """Un bâtiment se relit à la précision près ; sans hauteur de l'IGN, on l'estime par les étages, sinon 4 m."""
    from powmax.terrain.batiments import PAS, construire
    chalet = [[6.58, 45.30], [6.5802, 45.30], [6.5802, 45.3001], [6.58, 45.3001], [6.58, 45.30]]
    autre = [[6.59, 45.31], [6.5901, 45.31], [6.5901, 45.3101], [6.59, 45.31]]
    b = construire([
        {"geometry": {"type": "Polygon", "coordinates": [chalet]}, "properties": {"hauteur": 9.46, "nombre_d_etages": 2}},
        {"geometry": {"type": "MultiPolygon", "coordinates": [[chalet], [autre]]}, "properties": {"hauteur": None, "nombre_d_etages": 4}},
        {"geometry": {"type": "Polygon", "coordinates": [chalet]}, "properties": {"hauteur": 0, "nombre_d_etages": None}},
        {"geometry": {"type": "Polygon", "coordinates": [chalet]}, "properties": {"hauteur": 300}},
    ])
    assert b["pas"] == PAS and b["hauteurs"] == [9.5, 12.0, 12.0, 4.0, 80.0] and len(b["contours"]) == 5
    a = b["contours"][0][0]
    x, y, pts = a[0], a[1], [(a[0], a[1])]
    for dx, dy in zip(a[2::2], a[3::2]):
        x, y = x + dx, y + dy
        pts.append((x, y))
    relu = [(b["origine"][0] + px * PAS, b["origine"][1] + py * PAS) for px, py in pts]
    assert len(relu) == 4 and all(abs(u - v) <= PAS for p, q in zip(relu, chalet) for u, v in zip(p, q))
    # Le fichier publié, lui, couvre bien le domaine.
    publie = lire("batiments.json")
    assert publie["origine"] == [EMPRISE[0], EMPRISE[1]] and len(publie["hauteurs"]) == len(publie["contours"]) > 20_000


def test_routes_deneigees_pour_hiver_simule():
    """Une route se relit au pas près, dernier point compris ; chemins, tunnels, routes fermées l'hiver et routes
    de service d'altitude (col de la Loze) restent sous la neige."""
    from powmax.terrain.routes import PAS, construire
    rue = [[6.58, 45.30], [6.581, 45.3004], [6.581000001, 45.3004], [6.5825, 45.3011]]   # 3e point en double au pas près
    loin = [[6.70, 45.45], [6.702, 45.451]]                                              # à plus de 150 m de tout bâtiment
    chalet = [[6.5805, 45.3008], [6.5806, 45.3008], [6.5806, 45.3009], [6.5805, 45.3008]]
    route = lambda coords, typ="LineString", **p: {"geometry": {"type": typ, "coordinates": coords}, "properties": {
        "nature": "Route à 1 chaussée", "etat_de_l_objet": "En service", "position_par_rapport_au_sol": "0",
        "acces_vehicule_leger": "Libre", "importance": "5", "urbain": False, **p}}
    r = construire([
        route(rue, importance="3", nombre_de_voies=2),                  # 6 m estimés par les voies
        route(loin, importance="2", largeur_de_chaussee=7.25),          # importante : gardée loin des bâtiments
        route(rue),                                                     # desserte d'un chalet : 4 m par défaut
        route([rue[:2], loin], "MultiLineString", importance="1", largeur_de_chaussee=40),   # deux tracés, 20 m au plus
        route(loin),                                                    # petite route loin de tout
        route(rue, acces_vehicule_leger="Restreint aux ayants droit"),  # route de service du domaine
        route(rue, importance="3", nature="Chemin"),
        route(rue, importance="3", nature="Route empierrée"),
        route(rue, importance="3", position_par_rapport_au_sol="-1"),   # tunnel
        route(rue, importance="3", periode_de_fermeture=[{"cycle": "Hiver"}]),
        route([[6.58, 45.30], [6.580001, 45.300001]], importance="3"),  # un seul point une fois arrondi
    ], [{"geometry": {"type": "Polygon", "coordinates": [chalet]}}])
    assert r["pas"] == PAS and r["largeurs"] == [6.0, 7.2, 4.0, 20.0, 20.0] and len(r["traces"]) == 5
    t = r["traces"][0]
    x, y, pts = t[0], t[1], [(t[0], t[1])]
    for dx, dy in zip(t[2::2], t[3::2]):
        assert (dx, dy) != (0, 0)
        x, y = x + dx, y + dy
        pts.append((x, y))
    relu = [(r["origine"][0] + px * PAS, r["origine"][1] + py * PAS) for px, py in pts]
    sans_double = [rue[0], rue[1], rue[3]]
    assert len(relu) == 3 and all(abs(u - v) <= PAS for p, q in zip(relu, sans_double) for u, v in zip(p, q))
    # Le fichier publié couvre les villages du domaine.
    publie = lire("routes.json")
    assert publie["origine"] == [EMPRISE[0], EMPRISE[1]] and len(publie["largeurs"]) == len(publie["traces"]) > 1_000


def test_chemins_pour_hiver_simule():
    """Chemins, routes empierrées et sentiers gardés, hors tunnel ; largeur de l'IGN, sinon 4 m ou 2 m ; même codage que les routes."""
    from powmax.terrain.routes import PAS, construire_chemins
    ligne = [[6.58, 45.30], [6.581, 45.3004], [6.5825, 45.3011]]
    chemin = lambda nature, **p: {"geometry": {"type": "LineString", "coordinates": ligne},
                                  "properties": {"nature": nature, "etat_de_l_objet": "En service", "position_par_rapport_au_sol": "0", **p}}
    c = construire_chemins([
        chemin("Chemin"), chemin("Route empierrée", largeur_de_chaussee=3.04), chemin("Sentier"),
        chemin("Chemin", largeur_de_chaussee=12), chemin("Sentier", largeur_de_chaussee=1),
        chemin("Route à 1 chaussée"), chemin("Escalier"), chemin("Sentier", position_par_rapport_au_sol="-1"),
        chemin("Chemin", etat_de_l_objet="En projet"),
    ])
    assert c["pas"] == PAS and c["largeurs"] == [4.0, 3.0, 2.0, 8.0, 1.5]
    t = c["traces"][0]
    fin = (c["origine"][0] + (t[0] + sum(t[2::2])) * PAS, c["origine"][1] + (t[1] + sum(t[3::2])) * PAS)
    assert len(t) == 6 and all(abs(u - v) <= PAS for u, v in zip(fin, ligne[-1]))   # dernier point gardé
    publie = lire("chemins.json")
    assert publie["origine"] == [EMPRISE[0], EMPRISE[1]] and len(publie["largeurs"]) == len(publie["traces"]) > 5_000
