"""Routes revêtues et déneigées de la BD TOPO de l'IGN, peintes en asphalte sur le fond « Hiver simulé ».

    uv run python -m powmax.terrain.routes

Écrit aussi chemins.json (`construire_chemins`) : chemins, routes empierrées et sentiers, couloirs dégagés
dans la forêt qu'on veut voir l'hiver.

Même codage que batiments.json (coordonnées entières, en écarts d'un point au suivant), mais ce sont des
lignes : le dernier point est gardé.

Une route revêtue n'est pas toujours déneigée : au-dessus des villages, beaucoup deviennent des pistes l'hiver
(route du col de la Loze, entre Courchevel et Méribel). On garde donc un tronçon :
- en service, de nature route (ni chemin, ni sentier, ni route empierrée, ni escalier), hors tunnel,
  ouvert aux voitures, et sans fermeture hivernale inscrite par l'IGN (`periode_de_fermeture`) ;
- et soit d'importance 1 à 4 (routes qui relient les communes, déneigées), soit à moins de 150 m d'un
  bâtiment (desserte de village ou de hameau) et ouvert à tous ou en zone urbaine (`urbain`).

La proximité d'un bâtiment seule ne suffit pas : en altitude, gares de remontées et restaurants bordent les
routes de service du domaine (« Restreint aux ayants droit », hors zone urbaine), damées en pistes l'hiver.
C'est le cas de toute la route du col de la Loze, que l'IGN ne dit pas fermée l'hiver.
"""
from __future__ import annotations

import json
import math

import numpy as np
import shapely
from shapely.geometry import shape

from ..config import EMPRISE
from .commun import ecrire_json, lire_entites

PAS = 1e-5                  # degré par unité : 0,8 m en longitude, 1,1 m en latitude
SIMPLIFICATION = 1e-5       # environ 1 m
NATURES = ("Route à 1 chaussée", "Route à 2 chaussées", "Bretelle", "Rond-point", "Type autoroutier")
IMPORTANCE_MAX = 4          # 1 à 4 : routes qui relient les communes, toujours gardées
DISTANCE_BATIMENT = 150.0   # m : en deçà, desserte de village
LARGEUR_VOIE = 3.0          # m par voie, quand l'IGN ne donne pas la largeur
LARGEUR_DEFAUT = 4.0        # m, ni largeur ni voies
BORNES = (2.5, 20.0)
NATURES_CHEMIN = ("Chemin", "Route empierrée", "Sentier")
LARGEUR_CHEMIN = 4.0        # m, chemin ou route empierrée sans largeur de l'IGN
LARGEUR_SENTIER = 2.0       # m
BORNES_CHEMIN = (1.5, 8.0)
_LAT = math.radians((EMPRISE[1] + EMPRISE[3]) / 2)
_M_PAR_DEGRE = (111_320 * math.cos(_LAT), 110_540)


def largeur(p: dict) -> float:
    """Largeur de chaussée de l'IGN, sinon 3 m par voie, sinon 4 m ; bornée, au dixième."""
    l = p.get("largeur_de_chaussee")
    if not (isinstance(l, (int, float)) and l > 0):
        voies = p.get("nombre_de_voies")
        l = voies * LARGEUR_VOIE if isinstance(voies, (int, float)) and voies > 0 else LARGEUR_DEFAUT
    return round(min(max(float(l), BORNES[0]), BORNES[1]), 1)


def _en_tunnel(p: dict) -> bool:
    try:
        return int(p.get("position_par_rapport_au_sol") or 0) < 0
    except (TypeError, ValueError):      # « Gué ou radier » : au sol
        return False


def _ferme_l_hiver(p: dict) -> bool:
    f = p.get("periode_de_fermeture")
    if isinstance(f, str):
        try:
            f = json.loads(f)
        except ValueError:
            return "hiver" in f.lower()
    return any(isinstance(x, dict) and str(x.get("cycle", "")).lower() == "hiver" for x in f or [])


def candidate(p: dict) -> bool:
    """Route revêtue en service, hors tunnel, ouverte aux voitures, sans fermeture hivernale."""
    return (p.get("etat_de_l_objet", "En service") == "En service" and p.get("nature") in NATURES and not _en_tunnel(p)
            and p.get("acces_vehicule_leger") != "Physiquement impossible" and not _ferme_l_hiver(p))


def importante(p: dict) -> bool:
    try:
        return int(p.get("importance")) <= IMPORTANCE_MAX
    except (TypeError, ValueError):
        return False


def desserte(p: dict) -> bool:
    """Route de village ou de hameau : ouverte à tous, ou en zone urbaine. Sinon route de service du domaine."""
    return p.get("urbain") is True or p.get("acces_vehicule_leger") in ("Libre", "A péage")


def _metres(g):
    """Plan local en mètres autour de l'emprise : assez juste pour une distance de 150 m."""
    return shapely.transform(g, lambda c: (c - np.array([EMPRISE[0], EMPRISE[1]])) * np.array(_M_PAR_DEGRE))


def trace(coords, origine, pas: float = PAS) -> list[int]:
    """Premier point en unités depuis l'origine, puis écarts au point précédent, dernier point compris."""
    pts = [(round((x - origine[0]) / pas), round((y - origine[1]) / pas)) for x, y in coords]
    sortie = list(pts[0])
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        if (bx, by) != (ax, ay):
            sortie += [bx - ax, by - ay]
    return sortie


def _ajouter(g, l: float, origine, largeurs: list, traces: list) -> None:
    """Simplifie puis code chaque ligne ; une MultiLineString donne un tracé par ligne."""
    for ligne in getattr(g := g.simplify(SIMPLIFICATION), "geoms", [g]):
        if ligne.is_empty or ligne.geom_type != "LineString":
            continue
        t = trace(ligne.coords, origine)
        if len(t) < 4:          # moins de deux points distincts une fois arrondi
            continue
        largeurs.append(l)
        traces.append(t)


def construire(entites: list[dict] | None = None, batiments: list[dict] | None = None) -> dict:
    entites = lire_entites("ign_routes.json") if entites is None else entites
    batiments = lire_entites("ign_batiments.json") if batiments is None else batiments
    arbre = shapely.STRtree([_metres(shapely.force_2d(shape(b["geometry"]))) for b in batiments if b.get("geometry")])
    origine = (EMPRISE[0], EMPRISE[1])
    largeurs, traces = [], []
    for f in entites:
        p = f.get("properties") or {}
        if not f.get("geometry") or not candidate(p):
            continue
        g = shapely.force_2d(shape(f["geometry"]))
        if not importante(p) and not (desserte(p) and len(arbre.query(_metres(g), predicate="dwithin", distance=DISTANCE_BATIMENT))):
            continue
        _ajouter(g, largeur(p), origine, largeurs, traces)
    return {"origine": list(origine), "pas": PAS, "largeurs": largeurs, "traces": traces}


def largeur_chemin(p: dict) -> float:
    """Largeur de l'IGN, sinon 4 m pour un chemin ou une route empierrée, 2 m pour un sentier ; bornée, au dixième."""
    l = p.get("largeur_de_chaussee")
    if not (isinstance(l, (int, float)) and l > 0):
        l = LARGEUR_SENTIER if p.get("nature") == "Sentier" else LARGEUR_CHEMIN
    return round(min(max(float(l), BORNES_CHEMIN[0]), BORNES_CHEMIN[1]), 1)


def construire_chemins(entites: list[dict] | None = None) -> dict:
    """Chemins, routes empierrées et sentiers en service, hors tunnel : les couloirs dégagés dans la forêt,
    qui restent visibles sous la neige. Même codage que routes.json."""
    entites = lire_entites("ign_routes.json") if entites is None else entites
    origine = (EMPRISE[0], EMPRISE[1])
    largeurs, traces = [], []
    for f in entites:
        p = f.get("properties") or {}
        if (not f.get("geometry") or p.get("nature") not in NATURES_CHEMIN or _en_tunnel(p)
                or p.get("etat_de_l_objet", "En service") != "En service"):
            continue
        _ajouter(shapely.force_2d(shape(f["geometry"])), largeur_chemin(p), origine, largeurs, traces)
    return {"origine": list(origine), "pas": PAS, "largeurs": largeurs, "traces": traces}


def ecrire() -> int:
    routes = construire()
    ecrire_json("routes.json", routes)
    return len(routes["largeurs"])


def ecrire_chemins() -> int:
    chemins = construire_chemins()
    ecrire_json("chemins.json", chemins)
    return len(chemins["largeurs"])


if __name__ == "__main__":
    print(f"{ecrire()} routes, {ecrire_chemins()} chemins")
