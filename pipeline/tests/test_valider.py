"""Le contrôle avant publication doit refuser ce qui est dangereux. On le lui présente, il doit dire non."""
import copy
import datetime as dt
import json

import pytest
from powmax.config import HEURES_CRENEAUX, JOURS_PREVISION, PARIS
from powmax.valider import Rapport, _annexe, controler_acces, controler_bulletin, controler_conditions, controler_faces, controler_batiments, controler_forets, controler_routes, controler_tendance, controler_zones

N = JOURS_PREVISION * len(HEURES_CRENEAUX)
JOURS = [(dt.datetime.now(PARIS).date() + dt.timedelta(d)).isoformat() for d in range(JOURS_PREVISION)]
FACE = {"id": "f", "pente_p90": 33.0, "orientation": "N", "station": "meribel", "alt_min": 2000, "alt_max": 2400}
MAINTENANT = dt.datetime.now(PARIS)


def bulletin(etat="a_jour", niveau=2, versants=("N", "NE", "E"), paliers=None):
    p = paliers or [{"de": None, "a": None, "matin": niveau, "apres_midi": niveau}]
    fort = max(max(x["matin"], x["apres_midi"]) for x in p)
    return {"etat": etat, "valide_jusqu_a": (MAINTENANT + dt.timedelta(hours=18)).isoformat(),
            "jours": [{"date": j, "niveau_max": fort, "officiel": etat == "a_jour" and k < 2, "orientations": list(versants), "paliers": copy.deepcopy(p)} for k, j in enumerate(JOURS)]}


def conditions(**jour):
    base = dict(conseil="favorable", score=70, meilleure_heure=11, niveau_bera=2, bera_officiel=True, facteurs=[], resume="Neige froide à l'ombre.")
    base.update(jour)
    base.setdefault("pente_limite", {1: None, 2: 40, 3: 35, 4: 30, 5: 0}[base["niveau_bera"]])
    return {"genere_le": MAINTENANT.isoformat(), "jours": JOURS, "heures": list(HEURES_CRENEAUX), "faces": {"f": {"q": [70] * N, "n": ["froide"] * N, "d": [30] * N, "jours": [{"date": j, **copy.deepcopy(base)} for j in JOURS]}}}


def erreurs(c, b=None, **face):
    r = Rapport()
    controler_conditions(c, {"f": {**FACE, **face}}, b or bulletin(), r)
    return r.erreurs


def test_cas_sain_accepte():
    assert erreurs(conditions()) == []


@pytest.mark.parametrize("niveau,pente", [(2, 40), (2, 45), (3, 35), (3, 41), (4, 30), (5, 22)])
@pytest.mark.parametrize("conseil", ["favorable", "prudence"])
def test_reduction_elementaire(niveau, pente, conseil):
    assert any("à éviter" in e for e in erreurs(conditions(niveau_bera=niveau, conseil=conseil), bulletin(niveau=niveau), pente_p90=pente))


@pytest.mark.parametrize("niveau,pente", [(1, 45), (2, 39), (3, 34), (4, 29)])
def test_sous_le_seuil_accepte(niveau, pente):
    assert erreurs(conditions(niveau_bera=niveau, conseil="prudence"), bulletin(niveau=niveau), pente_p90=pente) == []


def test_risque_4_concerne_tous_les_versants():
    assert erreurs(conditions(niveau_bera=4, conseil="prudence"), bulletin(niveau=4, versants=("N",)), pente_p90=32, orientation="S")


@pytest.mark.parametrize("niveau,limite", [(3, None), (4, 35), (4, None), (5, 30)])
def test_pente_limite_trop_permissive(niveau, limite):
    e = erreurs(conditions(niveau_bera=niveau, conseil="a_eviter", score=0, pente_limite=limite), bulletin(niveau=niveau))
    assert any("pente limite" in x for x in e)


def test_danger_eleve_jamais_recommande():
    c = conditions(conseil="prudence")
    c["faces"]["f"]["d"] = [65] * N
    assert any("danger ≥ 60" in e for e in erreurs(c))


def test_favorable_interdit_si_danger_monte_dans_la_journee():
    c = conditions()
    c["faces"]["f"]["d"] = [30, 35, 50, 72] * JOURS_PREVISION
    assert any("favorable" in e for e in erreurs(c))


def test_meilleure_heure_jamais_au_moment_dangereux():
    c = conditions(conseil="prudence", meilleure_heure=15)
    c["faces"]["f"]["d"] = [30, 35, 50, 72] * JOURS_PREVISION
    assert any("meilleure heure" in e for e in erreurs(c))


def test_face_a_eviter_non_classee():
    assert any("classée" in e for e in erreurs(conditions(conseil="a_eviter", score=80)))


@pytest.mark.parametrize("etat", ["perime", "absent"])
def test_sans_bulletin_prudence_forcee(etat):
    e = erreurs(conditions(niveau_bera=2), bulletin(etat=etat), pente_p90=33)
    assert any("niveau supposé" in x for x in e) and any("sans bulletin" in x for x in e)


@pytest.mark.parametrize("texte", ["Pente sûre ce matin.", "Vous pouvez y aller sans risque.", "Aucun danger ici.", "Itinéraire sans danger"])
def test_mots_interdits(texte):
    assert any("interdite" in e for e in erreurs(conditions(resume=texte)))


@pytest.mark.parametrize("texte", ["Neige posée sur une croûte, à confirmer sur place.", "Vent mesuré à 40 km/h, assurez vos appuis.", "Risque 3 sur 5."])
def test_mots_permis(texte):
    assert erreurs(conditions(resume=texte)) == []


def test_donnees_de_demonstration_refusees():
    assert erreurs({**conditions(), "maquette": True})


def test_donnees_de_la_veille_refusees():
    c = conditions()
    c["jours"] = [(dt.date.fromisoformat(j) - dt.timedelta(1)).isoformat() for j in JOURS]
    for k, j in enumerate(c["faces"]["f"]["jours"]):
        j["date"] = c["jours"][k]
    assert any("pas aujourd'hui" in e for e in erreurs(c))


def test_trace_calcule_doit_se_declarer():
    option = dict(remontees=[], segments=[{}], etapes=["x"], origine="calcule", avertissements=[], montee_a_pied_m=0, pente_max_approche=20, pente_max_descente=30)
    r = Rapport()
    controler_acces({"f": {"options": [option]}}, {"f": FACE}, None, r)
    assert any("non vérifié" in e for e in r.erreurs)


def test_trace_doit_annoncer_ses_pentes():
    option = dict(remontees=[], segments=[{}], etapes=["x"], origine="documente", avertissements=[], montee_a_pied_m=0, pente_max_approche=20)
    r = Rapport()
    controler_acces({"f": {"options": [option]}}, {"f": FACE}, None, r)
    assert any("pentes du trajet" in e for e in r.erreurs)


# ───────────────────────── le niveau vient du bulletin, pas du modèle ─────────────────────────

PALIERS = [{"de": None, "a": 1800, "matin": 2, "apres_midi": 2}, {"de": 1800, "a": None, "matin": 2, "apres_midi": 3}]


def test_niveau_jamais_sous_celui_du_bulletin():
    assert any("le bulletin dit 3" in e for e in erreurs(conditions(niveau_bera=2), bulletin(niveau=3)))
    assert erreurs(conditions(niveau_bera=3, conseil="prudence"), bulletin(niveau=2)) == []      # plus prudent : permis


@pytest.mark.parametrize("bas,haut,niveau", [(1500, 1650, 2), (1500, 1720, 3), (1600, 2200, 3), (2000, 2500, 3)])
def test_niveau_selon_l_altitude(bas, haut, niveau):
    """La limite entre deux paliers n'est pas un trait : à 100 m près, on prend le plus fort."""
    e = erreurs(conditions(niveau_bera=2, conseil="prudence"), bulletin(paliers=PALIERS), alt_min=bas, alt_max=haut)
    assert any("le bulletin dit" in x for x in e) == (niveau > 2)


def test_pente_limite_selon_le_versant():
    """Hors des versants du bulletin, la méthode retire un degré, pas deux, et plus rien dès le niveau 4."""
    sud = lambda **kw: erreurs(conditions(conseil="prudence", **kw), bulletin(niveau=kw["niveau_bera"], versants=("N",)), orientation="S")
    assert sud(niveau_bera=2, pente_limite=None) == []
    assert sud(niveau_bera=3, pente_limite=40) == []
    assert any("pente limite" in x for x in sud(niveau_bera=3, pente_limite=None))
    assert any("pente limite" in x for x in erreurs(conditions(niveau_bera=2, pente_limite=None)))


@pytest.mark.parametrize("danger", [40, 55])
def test_favorable_seulement_sous_40(danger):
    c = conditions()
    c["faces"]["f"]["d"] = [30, 35, danger, 30] * JOURS_PREVISION
    assert any("favorable" in e for e in erreurs(c))


@pytest.mark.parametrize("genere", [None, "hier", (MAINTENANT - dt.timedelta(hours=30)).isoformat(), (MAINTENANT + dt.timedelta(hours=2)).isoformat()])
def test_conditions_sans_heure_ou_trop_vieilles(genere):
    assert any("calcul" in e for e in erreurs({**conditions(), "genere_le": genere}))


def test_trop_de_faces_sans_conditions():
    r = Rapport()
    controler_conditions(conditions(), {f"f{i or ''}": FACE for i in range(10)}, bulletin(), r)
    assert any("sans conditions" in e for e in r.erreurs)


# ───────────────────────── bulletin ─────────────────────────

def verdict(b):
    r = Rapport()
    controler_bulletin(b, r)
    return r.erreurs


def test_bulletin_sain():
    assert verdict(bulletin()) == []
    assert verdict(bulletin(etat="perime", niveau=3)) == []


def test_bulletin_incoherent():
    b = bulletin()
    b["jours"][0]["niveau_max"] = 1
    assert any("dans le détail" in e for e in verdict(b))
    b = bulletin()
    b["jours"][1]["paliers"] = []
    assert any("niveaux par altitude" in e for e in verdict(b))


def test_bulletin_perime_jamais_officiel_ni_sous_3():
    assert verdict(bulletin(etat="perime", niveau=2))
    b = bulletin(etat="absent", niveau=3)
    b["jours"][0]["officiel"] = True
    assert verdict(b)


@pytest.mark.parametrize("fin", [None, (MAINTENANT - dt.timedelta(hours=1)).isoformat()])
def test_bulletin_a_jour_mais_termine(fin):
    assert any("validité" in e for e in verdict({**bulletin(), "valide_jusqu_a": fin}))


def test_bulletin_a_jour_sans_jour_officiel():
    b = bulletin()
    for j in b["jours"]:
        j["officiel"] = False
    assert any("sans couvrir" in e for e in verdict(b))


# ───────────────────────── accès et zones interdites ─────────────────────────

OPTION = dict(remontees=[], segments=[{"type": "montee", "pente_max": 24}], etapes=["x"], origine="documente", avertissements=[], montee_a_pied_m=0,
              pente_max_approche=24, pente_max_descente=30, domine_par=[], engage=False)


def erreurs_acces(face=FACE, **champs):
    r = Rapport()
    controler_acces({"f": {"options": [{**OPTION, **champs}]}}, {"f": face}, None, r)
    return r.erreurs


def test_acces_sain():
    assert erreurs_acces() == []
    assert erreurs_acces(domine_par=[{"face": "f", "m": 120}]) == []


def test_aucun_acces_vers_une_face_interdite():
    assert any("interdit" in e for e in erreurs_acces({**FACE, "interdite": "Réserve naturelle"}))


def test_acces_doit_dire_ce_qui_le_domine():
    assert any("dominent" in e for e in erreurs_acces(domine_par=None))
    assert any("dominent" in e for e in erreurs_acces(domine_par=[{"face": "disparue", "m": 80}]))


def test_acces_doit_dire_s_il_est_engage():
    assert erreurs_acces(engage=True) == []
    assert any("engagé" in e for e in erreurs_acces(engage=None))


def test_pente_d_approche_honnete():
    assert any("un passage à" in e for e in erreurs_acces(pente_max_approche=15))


def test_face_sans_statut_d_interdiction():
    r = Rapport()
    controler_faces({"features": [{"properties": {**FACE, "horizon": [0] * 36, "nom": "x", "centre": [6.6, 45.3], "entree": [0, 0, 2], "sortie": [0, 0, 1]}}]}, r)
    assert any("interdit" in e for e in r.erreurs)


def test_zone_interdite_sans_texte():
    r = Rapport()
    controler_zones({"features": [{"properties": {"nom": "Essai", "regle": "ski hors piste interdit"}}]}, r)
    assert r.erreurs


# ───────────── la tendance ─────────────

def tendance(**champs):
    periode = dict(du="2027-01-01", au="2027-01-31", normale=dict(p10=30, p50=90, p90=190), verdict="plus", verdict_hivers="plus", modele=None, au_dessus=5, hivers=[dict(hiver=f"{a}-00", cm=100) for a in range(6)])
    return dict(periodes=[periode | champs], manteau=None, enso=None, ao=None)


MODELE = dict(p10=40, p50=110, p90=230, part=70, ecart_t=1.2, scenarios=51)


def erreurs_tendance(t):
    r = Rapport()
    controler_tendance(t, r)
    return r.erreurs


def test_tendance_saine():
    assert erreurs_tendance(tendance()) == []
    assert erreurs_tendance(tendance(modele=MODELE, hivers=[], au_dessus=0, verdict_hivers=None)) == []    # la prévision saisonnière seule


@pytest.mark.parametrize("champs", [
    dict(verdict_hivers=None), dict(modele=MODELE, verdict=None),                # un verdict sans preuve, une preuve sans verdict
    dict(modele=MODELE | dict(p10=120)), dict(modele=MODELE | dict(scenarios=4)), dict(modele=MODELE | dict(part=140)), dict(modele=MODELE | dict(ecart_t=30.0)),
    dict(verdict="sûr"), dict(normale=dict(p10=90, p50=30, p90=190)), dict(au_dessus=7), dict(au="2026-12-01"),
    dict(hivers=[dict(hiver="1965-66", cm=100)] * 3, au_dessus=3),             # trois hivers ne suffisent pas
])
def test_tendance_refusee(champs):
    assert erreurs_tendance(tendance(**champs))


def test_annexe_fausse_se_retire_sans_bloquer(tmp_path):
    for contenu, retire in ((tendance(), False), (tendance(verdict="sûr"), True), ({"periodes": None}, True)):
        (tmp_path / "tendance.json").write_text(json.dumps(contenu))
        r = Rapport()
        _annexe(tmp_path, "tendance.json", controler_tendance, r)
        assert ("tendance.json" in r.a_retirer) == retire and r.erreurs == []
    r = Rapport()
    _annexe(tmp_path, "frise.json", controler_tendance, r)                      # absente : un simple avertissement
    assert not r.a_retirer and not r.erreurs and r.avertissements


def test_forets_mal_formees_avertissent_sans_bloquer():
    r = Rapport()
    controler_forets({"origine": [6.44, 45.19], "pas": 2e-5, "fermees": [[[0, 0, 5, 0, 0, 5]]], "ouvertes": []}, r)
    assert not r.erreurs and not r.avertissements
    r = Rapport()
    controler_forets({"origine": [6.44, 45.19], "pas": 2e-5, "fermees": [[[0, 0, 1.5]]], "ouvertes": []}, r)
    assert not r.erreurs and r.avertissements


def test_batiments_mal_formes_avertissent_sans_bloquer():
    r = Rapport()
    controler_batiments({"origine": [6.44, 45.19], "pas": 5e-6, "hauteurs": [6.5], "contours": [[[0, 0, 5, 0, 0, 5]]]}, r)
    assert not r.erreurs and not r.avertissements
    r = Rapport()
    controler_batiments({"origine": [6.44, 45.19], "pas": 5e-6, "hauteurs": [6.5, 300], "contours": [[[0, 0, 5, 0, 0, 5]]]}, r)
    assert not r.erreurs and r.avertissements


def test_routes_mal_formees_avertissent_sans_bloquer():
    r = Rapport()
    controler_routes({"origine": [6.44, 45.19], "pas": 1e-5, "largeurs": [5.5], "traces": [[0, 0, 5, 0]]}, r)
    assert not r.erreurs and not r.avertissements
    r = Rapport()
    controler_routes({"origine": [6.44, 45.19], "pas": 1e-5, "largeurs": [5.5, 6], "traces": [[0, 0, 5, 0], [1, 2, 3]]}, r)
    assert not r.erreurs and r.avertissements
