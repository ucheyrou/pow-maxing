"""Tests des collecteurs, sans réseau : échantillons de donnees/echantillons/ et séries synthétiques."""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta

import httpx
import pytest

from powmax import config
from powmax.sources import _http, bera, domaine, indices, longue, openmeteo, postes, s2m, saison

E = config.ECHANTILLONS


def lire(nom: str) -> str:
    if nom.startswith("l3v_") and not (E / nom).exists():
        pytest.skip("les pages des stations ne sont pas distribuées avec le code")
    return (E / nom).read_text(encoding="utf-8")


# --- Open-Meteo ----------------------------------------------------------------------------

def _reponse(n_heures: int, modeles_valeurs: dict, iso0: dict):
    """Une réponse par point : `modeles_valeurs` = {modèle: (premier, dernier+1 index disponibles, valeur)}."""
    debut = datetime(2026, 11, 10)
    temps = [(debut + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(n_heures)]
    h = {"time": temps}
    for var in openmeteo.VARIABLES.values():
        for m in openmeteo.MODELES + ("best_match",):
            h[f"{var}_{m}"] = [None] * n_heures
    for m, (a, b, v) in modeles_valeurs.items():
        for var in openmeteo.VARIABLES.values():
            if var != "freezing_level_height":
                for i in range(a, b):
                    h[f"{var}_{m}"][i] = v
    for m, serie in iso0.items():
        h[f"freezing_level_height_{m}"] = serie
    return {"hourly": h}


def _ext(rep, n):
    return {"hourly": {"time": rep["hourly"]["time"], "temperature_2m_ecmwf_ifs025": [1.0] * n}}


def test_fusion_ordre_des_modeles_sans_trou():
    n = 888
    rep = _reponse(n, {"meteofrance_arome_france_hd": (0, 780, 1.0), "icon_d2": (700, 850, 2.0),
                       "meteofrance_arpege_europe": (0, 860, 3.0), "ecmwf_ifs025": (0, n, 5.0)}, {})
    s = openmeteo.fusionner(rep["hourly"], "temperature_2m", n)
    assert s[0] == 1.0 and s[779] == 1.0           # AROME d'abord
    assert s[780] == 2.0 and s[849] == 2.0         # puis ICON-D2
    assert s[850] == 3.0 and s[859] == 3.0         # puis ARPEGE
    assert s[860] == 5.0 and s[-1] == 5.0          # enfin ECMWF
    assert None not in s


def test_assemblage_sept_jours_pleins():
    n = 37 * 24
    rep = _reponse(n, {"ecmwf_ifs025": (0, n, 4.0)}, {})
    obj, avert = openmeteo.assembler([rep] * 5, [_ext(rep, n)] * 10, datetime(2026, 12, 10, 14, tzinfo=config.PARIS))
    assert len(obj["points"]) == 15 and len(obj["temps"]) == 888
    assert obj["temps"][obj["maintenant"]] == "2026-12-10T14:00"
    assert obj["temps"][-1].startswith("2026-12-16")
    assert not [a for a in avert if "incomplète" in a]
    for k in ("t700", "z700", "t850", "z850"):          # recopiées dans les trois niveaux
        assert all(k in p["serie"] for p in obj["points"])


def test_iso0_vient_uniquement_d_open_meteo():
    """Aucune valeur de iso0 ne doit être fabriquée : seulement celles de la réponse, null ailleurs."""
    n = 37 * 24
    donnees_iso = [3000.0 + (i % 50) if i < 800 else None for i in range(n)]
    rep = _reponse(n, {"ecmwf_ifs025": (0, n, 4.0)}, {"best_match": donnees_iso})
    obj, avert = openmeteo.assembler([rep] * 5, [_ext(rep, n)] * 10, datetime(2026, 12, 10, 14, tzinfo=config.PARIS))
    for p in obj["points"]:
        iso = p["serie"]["iso0"]
        assert iso == donnees_iso                       # strictement la réponse, rien d'ajouté
        assert all(v is None for v in iso[800:])        # hors échéance : null, pas d'estimation
    assert not any("iso0" in a for a in avert)


def test_combler_petit_trou_seulement():
    s = [1.0, None, None, 4.0, None, None, None, None, 9.0]
    assert openmeteo.combler(s, max_trou=3) == 4        # le trou de 4 h reste vide
    assert s[1:3] == [2.0, 3.0]


# --- bulletin avalanche --------------------------------------------------------------------

def test_eaws_bulletin_du_jour():
    b = bera.analyser_eaws(json.loads(lire("eaws_2026-12-10_FR.json")))
    assert b["niveau_max"] == 3
    assert b["paliers"][0]["matin"] == 2 and b["paliers"][0]["apres_midi"] == 3
    assert set(b["orientations"]) == set(config.ORIENTATIONS)


def test_etat_du_bulletin_selon_l_heure():
    b = bera.analyser_eaws(json.loads(lire("eaws_2026-12-10_FR.json")))
    xml = bera.analyser_xml(lire("bra_vanoise_2026-12-08.xml"))
    ok = bera.assembler({"2026-12-10": b}, xml, datetime(2026, 12, 10, 12, tzinfo=config.PARIS), {})
    assert ok["etat"] == "a_jour"
    vieux = bera.assembler({"2026-12-10": b}, xml, datetime(2026, 12, 11, 12, tzinfo=config.PARIS), {})
    assert vieux["etat"] == "perime"
    rien = bera.assembler({}, None, datetime(2026, 12, 10, 12, tzinfo=config.PARIS), {})
    assert rien["etat"] == "absent"


def test_xml_vanoise():
    x = bera.analyser_xml(lire("bra_vanoise_2026-12-08.xml"))
    assert x["date"] == "2026-12-08" and x["altitude_coupure"] == 2200 and x["niveau_j2"] == 2
    assert x["limite_skiable"] == {"nord": 1300, "sud": 1500}
    assert [s["code"] for s in x["situations"]] == [2, 5]
    assert x["enneigement"][0] == {"alt": 1500, "nord_cm": 30, "sud_cm": 10}
    assert bera.analyser_xml("<html>pas un bulletin</html>") is None


def _eaws(*notes):
    """Fichier EAWS minimal : notes = (niveau, période, borne basse, borne haute), altitudes en TEXTE comme le vrai."""
    dr = []
    for valeur, periode, bas, haut in notes:
        e = {k: v for k, v in (("lowerBound", bas), ("upperBound", haut)) if v}
        dr.append({"mainValue": valeur, "validTimePeriod": periode, **({"elevation": e} if e else {})})
    return {"bulletins": [{"regions": [{"regionID": "FR-10"}], "publicationTime": "x", "dangerRatings": dr}]}


def test_eaws_risque_different_selon_l_altitude():
    """Cas réel du 11 décembre 2026 : 2 sous 1800 m, 3 au-dessus. Les altitudes arrivent en texte."""
    notes = [("moderate", "all_day", None, "1800"), ("considerable", "all_day", "1800", None)]
    attendu = [{"de": None, "a": 1800, "matin": 2, "apres_midi": 2}, {"de": 1800, "a": None, "matin": 3, "apres_midi": 3}]
    for ordre in (notes, notes[::-1]):               # l'ordre d'écriture ne doit rien changer
        b = bera.analyser_eaws(_eaws(*ordre))
        assert b["paliers"] == attendu and b["niveau_max"] == 3


@pytest.mark.parametrize("texte,fragile", [
    ("Ces instabilités sont très réactives dans les pentes restées poudreuses (vieille poudre, grains anguleux = couche fragile persistante).", True),
    ("Une sous-couche fragile subsiste en versant nord.", True),
    ("Plaques reposant sur une couche de faible cohésion.", True),
    ("Quelques purges en neige humide l'après-midi.", False), (None, False),
])
def test_couche_fragile_lue_dans_le_texte_du_jour(texte, fragile):
    """Le XML a un à deux jours de retard : le texte du jour peut citer la couche fragile avant lui. Il ajoute, sans retirer."""
    b = {**bera.analyser_eaws(json.loads(lire("eaws_2026-12-10_FR.json"))), "stabilite": texte}
    xml = bera.analyser_xml(lire("bra_vanoise_2026-12-08.xml"))
    midi = datetime(2026, 12, 10, 12, tzinfo=config.PARIS)
    codes = lambda x: [s["code"] for s in bera.assembler({"2026-12-10": b}, x, midi, {})["situations"]]
    assert codes(xml) == ([2, 5, 3] if fragile else [2, 5]) and codes(None) == ([3] if fragile else [])
    assert codes({**xml, "situations": [{"code": 3, "libelle": "x"}]}) == [3]


def test_eaws_jamais_sous_estime():
    # deux notes sur la même tranche : la plus forte gagne, quel que soit l'ordre
    for ordre in (("high", "low"), ("low", "high")):
        b = bera.analyser_eaws(_eaws(*[(v, "all_day", None, None) for v in ordre]))
        assert b["paliers"] == [{"de": None, "a": None, "matin": 4, "apres_midi": 4}]
    # borne non numérique (« treeline ») : la note vaut partout
    b = bera.analyser_eaws(_eaws(("low", "all_day", None, "treeline"), ("considerable", "all_day", "treeline", None)))
    assert b["niveau_max"] == 3 and b["paliers"][0]["matin"] == 3
    # tranche non décrite : elle prend le niveau le plus fort du bulletin
    b = bera.analyser_eaws(_eaws(("high", "all_day", "2200", None)))
    assert {(p["matin"], p["apres_midi"]) for p in b["paliers"]} == {(4, 4)}
    # matin et après-midi décrits sur des tranches différentes
    b = bera.analyser_eaws(_eaws(("moderate", "earlier", "2000", None), ("low", "later", None, "2000"), ("high", "later", "2000", None)))
    assert b["paliers"] == [{"de": None, "a": 2000, "matin": 1, "apres_midi": 1}, {"de": 2000, "a": None, "matin": 2, "apres_midi": 4}]
    # aucun niveau : comme un bulletin absent
    assert bera.analyser_eaws(_eaws()) is None


def test_eaws_tous_les_massifs_sont_couverts_sans_trou():
    """Sur les 35 bulletins réels : tranches jointives de bas en haut, niveaux 1 à 5, jamais sous le maximum officiel."""
    for b in json.loads(lire("eaws_2026-12-10_FR.json"))["bulletins"]:
        notes = [(bera._borne(d.get("elevation"), "lowerBound"), bera._borne(d.get("elevation"), "upperBound"),
                  d.get("validTimePeriod"), bera._niveau(d["mainValue"])) for d in b["dangerRatings"]]
        p = bera._paliers(notes)
        assert p[0]["de"] is None and p[-1]["a"] is None
        assert all(x["a"] == y["de"] for x, y in zip(p, p[1:]))
        assert max(max(x["matin"], x["apres_midi"]) for x in p) == max(n for *_, n in notes)


def test_xml_evolution_dans_la_journee():
    x = lire("bra_vanoise_2026-12-08.xml")
    import re
    x = re.sub(r'<RISQUE [^>]*/>', '<RISQUE RISQUE1="2" EVOLURISQUE1="" LOC1="&lt;2100" ALTITUDE="2100" RISQUE2="2" '
               'EVOLURISQUE2="4" LOC2="&gt;2100" RISQUEMAXI="4" COMMENTAIRE="" RISQUEMAXIJ2="-1"/>', x, count=1)
    xml = bera.analyser_xml(x)
    assert xml["niveau_j2"] is None                   # -1 : pas un niveau
    quand = datetime.fromisoformat(xml["valide_jusqu_a"]).replace(tzinfo=config.PARIS) - timedelta(hours=8)
    jours = bera.assembler({}, xml, quand, {})["jours"]
    (jour,) = jours.values()
    assert jour["paliers"] == [{"de": None, "a": 2100, "matin": 2, "apres_midi": 2}, {"de": 2100, "a": None, "matin": 2, "apres_midi": 4}]


def test_valeur_inconnue_vaut_niveau_3():
    assert bera._niveau("n_importe_quoi") == 3 and bera._niveau("moderate") == 2


# --- S2M et postes -------------------------------------------------------------------------

def test_s2m():
    texte = lire("s2m_vanoise_2026-12.csv").splitlines()
    obj = s2m.assembler(s2m.lire_lignes(texte[0], texte[1:]))
    assert obj["date"] == "2026-12-09"
    assert obj["altitudes"][0] == 1200 and obj["altitudes"][-1] == 3600
    assert obj["hauteur_cm"]["20"]["2100"]["N"] == 63
    assert obj["plat_cm"]["2100"] == 51
    assert len(obj["historique_plat_cm"]["2400"]) <= 30
    assert obj["historique_cm"][obj["date"]] == obj["hauteur_cm"]           # le dernier jour de l'historique est le jour même
    assert sorted(obj["historique_cm"])[-1] == obj["date"] and len(obj["historique_cm"]) <= config.JOURS_HISTORIQUE


def test_postes_unites_converties_et_tri():
    texte = lire("nivo_postes.csv").splitlines()
    obj = postes.analyser(texte[0], texte[1:], datetime(2026, 12, 10, 12, tzinfo=config.PARIS).astimezone())
    vt = obj["valthorens"]
    dates = [m["date"] for m in vt["mesures"]]
    assert dates == sorted(dates) and min(dates) >= "2026-11-10"
    dernier = vt["mesures"][-1]
    assert dernier["hauteur_cm"] == 55 and dernier["t"] == -5.5       # m -> cm, K -> °C
    assert obj["courchevel"]["mesures"][-1]["hauteur_cm"] == 39


# --- domaine -------------------------------------------------------------------------------

def test_normalisation_des_noms():
    n = domaine.normaliser
    assert n("Télésiège de l'Aiguille du Fruit", remontee=True) == n("TS Aiguille du Fruit", remontee=True) \
        == "aiguille fruit"
    assert n("Bd Becca") == n("Boulevard de la Becca")
    assert n("Saint-Martin 1") == n("St Martin 1")


def test_page_meteo_courchevel():
    m = domaine.analyser_meteo(lire("l3v_meteo_courchevel.html"))
    assert m["neige_bas"]["cm"] == 39 and m["neige_haut"]["cm"] == 96
    assert m["derniere_chute"]["date"] == "2026-11-26"
    assert m["qualite"] is None                  # « Non définie » n'est pas une qualité
    assert m["bulletin"] and "journée" in m["bulletin"]


@pytest.fixture(scope="module")
def courchevel():
    return domaine.analyser_ouverture(lire("l3v_ouvertures_courchevel.html"))


def test_page_ouverture_comptes(courchevel):
    lifts = [e for e in courchevel if e["genre"] == "remontee"]
    pistes = [e for e in courchevel if e["genre"] == "piste"]
    assert len(lifts) == 57 and sum(e["etat"] == "ouvert" for e in lifts) == 27
    assert len(pistes) == 115 and sum(e["etat"] == "ouvert" for e in pistes) == 57
    assert {e["couleur"] for e in pistes} == {"verte", "bleue", "rouge", "noire"}
    assert any(e["damee"] for e in pistes)
    assert not any("uniquement" in e["nom"] or "prévue" in e["nom"] for e in courchevel)   # messages exclus du nom


def test_rapprochement_osm(courchevel):
    osm = domaine.charger_osm()
    elems = [{**e, "stations": {"courchevel"}, "secteur": "courchevel"} for e in courchevel]
    r = domaine.rapprocher(elems, osm)
    assert len(r["rapproches"]) / len(elems) > 0.7
    obj, _ = domaine.assembler({}, {"courchevel": courchevel}, osm, None, datetime(2026, 12, 10, tzinfo=config.PARIS))
    ids_rapproches = set(r["remontees"]) | set(r["pistes"])
    for i, etat in obj["remontees"].items():      # non rapproché : inconnu, jamais ferme
        if i not in ids_rapproches:
            assert etat == "inconnu"
    for i, p in obj["pistes"].items():
        if i not in ids_rapproches:
            assert p["etat"] == "inconnu"
    assert obj["stations"]["courchevel"]["remontees"] == {"ouvertes": 27, "prevues": 0, "total": 57}


def _piste(id_, station, couleur):
    return {"id": id_, "nom": "Marmottes", "cles": domaine.cles("Marmottes", remontee=False),
            "station": station, "couleur": couleur}


def test_homonymes_dans_la_bonne_station():
    osm = {"remontee": [], "piste": [_piste("aaaaaaaaaa", "courchevel", "rouge"),
                                     _piste("bbbbbbbbbb", "menuires", "rouge"),
                                     _piste("cccccccccc", "menuires", "bleue")]}
    el = [{"genre": "piste", "nom": "Marmottes", "couleur": "rouge", "etat": "ouvert", "damee": True,
           "stations": {"menuires"}, "secteur": "menuires"}]
    assert set(domaine.rapprocher(el, osm)["pistes"]) == {"bbbbbbbbbb"}   # ni Courchevel, ni l'autre couleur


def test_troncons_du_meme_nom_recoivent_tous_l_etat():
    c = domaine.cles("Forêt", remontee=False)
    osm = {"remontee": [], "piste": [{"id": f"t{i}" * 5, "nom": "Forêt", "cles": c, "station": "meribel",
                                       "couleur": "verte"} for i in range(3)]}
    el = [{"genre": "piste", "nom": "Forêt", "couleur": "verte", "etat": "ouvert", "damee": False,
           "stations": {"meribel"}, "secteur": "meribel"}]
    assert len(domaine.rapprocher(el, osm)["pistes"]) == 3


# --- modèles mondiaux, J0 à J+15 ------------------------------------------------------------

MAINTENANT = datetime(2026, 12, 11, 12, tzinfo=config.PARIS)


def _mondiaux(**modeles):
    """Cinq points identiques : {nom du modèle: (jours connus, mm par heure, sans quelles variables)}."""
    debut = datetime(2026, 12, 11)
    n = 24 * (config.JOURS_FRISE + 1)
    h = {"time": [(debut + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(n)]}
    for nom, m in longue.MODELES.items():
        jours, mm, sans = modeles.get(nom.replace(" ", "_"), (0, 0, ()))
        for cle, var in openmeteo.VARIABLES.items():
            v = mm if cle == "precip_mm" else 1.0
            h[f"{var}_{m}"] = [None if cle in sans or i >= 24 * jours else v for i in range(n)]
    return [{"hourly": h} for _ in config.STATIONS]


def test_modeles_mondiaux_chacun_avec_ses_jours():
    obj, avert = longue.assembler(_mondiaux(ECMWF=(16, 0.5, ()), GFS=(16, 0.1, ()), GEM=(10, 0.2, ())), MAINTENANT)
    assert list(obj["jours"]) == ["ECMWF", "GFS", "GEM"]
    assert len(obj["jours"]["ECMWF"]) == 16 and obj["jours"]["GEM"][-1] == "2026-12-20"
    assert obj["dernier_jour"] == "2026-12-26" and [p["station"] for p in obj["points"]] == [s.id for s in config.STATIONS]
    assert obj["points"][0]["modeles"]["GFS"]["precip_mm"][0] == 0.1
    assert sorted(avert) == sorted(f"modèle absent : {n}" for n in ("ECMWF IA", "GFS IA", "JMA"))


def test_modeles_mondiaux_la_neige_ne_s_emprunte_jamais():
    """Un modèle sans rayonnement prend celui d'un autre. Un modèle sans précipitations disparaît."""
    obj, _ = longue.assembler(_mondiaux(ECMWF=(16, 0.5, ()), GFS_IA=(16, 0.2, ("dni", "diffus", "global")), JMA=(16, 0.3, ("precip_mm",))), MAINTENANT)
    assert list(obj["jours"]) == ["ECMWF", "GFS IA"]
    assert obj["points"][0]["modeles"]["GFS IA"]["dni"][0] == 1.0


def test_modeles_mondiaux_trop_peu():
    with pytest.raises(_http.ErreurSource):
        longue.assembler(_mondiaux(ECMWF=(16, 0.5, ())), MAINTENANT)
    obj, avert = longue.assembler(_mondiaux(ECMWF=(16, 0.5, ()), GFS=(9, 0.1, ())), MAINTENANT)
    assert obj["dernier_jour"] == "2026-12-19" and any("s'arrêtent" in a for a in avert)


# --- scénarios à quinze jours ---------------------------------------------------------------

def _ensemble(mm, membres, heures=240):
    """Réponse d'un modèle pour dix jours : le scénario k voit tomber k × mm par heure."""
    debut = datetime(2026, 12, 17)
    h = {"time": [(debut + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(240)]}
    for k in range(membres):
        for cle, var in longue.VARIABLES.items():
            h[var + (f"_member{k:02d}" if k else "")] = [(mm * k if cle == "precip_mm" else 1.0) if i < heures else None for i in range(240)]
    return {"hourly": h}


def test_scenarios_un_seul_point_pour_le_domaine():
    """Comme en vrai : l'européen s'arrête au petit matin du dernier jour, l'américain va au bout."""
    obj, avert = longue.assembler_scenarios({"ECMWF": _ensemble(0.1, 3, heures=9 * 24 + 4), "GFS": _ensemble(0.2, 2)}, MAINTENANT)
    assert list(obj["jours"]) == ["ECMWF/00", "ECMWF/01", "ECMWF/02", "GFS/00", "GFS/01"] and avert == []
    assert obj["jours"]["ECMWF/01"][-1] == "2026-12-25" and obj["jours"]["GFS/01"][-1] == obj["dernier_jour"] == "2026-12-26"
    (p,) = obj["points"]
    assert p["station"] is None and p["modeles"]["ECMWF/02"]["precip_mm"][0] == pytest.approx(0.2) and set(p["modeles"]["GFS/00"]) == set(longue.VARIABLES)


def test_scenarios_un_modele_manque():
    obj, avert = longue.assembler_scenarios({"GFS": _ensemble(0.2, 2)}, MAINTENANT)
    assert len(obj["jours"]) == 2 and avert == ["scénarios absents : ECMWF"]


def test_sans_scenarios_les_six_modeles_prennent_le_relais(monkeypatch, tmp_path):
    async def refus(*_):
        raise _http.Refus("refus du serveur (HTTP 403)")

    async def six(*_):
        return longue.assembler(_mondiaux(ECMWF=(16, 0.5, ()), GFS=(16, 0.1, ())), MAINTENANT)

    monkeypatch.setattr(config, "CACHE", tmp_path)
    monkeypatch.setattr(longue, "_scenarios", refus)
    monkeypatch.setattr(longue, "_six_modeles", six)
    etat = asyncio.run(longue.collecter(None))
    assert etat["degrade"] and etat["avertissements"][0] == "scénarios indisponibles (refus du serveur (HTTP 403)), remplacés par 2 modèles seuls"
    assert list(json.loads((tmp_path / "longue.json").read_text())["jours"]) == ["ECMWF", "GFS"]


# --- prévision saisonnière ------------------------------------------------------------------

def _saison(membres=51, connus=180):
    d = {"time": [(date(2026, 12, 11) + timedelta(k)).isoformat() for k in range(180)]}
    for m in range(membres):
        d["precipitation_sum" + (f"_member{m:02d}" if m else "")] = [4.0 if k < connus else None for k in range(180)]
    bloc = lambda *lignes: dict(zip(("time", *saison.STATISTIQUES.split(",")), map(list, zip(*lignes))))
    return {"daily": d, "weekly": bloc(("2026-12-07", 20.0, -10.0, 1.0), ("2026-12-14", None, None, None)),
            "monthly": bloc(("2026-12-01", 90.0, -10.0, 1.5), ("2027-02-01", 120.0, 20.0, None))}


def test_saison_la_normale_est_la_moyenne_moins_l_ecart():
    o = saison.assembler(_saison(connus=170), MAINTENANT)
    assert len(o["membres"]) == 51 and len(o["membres"][0]) == 170 and o["premier_jour"] == "2026-12-11"
    assert o["normales"] == [{"du": "2026-12-07", "au": "2026-12-13", "mm": 30.0, "ecart_t": 1.0}, {"du": "2026-12-01", "au": "2026-12-31", "mm": 100.0, "ecart_t": 1.5},
                             {"du": "2027-02-01", "au": "2027-02-28", "mm": 100.0, "ecart_t": None}]


@pytest.mark.parametrize("trop_peu", [dict(membres=10), dict(connus=5)])
def test_saison_incomplete(trop_peu):
    with pytest.raises(_http.ErreurSource):
        saison.assembler(_saison(**trop_peu), MAINTENANT)


# --- indices du climat ----------------------------------------------------------------------

def _gefs(dates, membres=31, valeur=lambda m, j: 0.1 * m - j):
    lignes = ["member,time,valid_time,lead,ao_index"]
    for d in dates:
        for j in range(16):
            for m in range(membres):
                lignes.append(f"{m},{d},{(datetime.fromisoformat(d) + timedelta(days=j)).date()},{j},{valeur(m, j):.3f}")
    return "\n".join(lignes)


def test_oscillation_arctique_derniere_prevision_seulement():
    obj = indices.lire_gefs(_gefs(["2026-12-09", "2026-12-10"]))
    assert obj["date"] == "2026-12-10" and len(obj["jours"]) == 16 and obj["jours"][-1] == "2026-12-25"
    assert len(obj["membres"]) == 31 and obj["membres"][10][2] == -1.0


def test_oscillation_arctique_trop_peu_de_scenarios():
    with pytest.raises(_http.ErreurSource):
        indices.lire_gefs(_gefs(["2026-12-10"], membres=8))
    with pytest.raises(_http.ErreurSource):
        indices.lire_gefs("member,time,valid_time,ao_index\n")


def test_el_nino():
    lignes = ["SEAS  YR   TOTAL   ANOM"] + [f"{s} {a}  27.10  {0.01 * k:.2f}" for a in range(2000, 2012) for k, s in enumerate(indices.SAISONS)]
    table = indices.lire_oni("\n".join(reversed(lignes)))
    assert table[0] == {"saison": "DJF", "annee": 2000, "ecart": 0.0} and table[-1] == {"saison": "NDJ", "annee": 2011, "ecart": 0.11}
    with pytest.raises(_http.ErreurSource):
        indices.lire_oni("<html>page d'erreur</html>")


# --- écriture atomique ---------------------------------------------------------------------

def test_ecriture_atomique(tmp_path):
    f = tmp_path / "x.json"
    _http.ecrire_json(f, {"a": "é"})
    assert json.loads(f.read_text(encoding="utf-8")) == {"a": "é"}
    with pytest.raises(ValueError):
        _http.ecrire_json(f, {"a": float("nan")})      # échec : l'ancien fichier reste, aucun reste temporaire
    assert json.loads(f.read_text(encoding="utf-8")) == {"a": "é"}
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_derniere_chute_incoherente_ignoree():
    """Cas réel des Menuires : le cumul de la saison saisi à la place de la dernière chute."""
    def page(cumul, chute):
        ligne = lambda nom, v: "<tr><th>" + nom + "</th>" + "".join(f"<td>{x} cm</td>" for x in v) + "</tr>"
        return ('<table class="weather__report-table"><tr><th class="weather__report-title"></th>'
                '<th class="weather__report-title">Les Menuires <span>1850m</span></th>'
                '<th class="weather__report-title">Pointe de la Masse <span>2800m</span></th></tr>'
                + ligne("Cumul de neige", cumul) + ligne("Dernière chute de neige 27/11/2026", chute) + "</table>")
    faux = domaine.analyser_meteo(page((16, 54), (83, 182)))
    assert faux["derniere_chute"] is None and faux["neige_haut"] == {"alt": 2800, "cm": 54}
    vrai = domaine.analyser_meteo(page((39, 96), (6, 10)))
    assert vrai["derniere_chute"] == {"date": "2026-11-27", "cm_bas": 6, "cm_haut": 10}


def test_refus_dit_quelle_limite():
    """Un 429 d'Open-Meteo dit quelle limite d'appels est atteinte ; sans raison lisible, le message reste simple."""
    url = "https://api.open-meteo.com/v1/forecast"
    requete = httpx.Request("GET", url)
    jour = httpx.Response(429, json={"error": True, "reason": "Daily API request limit exceeded. Please try again tomorrow."}, request=requete)
    with pytest.raises(_http.Refus, match=r"^refus du serveur \(HTTP 429\) sur api\.open-meteo\.com, limite d'appels du jour atteinte$"):
        _http._verifier(jour, url)
    for muet in (httpx.Response(429, text="trop", request=requete), httpx.Response(403, json={"reason": "Daily"}, request=requete)):
        with pytest.raises(_http.Refus, match=r"\(HTTP 4\d\d\) sur api\.open-meteo\.com$"):
            _http._verifier(muet, url)
