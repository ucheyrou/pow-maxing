"""Domaine skiable : météo et ouvertures de les3vallees.com, rapprochées des remontées et pistes OpenSkiMap.

Sept pages météo et sept pages d'ouverture, une lecture par page. Attention : les pages voisines sont
identiques (Méribel = Brides, Les Menuires = Saint-Martin, Val Thorens = Orelle) ; chaque page est donc
traitée comme un secteur, et les doublons ne sont comptés qu'une fois.
Une remontée ou une piste non rapprochée vaut `inconnu`, jamais `ferme`.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import unicodedata
from collections import defaultdict
from datetime import datetime

import httpx

from .. import config
from . import _html, _http

ID = "domaine"
NOM = "Les 3 Vallées, ouvertures et neige en station"
ROLE = "Remontées et pistes ouvertes"
URL = "https://www.les3vallees.com/fr/live/ouverture-des-pistes-et-remontees"
PAGE = "https://www.les3vallees.com/fr/live/{rubrique}/{slug}"
OSM = config.DONNEES / "osm"

# Une page = un secteur ; stations où ses éléments peuvent se trouver (pour départager les homonymes).
SECTEURS = {
    "courchevel": {"courchevel"},
    "meribel": {"meribel"}, "brides-les-bains": {"meribel"},
    "les-menuires": {"menuires"}, "saint-martin-de-belleville": {"menuires"},
    "val-thorens": {"valthorens", "orelle"}, "orelle": {"valthorens", "orelle"},
}
# Station par défaut d'un élément non rapproché (compté dans cette station).
PAR_DEFAUT = {"courchevel": "courchevel", "meribel": "meribel", "brides-les-bains": "meribel",
              "les-menuires": "menuires", "saint-martin-de-belleville": "menuires",
              "val-thorens": "valthorens", "orelle": "valthorens"}

ETATS = {"tag--success": "ouvert", "tag--error": "ferme", "tag--warning": "prevision", "tag--disabled": "hors_saison"}
COULEURS = {"#32a071": "verte", "#00a0ff": "bleue", "#d71b0d": "rouge", "#000": "noire", "#000000": "noire"}
DIFFICULTE = {"novice": "verte", "easy": "bleue", "intermediate": "rouge", "advanced": "noire", "expert": "noire"}
GRAVITE = {"ferme": 0, "hors_saison": 1, "prevision": 2, "ouvert": 3}   # en cas de désaccord, le plus restrictif

# Repères géographiques pour attribuer une remontée ou une piste OSM à une station (lon, lat).
REPERES = {
    "courchevel": [(6.633, 45.415), (6.645, 45.426), (6.597, 45.432), (6.613, 45.405), (6.60, 45.38)],
    "meribel": [(6.567, 45.391), (6.585, 45.375), (6.567, 45.452), (6.57, 45.42), (6.56, 45.36)],
    "menuires": [(6.538, 45.323), (6.545, 45.335), (6.502, 45.381), (6.52, 45.355), (6.50, 45.345)],
    "valthorens": [(6.582, 45.294), (6.59, 45.27), (6.60, 45.31), (6.575, 45.265)],
    "orelle": [(6.546, 45.208), (6.56, 45.232)],
}
# Communes OSM -> stations possibles ; une commune absente de la table = toutes.
COMMUNES = {"La Perriere": {"courchevel"}, "Bozel": {"courchevel"}, "Les Allues": {"meribel"},
            "Brides-les-Bains": {"meribel"}, "Orelle": {"orelle"},
            "Saint-Martin-de-Belleville": {"menuires", "valthorens"}}

MOTS_REMONTEE = {"tc", "ts", "tk", "tsd", "tcd", "tb", "tsf", "tl", "tm", "telesiege", "telecabine", "teleski",
                 "telebenne", "telepherique", "funitel", "debrayable", "fixe", "pulsee", "express", "tapis", "telecorde"}
ARTICLES = {"la", "le", "les", "du", "de", "des", "d", "l", "sa"}
# Fins de nom qui distinguent des tronçons d'une même piste (« Bettex Haut », « Mauduit - 2 », « Chardonneret Rouge »).
SUFFIXES = {"haut", "haute", "bas", "basse", "partie", "bleu", "bleue", "rouge", "noir", "noire", "vert", "verte",
            "1", "2", "3", "4", "a", "b", "g2"}


# --- noms --------------------------------------------------------------------------------

def normaliser(nom: str, *, remontee: bool = False) -> str:
    """Nom sans accents ni ponctuation, sans articles, « Boulevard » = « Bd », « St » = « Saint »."""
    s = unicodedata.normalize("NFKD", nom or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("œ", "oe").replace("’", " ").replace("'", " ")
    mots = re.findall(r"[a-z0-9]+", s)
    mots = [{"st": "saint", "ste": "sainte", "boulevard": "bd"}.get(m, m) for m in mots]
    mots = [m for m in mots if m not in ARTICLES and not (remontee and m in MOTS_REMONTEE)]
    return " ".join(mots)


def cles(nom: str, *, remontee: bool) -> list[str]:
    """Clés de rapprochement, de la plus exacte à la plus souple (singulier, puis sans suffixe de tronçon)."""
    exacte = normaliser(nom, remontee=remontee)
    mots = exacte.split()
    souple = " ".join(m[:-1] if len(m) > 3 and m[-1] in "sx" else m for m in mots)
    coeur = None
    if not remontee:      # deux remontées numérotées sont deux remontées différentes
        c = souple.split()
        while len(c) > 1 and c[-1] in SUFFIXES:
            c.pop()
        coeur = " ".join(c)
    return [exacte or None, souple or None, coeur or None]       # rang fixe : exacte, souple, cœur


# --- pages météo ---------------------------------------------------------------------------

def _cm(texte: str):
    m = re.search(r"(\d+)\s*cm", texte or "")
    return int(m.group(1)) if m else None


def analyser_meteo(html: str) -> dict:
    racine = _html.analyser(html)
    table = racine.premier(classe="weather__report-table")
    if table is None:
        raise _http.ErreurSource("tableau météo introuvable (page modifiée ?)")
    colonnes = []
    for th in table.trouver("th", "weather__report-title")[1:]:
        span = th.premier("span")
        m = re.search(r"(\d{3,4})", span.texte() if span else "")
        colonnes.append({"alt": int(m.group(1)) if m else None})
    lignes: dict[str, list[str]] = {}
    chute = None
    for tr in table.trouver("tr"):
        th = tr.premier("th")
        if th is None:
            continue
        etiquette = th.texte()
        cellules = [td.texte() for td in tr.trouver("td")]
        lignes[etiquette] = cellules
        if etiquette.startswith("Dernière chute"):
            m = re.search(r"(\d{2})/(\d{2})/(\d{4})", etiquette)
            chute = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None
    cumul = next((v for k, v in lignes.items() if k.startswith("Cumul")), [])
    derniere = next((v for k, v in lignes.items() if k.startswith("Dernière chute")), [])
    qualites = [q for q in next((v for k, v in lignes.items() if k.startswith("Qualité")), [])
                if q and "non défini" not in q.lower()]
    n = len(colonnes)

    def point(i):
        if i >= len(cumul) or colonnes[i]["alt"] is None or _cm(cumul[i]) is None:
            return None
        return {"alt": colonnes[i]["alt"], "cm": _cm(cumul[i])}

    if n >= 2:
        bas, haut = point(0), point(n - 1)
    else:   # une seule colonne (Orelle) : bas ou haut selon son altitude
        unique = point(0)
        bas, haut = (unique, None) if unique and unique["alt"] < 2500 else (None, unique)
    bulletin = racine.premier(classe="weather__report-bulletin")
    texte_bulletin = None
    if bulletin is not None:
        ps = [p.texte() for p in bulletin.trouver("p")]
        texte_bulletin = " ".join(p for p in ps if p) or None
    cm_bas = _cm(derniere[0]) if derniere else None
    cm_haut = _cm(derniere[n - 1]) if derniere and n >= 2 and len(derniere) >= n else None
    # Une station saisit parfois le cumul de la saison à la place de la dernière chute (Les Menuires, décembre 2026 :
    # « 83 cm / 182 cm » pour 16 et 54 cm au sol). Plus de deux fois la neige au sol : on n'affiche pas le chiffre.
    sol = [_cm(c) for c in cumul]
    if any(t is not None and h is not None and t > max(2 * h, 30)
           for t, h in ((cm_bas, sol[0] if sol else None), (cm_haut, sol[n - 1] if n >= 2 and len(sol) >= n else None))):
        cm_bas = cm_haut = None
    return {
        "neige_bas": bas, "neige_haut": haut,
        "derniere_chute": ({"date": chute, "cm_bas": cm_bas, "cm_haut": cm_haut}
                           if chute and (cm_bas is not None or cm_haut is not None) else None),
        "qualite": " ; ".join(dict.fromkeys(qualites)) or None,
        "bulletin": texte_bulletin,
    }


# --- pages d'ouverture ---------------------------------------------------------------------

def _couleur(noeud) -> str | None:
    c = noeud.premier("circle")
    return COULEURS.get((c.attrs.get("fill") or "").lower()) if c is not None else None


def analyser_ouverture(html: str) -> list[dict]:
    """Liste des remontées et pistes de ski alpin de la page, avec état, couleur et damage."""
    racine = _html.analyser(html)
    sortie = []
    tables = racine.trouver(classe="prl__state-table")
    if not tables:
        raise _http.ErreurSource("liste des ouvertures introuvable (page modifiée ?)")
    for table in tables:
        for rubrique in table.trouver(classe="prl__state-table-item"):
            nom_rubrique = rubrique.premier(classe="prl__state-table-action-name")
            nom_rubrique = nom_rubrique.texte() if nom_rubrique is not None else ""
            if nom_rubrique.startswith("Remontées"):
                genre = "remontee"
            elif nom_rubrique.startswith("Pistes ski"):
                genre = "piste"
            else:
                continue
            for it in rubrique.trouver(classe="prl__state-track-item"):
                nom = it.premier(classe="prl__state-track-label-container")
                tag = it.premier(classe="prl__state-track-tag")
                etat = "inconnu"
                if tag is not None:
                    t = tag.premier("span", "tag")
                    etat = next((ETATS[c] for c in (t.classes if t is not None else ()) if c in ETATS), "inconnu")
                if nom is None:
                    continue
                premier = next((e for e in nom.enfants if not isinstance(e, str) and e.balise == "span"
                                and "prl__state-track-label-message" not in e.classes), nom)
                sortie.append({"genre": genre, "nom": premier.texte(), "etat": etat,
                               "couleur": _couleur(it) if genre == "piste" else None,
                               "damee": bool(tag is not None and tag.premier("svg") is not None)})
    return sortie


# --- OpenSkiMap ----------------------------------------------------------------------------

def _milieu(geom) -> tuple[float, float]:
    c = geom["coordinates"]
    if geom["type"] == "MultiLineString":
        c = [p for ligne in c for p in ligne]
    p = c[len(c) // 2]
    return p[0], p[1]


def _station_osm(props: dict, pt: tuple[float, float]) -> str:
    communes = [c for c in (props.get("localities") or "").split(";") if c]
    possibles: set[str] = set()
    for c in communes:
        possibles |= COMMUNES.get(c, set(REPERES))
    possibles = possibles or set(REPERES)
    k = math.cos(math.radians(45.3))

    def dist(st):
        return min(math.hypot((pt[0] - x) * k, pt[1] - y) for x, y in REPERES[st])
    return min(possibles, key=dist)


def charger_osm() -> dict:
    """Remontées et pistes des 3 Vallées : {genre: [ {id, nom, norm, station, couleur} ]}."""
    sortie = {"remontee": [], "piste": []}
    for fichier, genre in (("osk_lifts_linestring.geojson", "remontee"), ("osk_runs_linestring.geojson", "piste")):
        data = json.loads((OSM / fichier).read_text(encoding="utf-8"))
        for f in data["features"]:
            p = f["properties"]
            if "Trois Vall" not in (p.get("ski_area_names") or ""):
                continue
            if genre == "piste" and not set((p.get("uses") or "").split(",")) & {"downhill", "connection"}:
                continue
            nom = p.get("name") or ""
            sortie[genre].append({
                "id": p["feature_id"][:10], "nom": nom, "cles": cles(nom, remontee=(genre == "remontee")),
                "station": _station_osm(p, _milieu(f["geometry"])),
                "couleur": DIFFICULTE.get(p.get("difficulty") or ""),
            })
    return sortie


def rapprocher(elements: list[dict], osm: dict) -> dict:
    """Associe chaque élément des pages à des identifiants OSM.

    `elements` : éléments des pages avec leur secteur. Renvoie :
      {'remontees': {id: etat}, 'pistes': {id: {etat, damee}}, 'rapproches': [...], 'non_rapproches': [...]}
    """
    index: dict[str, list[dict[str, list]]] = {"remontee": [defaultdict(list) for _ in range(3)],
                                               "piste": [defaultdict(list) for _ in range(3)]}
    for genre in index:
        for o in osm[genre]:
            for rang, k in enumerate(o["cles"]):
                if k:
                    index[genre][rang][k].append(o)
    remontees: dict[str, str] = {}
    pistes: dict[str, dict] = {}
    rapproches, non = [], []
    for e in elements:
        genre = e["genre"]
        cand = []
        for rang, k in enumerate(cles(e["nom"], remontee=(genre == "remontee"))):
            # une clé de rang r de l'élément se compare à l'index de même rang
            brut = index[genre][rang].get(k, []) if k else []
            if genre == "piste":
                brut = [o for o in brut if o["couleur"] in (None, e["couleur"])]
            if brut:
                cand = brut
                break
        if cand:
            stations_cand = {o["station"] for o in cand}
            if len(stations_cand) > 1:           # homonymes entre stations : on reste dans le secteur de la page
                cand = [o for o in cand if o["station"] in e["stations"]]
        if not cand:
            non.append(e)
            continue
        rapproches.append({**e, "_e": e, "ids": [o["id"] for o in cand], "station_osm": cand[0]["station"]})
        for o in cand:
            if genre == "remontee":
                avant = remontees.get(o["id"])
                if avant is None or GRAVITE[e["etat"]] < GRAVITE[avant]:
                    remontees[o["id"]] = e["etat"]
            else:
                avant = pistes.get(o["id"])
                if avant is None or GRAVITE[e["etat"]] < GRAVITE[avant["etat"]]:
                    pistes[o["id"]] = {"etat": e["etat"], "damee": e["damee"]}
    return {"remontees": remontees, "pistes": pistes, "rapproches": rapproches, "non_rapproches": non}


# --- assemblage ------------------------------------------------------------------------------

def assembler(meteos: dict[str, dict], ouvertures: dict[str, list], osm: dict, postes: dict | None,
              maintenant: datetime) -> tuple[dict, dict]:
    """meteos / ouvertures : par slug de page. Renvoie (domaine.json, statistiques de rapprochement)."""
    # Pages jumelles identiques : on lit la première page lue de chaque secteur, l'autre sert de repli.
    uniques, faits = [], set()
    for slug in SECTEURS:
        sec = PAR_DEFAUT[slug]
        if sec in faits or slug not in ouvertures:
            continue
        faits.add(sec)
        uniques += [{**e, "stations": SECTEURS[slug], "secteur": sec} for e in ouvertures[slug]]
    r = rapprocher(uniques, osm)

    # Comptes par station : secteur de la page, sauf Val Thorens / Orelle départagés par la position OSM.
    comptes = {s.id: {g: {"ouvertes": 0, "prevues": 0, "total": 0} for g in ("remontee", "piste")} for s in config.STATIONS}
    station_osm = {id(m["_e"]): m["station_osm"] for m in r["rapproches"]}
    for e in uniques:
        st = e["secteur"]
        if st == "valthorens":
            st = station_osm.get(id(e), st)
            if st not in ("valthorens", "orelle"):
                st = "valthorens"
        c = comptes[st][e["genre"]]
        c["total"] += 1
        if e["etat"] == "ouvert":
            c["ouvertes"] += 1
        elif e["etat"] == "prevision":           # le soir : ouverture annoncée pour le lendemain
            c["prevues"] += 1

    perimees = []
    stations = {}
    for s in config.STATIONS:
        meteo = next((meteos[sl] for sl in s.pages_l3v if sl in meteos), None) or \
                next((meteos[sl] for sl in SECTEURS if sl in meteos and s.id in SECTEURS[sl]), None) or {}
        # Page jamais mise à jour cette saison (0 cm et dernière chute vieille de plus de 60 jours) : pas de chiffre.
        chute = (meteo.get("derniere_chute") or {}).get("date")
        pts = [meteo.get("neige_bas"), meteo.get("neige_haut")]
        if chute and all(p is None or p["cm"] == 0 for p in pts) and any(pts) and \
                (maintenant.date() - datetime.fromisoformat(chute).date()).days > 60:
            meteo = {**meteo, "neige_bas": None, "neige_haut": None, "derniere_chute": None}
            perimees.append(s.id)
        poste = None
        mesures = (postes or {}).get(s.id, {}).get("mesures") or []
        if mesures:
            m = next((x for x in reversed(mesures) if x["hauteur_cm"] is not None), mesures[-1])
            poste = {"alt": postes[s.id]["alt"], "date": m["date"], "hauteur_cm": m["hauteur_cm"],
                     "fraiche_cm": m["fraiche_cm"], "t": m["t"]}
        stations[s.id] = {
            "nom": s.nom,
            "neige_bas": meteo.get("neige_bas"), "neige_haut": meteo.get("neige_haut"),
            "derniere_chute": meteo.get("derniere_chute"), "qualite": meteo.get("qualite"),
            "remontees": comptes[s.id]["remontee"], "pistes": comptes[s.id]["piste"],
            "bulletin": meteo.get("bulletin"), "poste": poste,
            "url": PAGE.format(rubrique="meteo", slug=s.pages_l3v[0]),
        }
    rem = {o["id"]: r["remontees"].get(o["id"], "inconnu") for o in osm["remontee"]}
    pis = {o["id"]: r["pistes"].get(o["id"], {"etat": "inconnu", "damee": False}) for o in osm["piste"]}

    def stat(genre):
        par: dict[str, list] = defaultdict(lambda: [0, 0])
        for o in osm[genre]:
            par[o["station"]][1] += 1
            if o["id"] in (r["remontees"] if genre == "remontee" else r["pistes"]):
                par[o["station"]][0] += 1
        return dict(par)
    stats = {
        "elements_pages": len(uniques),
        "rapproches": len(r["rapproches"]),
        "non_rapproches": [{"secteur": e["secteur"], "genre": e["genre"], "nom": e["nom"], "couleur": e["couleur"],
                            "etat": e["etat"]} for e in r["non_rapproches"]],
        "par_genre": {g: [sum(1 for e in uniques if e["genre"] == g),
                          sum(1 for e in r["rapproches"] if e["genre"] == g)] for g in ("remontee", "piste")},
        "par_secteur": {sec: {g: [sum(1 for e in uniques if e["secteur"] == sec and e["genre"] == g),
                                  sum(1 for e in r["rapproches"] if e["secteur"] == sec and e["genre"] == g)]
                              for g in ("remontee", "piste")} for sec in sorted({e["secteur"] for e in uniques})},
        "meteo_perimee": perimees,
        "osm_couverts": {"remontee": stat("remontee"), "piste": stat("piste")},
    }
    return {"releve_le": maintenant.isoformat(timespec="seconds"), "stations": stations,
            "remontees": rem, "pistes": pis}, stats


async def collecter(client: httpx.AsyncClient, attendre=None):
    sem = asyncio.Semaphore(3)
    erreurs: list[str] = []

    async def page(rubrique, slug):
        async with sem:
            try:
                rep = await _http.lire(client, PAGE.format(rubrique=rubrique, slug=slug),
                                       brut=f"l3v_{rubrique.split('-')[0]}_{slug}.html")
                if rep.statut != 200:
                    raise _http.ErreurSource(f"HTTP {rep.statut}")
                return rep.texte
            except _http.Refus:
                raise
            except _http.ErreurSource as e:
                erreurs.append(f"{rubrique} {slug} : {e}")
                return None

    slugs = list(SECTEURS)
    try:
        textes = await asyncio.gather(*[page("meteo", s) for s in slugs],
                                      *[page("ouverture-des-pistes-et-remontees", s) for s in slugs])
    except _http.Refus as e:
        raise _http.ErreurSource(f"les3vallees.com refuse l'accès ({e}) : source arrêtée") from e
    meteos, ouvertures = {}, {}
    for i, s in enumerate(slugs):
        for cible, texte, f in ((meteos, textes[i], analyser_meteo), (ouvertures, textes[len(slugs) + i], analyser_ouverture)):
            if texte is None:
                continue
            try:
                cible[s] = f(texte)
            except _http.ErreurSource as e:
                erreurs.append(f"{s} : {e}")
    if not ouvertures:
        raise _http.ErreurSource("aucune page d'ouverture lisible" + (f" ({erreurs[0]})" if erreurs else ""))
    if attendre is not None:
        try:
            await attendre
        except Exception:
            pass
    postes = _http.lire_json(config.CACHE / "postes.json")
    maintenant = datetime.now(config.PARIS)
    obj, stats = assembler(meteos, ouvertures, charger_osm(), postes, maintenant)
    _http.ecrire_json(config.DIRECT / "domaine.json", obj)
    for m in (config.DIRECT / ".maquette-domaine.json",):
        m.unlink(missing_ok=True)
    avert = erreurs[:]
    if stats["meteo_perimee"]:
        avert.append("neige en station non actualisée sur les3vallees.com : " + ", ".join(config.STATION[i].nom for i in stats["meteo_perimee"]))
    if len(ouvertures) < len(slugs):
        avert.append(f"{len(ouvertures)}/{len(slugs)} pages d'ouverture lues")
    return {"date_donnee": obj["releve_le"], "avertissements": avert, "stats": stats,
            "degrade": bool(erreurs or stats["meteo_perimee"])}
