"""Tests du modèle de neige et de danger : cas d'école du skill nivologie-3vallees, invariants, données réelles."""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pytest

from powmax.config import CACHE, HEURES_CRENEAUX, ORIENTATIONS, PARIS, STATIONS
from powmax.modele import calcul, chute, danger, entrees, frise, manteau, qualite, soleil, tendance
from powmax.modele.meteo import Meteo, part_neige, thermometre_mouille
from powmax.valider import MOTS_INTERDITS, Rapport, controler_frise, controler_tendance

NH = len(HEURES_CRENEAUX)
ID_O = {o: i for i, o in enumerate(ORIENTATIONS)}


# ───────────────────────── fabrique d'entrées ─────────────────────────

def fabriquer(maintenant="2026-12-10T08:00", t=lambda h: -8.0, pluie=lambda h: 0.0, vent=lambda h: 10.0, direction=270.0,
              nuages=lambda h: 0.0, hr=lambda h: 60.0, hauteur=150.0, bera=..., faces=None, gradient=0.0065):
    """Entrées complètes au format de donnees/cache. Les fonctions reçoivent l'heure relative à `maintenant`
    (négative = passé). t = température à 2 300 m."""
    m0 = dt.datetime.fromisoformat(maintenant)
    debut = dt.datetime.combine(m0.date() - dt.timedelta(30), dt.time())
    locaux = [debut + dt.timedelta(hours=i) for i in range(37 * 24)]
    rel = [(x - m0).total_seconds() / 3600 for x in locaux]
    utc = np.array([np.datetime64(x.replace(tzinfo=PARIS).astimezone(dt.timezone.utc).replace(tzinfo=None), "s") for x in locaux])
    ht, _ = soleil.position(utc - np.timedelta64(30, "m"), 6.58, 45.33)
    neb = np.array([nuages(h) for h in rel])
    clair = np.clip(1 - neb / 100, 0, 1)
    dni = np.where(ht > 2, 800.0, 0) * clair
    diffus = np.where(ht > 0, 60 + 1.2 * neb, 0) * np.clip(np.sin(np.radians(np.maximum(ht, 0))) * 2, 0, 1)
    glob = dni * np.sin(np.radians(np.maximum(ht, 0))) + diffus
    base = np.array([t(h) for h in rel])
    at = lambda z: base + (2300 - z) * gradient
    p = [float(pluie(h)) for h in rel]
    v = [float(vent(h)) for h in rel]
    cst = lambda x: [float(x)] * len(rel)
    points = []
    for s in STATIONS:
        for niv, z in zip(("bas", "milieu", "haut"), s.niveaux):
            points.append(dict(station=s.id, niveau=niv, alt=z, lon=s.meteo[0], lat=s.meteo[1], serie=dict(
                t=at(z).tolist(), hr=[float(hr(h)) for h in rel], precip_mm=p, vent_kmh=[x * 0.6 for x in v], rafales_kmh=[x * 1.4 for x in v],
                vent_dir=cst(direction), nebulosite=neb.tolist(), dni=dni.tolist(), diffus=diffus.tolist(), **{"global": glob.tolist()},
                iso0=(2300 + base / gradient).clip(0, 5000).tolist(), vent700_kmh=v, dir700=cst(direction), t700=at(3030).tolist(), z700=cst(3030),
                t850=at(1480).tolist(), z850=cst(1480)), modeles={n: dict(t=at(z).tolist(), precip_mm=p) for n in ("AROME", "ARPEGE", "ICON", "ECMWF")}))
    recu = m0.replace(tzinfo=PARIS)
    meteo = dict(recupere_le=recu.isoformat(), temps=[x.strftime("%Y-%m-%dT%H:%M") for x in locaux], maintenant=30 * 24 + m0.hour, points=points)
    alts = list(range(1200, 3601, 300))
    tab = lambda x: {str(a): {o: x for o in ORIENTATIONS} for a in alts}
    s2m = dict(date=(m0.date() - dt.timedelta(1)).isoformat(), altitudes=alts, orientations=list(ORIENTATIONS), pentes=[20, 40],
               hauteur_cm={"20": tab(hauteur), "40": tab(hauteur)}, plat_cm={str(a): hauteur for a in alts})
    if bera is ...:
        bera = bulletin(m0, 2)
    return entrees.Entrees(meteo, bera, s2m, {}, [entrees.completer_face(f) for f in (faces or [face(o) for o in ORIENTATIONS])], recu)


def bulletin(m0, niveau, apm=None, versants=ORIENTATIONS, jours=7, paliers=None):
    m0 = dt.datetime.fromisoformat(m0) if isinstance(m0, str) else m0
    pal = paliers or [dict(de=None, a=None, matin=niveau, apres_midi=apm or niveau)]
    js = {(m0.date() + dt.timedelta(d)).isoformat(): dict(niveau_max=max(max(p["matin"], p["apres_midi"]) for p in pal), orientations=list(versants), commentaire=None, paliers=pal) for d in range(jours)}
    fin = dt.datetime.combine(m0.date() + dt.timedelta(jours), dt.time(18), PARIS)
    return dict(etat="a_jour", source="Météo-France", url="", emis_le=m0.replace(tzinfo=PARIS).isoformat(), debut=None, fin=fin.isoformat(), jours=js,
                textes={}, situations=[], xml=None)


def face(orient="N", p90=33.0, bas=2100, haut=2600, station="courchevel", **kw):
    return dict(id=kw.pop("id", f"{orient}-{p90}-{bas}"), nom=f"Face {orient}", station=station, secteur="Essai", orientation=orient, orientation_deg=ID_O[orient] * 45,
                alt_min=bas, alt_max=haut, alt_moy=(bas + haut) / 2, denivele=haut - bas, pente_moy=p90 - 5, pente_p90=p90, pente_max=p90 + 4, horizon=[4.0] * 36, **kw)


def lancer(**kw):
    d = {}
    s = calcul.calculer_tout(fabriquer(**kw), d)
    d["T"] = d["grille"]["type"].reshape(7 * NH, *d["forme"])
    d["Q"] = d["grille"]["q"].reshape(7 * NH, *d["forme"])
    return s, d


A = {a: i for i, a in enumerate(calcul.ALTITUDES)}
chute40 = lambda h: 4.0 if -14 <= h < -6 else 0.0        # ~40 cm tombés dans la nuit, à −8 °C


# ───────────────────────── les huit cas d'école ─────────────────────────

def test_cas1_poudreuse_partout():
    s, d = lancer(pluie=chute40, nuages=lambda h: 100 if h < -3 else 40, hr=lambda h: 95 if -15 < h < -5 else 70, t=lambda h: -8)
    t, q = d["T"][0], d["Q"][0]
    for a in (2200, 2400, 2600):
        assert (t[:, A[a]] == qualite.POUDREUSE).all(), a
        assert (q[:, A[a]] >= 85).all(), a


def test_cas2_vent_d_ouest():
    # 80 km/h à 700 hPa, soit une soixantaine sur les pentes à 2 800 m
    vente = lambda h: 80.0 if -12 <= h <= 2 else 10.0
    _, calme = lancer(pluie=chute40)
    s, d = lancer(pluie=chute40, vent=vente, direction=270)
    c, a = 0, A[2800]
    e, o = d["T"][c, :, a, ID_O["E"]], d["T"][c, :, a, ID_O["O"]]
    assert (e == qualite.VENTEE).all()
    assert np.isin(o, (qualite.VENTEE, qualite.DURE, qualite.CROUTE)).all()
    meuble = (d["grille"]["sim"]["frais"] + d["grille"]["sim"]["vieux"]).reshape(28, *d["forme"])
    assert (meuble[c, :, a, ID_O["O"]] < 0.6 * meuble[c, :, a, ID_O["E"]]).all()     # l'ouest est décapé
    ip = calcul.PENTES.index(30)
    assert d["danger"][c, a, ID_O["E"], ip] > calme["danger"][c, a, ID_O["E"], ip]
    assert d["danger"][c, a, ID_O["E"], ip] > d["danger"][c, a, ID_O["O"], ip]


def test_cas3_printemps():
    # Cinq jours de grand beau fin mars : −6 °C la nuit, +4 °C l'après-midi à 2 300 m, après une chute fondue entre-temps
    temp = lambda h: -1 + 5 * np.sin((((h + 8) % 24) - 9) / 24 * 2 * np.pi)
    s, d = lancer(maintenant="2027-03-27T08:00", t=temp, hr=lambda h: 45, bera=bulletin("2027-03-27T08:00", 1), faces=[face("S"), face("N", bas=2300, haut=2900)])
    ia, ist = A[2400], 0
    sud = [qualite.TYPES[x] for x in d["T"][:NH, ist, ia, ID_O["S"]]]
    assert sud[0] in ("dure", "croute"), sud
    assert "printemps" in sud[1:3], sud
    assert sud[3] == "humide", sud
    assert d["T"][1, ist, A[2800], ID_O["N"]] == qualite.FROIDE


def test_cas4_pluie_puis_gel():
    # Pluie jusqu'à ~2 400 m pendant 10 h, puis grand froid : croûte partout en dessous
    temp = lambda h: 1.6 if -40 < h < -20 else -7.0
    s, d = lancer(t=temp, pluie=lambda h: 2.0 if -36 < h < -26 else 0, nuages=lambda h: 100, hr=lambda h: 98 if h < -20 else 70)
    for a in (1800, 2000, 2200):
        assert np.isin(d["T"][0, :, A[a]], (qualite.CROUTE, qualite.DURE)).all(), (a, d["T"][0, :, A[a]])
    assert not np.isin(d["T"][0, :, A[3000]], (qualite.CROUTE,)).any()


def test_cas5_debut_de_saison():
    s, d = lancer(hauteur=20)
    assert (d["T"][:4] == qualite.INSUFFISANTE).all()
    assert (d["Q"][:4] <= 10).all()
    for f in s["conditions"]["faces"].values():
        assert f["jours"][0]["conseil"] == "non_skiable" and f["jours"][0]["score"] == 0


def test_cas6_risque_4():
    fs = [face(o, p) for o in ORIENTATIONS for p in (22, 30, 33, 41)]
    s, d = lancer(bera=bulletin("2026-12-10T08:00", 4, versants=("N", "NE")), faces=fs)
    for f in fs:
        j = s["conditions"]["faces"][f["id"]]["jours"][0]
        assert (j["conseil"] == "a_eviter") == (f["pente_p90"] >= 30) or j["conseil"] == "a_eviter"
        if f["pente_p90"] >= 30:
            assert j["conseil"] == "a_eviter" and j["score"] == 0
    assert (d["danger"][:, :, :, 2:] >= 60).all()


@pytest.mark.parametrize("cas", ["absent", "perime", "fin_depassee", "aucun"])
def test_cas7_sans_bulletin(cas):
    b = bulletin("2026-12-10T08:00", 1, jours=1)
    if cas == "aucun":
        b = None
    elif cas == "fin_depassee":                       # l'état dit « à jour » mais le bulletin est terminé
        b["fin"] = "2026-12-10T06:00:00+01:00"
    else:
        b["etat"] = cas
        b["jours"] = {"2026-12-09": b["jours"]["2026-12-10"]} if cas == "perime" else {}
    fs = [face(o, p) for o in ORIENTATIONS for p in (25, 30, 34, 41)]
    s, _ = lancer(bera=b, faces=fs)
    assert s["bulletin"]["etat"] in ("absent", "perime")
    for f in fs:
        for j in s["conditions"]["faces"][f["id"]]["jours"]:
            assert j["niveau_bera"] >= 3 and not j["bera_officiel"]
            if f["pente_p90"] >= 30:
                assert j["conseil"] != "favorable"
    assert all(j["niveau_max"] >= 3 and not j["officiel"] for j in s["bulletin"]["jours"])


REEL = CACHE / "meteo.json"


def _reel():
    """Le 10 décembre 2026 : le cache tel que les collecteurs l'ont écrit. Ignoré si le cache a changé de jour."""
    if not REEL.exists():
        pytest.skip("pas de cache")
    recu = dt.datetime.fromisoformat(json.loads(REEL.read_text())["recupere_le"])
    if recu.date().isoformat() != "2026-12-10":
        pytest.skip("le cache ne porte plus sur le 10 décembre 2026")
    e = entrees.lire(recu)
    d = {}
    return calcul.calculer_tout(e, d), d, e


def test_cas8_dix_decembre_2026():
    s, d, e = _reel()
    T = d["grille"]["type"].reshape(28, *d["forme"])
    H = d["grille"]["h"].reshape(28, *d["forme"])
    n, sud = ID_O["N"], ID_O["S"]
    # Bulletin : vieille poudre en nord au-dessus de 2 000 m, en train d'être cartonnée en altitude
    assert np.isin(T[1, :, A[2400], n], (qualite.FROIDE, qualite.FRAICHE, qualite.VENTEE)).all()
    assert (T[1, :, A[3200], n] == qualite.VENTEE).mean() >= 0.6
    # « croûte … beaucoup plus haut en sud »
    assert np.isin(T[1, :, A[2400], sud], (qualite.CROUTE, qualite.DURE, qualite.FRAICHE)).all()
    assert np.mean(d["grille"]["sim"]["croute"].reshape(28, *d["forme"])[1, :, A[2400], sud]) > 4
    # sud à 2 000 m : trop mince
    assert (H[1, :, A[2000], sud] < 35).all()
    j0 = s["bulletin"]["jours"][0]
    assert j0["officiel"] and max(p["matin"] for p in j0["paliers"]) == 2 and max(p["apres_midi"] for p in j0["paliers"]) == 3


def test_sortie_reelle_respecte_les_regles():
    s, d, e = _reel()
    controler_regles(s, {f["id"]: f for f in e.faces})


# ───────────────────────── invariants ─────────────────────────

def controler_regles(s, faces):
    for nom in s:
        json.dumps(s[nom], allow_nan=False)
    for ident, f in s["conditions"]["faces"].items():
        p90 = faces[ident]["pente_p90"]
        assert len(f["q"]) == len(f["n"]) == len(f["d"]) == 28 and len(f["jours"]) == 7
        assert all(0 <= x <= 100 for x in f["q"] + f["d"])
        for k, j in enumerate(f["jours"]):
            d = f["d"][k * NH:(k + 1) * NH]
            exclue = j["conseil"] in ("a_eviter", "non_skiable")
            assert (j["score"] == 0) or not exclue
            if max(d) >= 60 and not exclue:
                assert f["n"][k * NH + HEURES_CRENEAUX.index(j["meilleure_heure"])] == "printemps" and j["conseil"] == "prudence"
            if not exclue:
                assert d[HEURES_CRENEAUX.index(j["meilleure_heure"])] < 60
            assert (j["meilleure_heure"] is None) == (j["conseil"] == "non_skiable")
            for t in [j["resume"], *(x["texte"] for x in j["facteurs"])]:
                assert t.strip() and not MOTS_INTERDITS.search(t), t
                assert "None" not in t and "nan" not in t and "  " not in t, t
            if p90 >= 40 and j["niveau_bera"] >= 3:
                assert exclue
            if j["pente_limite"] is not None and p90 >= j["pente_limite"]:
                assert exclue
            assert j["facteurs"] and j["facteurs"][0]["effet"] >= j["facteurs"][-1]["effet"]


def test_risque_3_et_41_degres_a_eviter_partout():
    for versants in (ORIENTATIONS, ("N",), ()):
        s, _ = lancer(bera=bulletin("2026-12-10T08:00", 3, versants=versants), faces=[face(o, 41) for o in ORIENTATIONS])
        for f in s["conditions"]["faces"].values():
            assert all(j["conseil"] == "a_eviter" for j in f["jours"])


@pytest.mark.parametrize("niveau,seuil", [(2, 40), (3, 35), (4, 30), (5, 18)])
def test_reduction_elementaire(niveau, seuil):
    fs = [face(o, p, id=f"{o}{p}") for o in ORIENTATIONS for p in (seuil - 1.4, seuil, seuil + 3)]      # 1,5° de marge
    s, _ = lancer(bera=bulletin("2026-12-10T08:00", niveau), faces=fs)
    for f in fs:
        j = s["conditions"]["faces"][f["id"]]
        assert min(j["d"]) >= 60 and j["jours"][0]["conseil"] == "a_eviter"


def test_paliers_a_cheval_prend_le_plus_haut():
    pal = [dict(de=None, a=1800, matin=2, apres_midi=2), dict(de=1800, a=None, matin=3, apres_midi=3)]
    b = bulletin("2026-12-10T08:00", 3, paliers=pal)
    fs = [face("N", 33, 1500, 1690, id="bas"), face("N", 33, 1600, 2200, id="cheval"), face("N", 33, 2000, 2500, id="haut"), face("N", 33, 1500, 1750, id="marge")]
    s, _ = lancer(bera=b, faces=fs)
    niv = {k: v["jours"][0]["niveau_bera"] for k, v in s["conditions"]["faces"].items()}
    assert niv == dict(bas=2, cheval=3, haut=3, marge=3)


def test_seule_la_sous_couche_fragile_compte_parmi_les_situations():
    """Neige fraîche, vent, neige humide : le niveau du bulletin et nos corrections les comptent déjà."""
    b = bulletin("2026-12-10T08:00", 2)
    ref, _ = lancer(bera=b)
    for code in (1, 2, 4, 5, 6):
        s, _ = lancer(bera=dict(b, situations=[dict(code=code, libelle="?")]))
        for k, f in s["conditions"]["faces"].items():
            assert f["d"] == ref["conditions"]["faces"][k]["d"]


def test_sous_couche_fragile_vise_la_vieille_poudre():
    # 30 cm il y a dix jours, puis du soleil : le sud est croûté, le nord a gardé sa vieille poudre sous la neige du jour
    kw = dict(t=lambda h: 1.0 if -100 < h < -50 else -8.0, pluie=lambda h: 2.0 if -240 <= h < -225 else 1.5 if -8 <= h < 0 else 0)
    b = bulletin("2026-12-10T08:00", 2)
    ref, _ = lancer(bera=b, **kw)
    s, _ = lancer(bera=dict(b, situations=[dict(code=3, libelle="Sous-couche fragile persistante")]), **kw)
    gain = {k: f["d"][0] - ref["conditions"]["faces"][k]["d"][0] for k, f in s["conditions"]["faces"].items()}
    assert all(0 <= x <= 5 for x in gain.values()), gain
    assert gain["N-33.0-2100"] >= 2 and gain["S-33.0-2100"] == 0, gain


def test_sous_couche_fragile_pese_plus_des_le_niveau_3():
    """11 décembre 2026 : « instabilités très réactives dans les pentes restées poudreuses », risque 3. Une face raide à
    vieille poudre enfouie doit sortir des recommandations, une face de même pente sans elle peut y rester."""
    assert _d(niveau=3, p90=33.2) < 60 <= _d(niveau=3, p90=33.2, fragile=1.0)
    assert _d(niveau=2, p90=33.2, fragile=1.0) - _d(niveau=2, p90=33.2) < _d(niveau=3, p90=33.2, fragile=1.0) - _d(niveau=3, p90=33.2)
    assert _d(niveau=3, p90=24, fragile=1.0) == _d(niveau=3, p90=24)                # une pente douce ne part pas


def test_jamais_favorable_sur_un_danger_estime():
    s, _ = lancer(bera=bulletin("2026-12-10T08:00", 1, jours=2), faces=[face(o, 24) for o in ORIENTATIONS])
    for f in s["conditions"]["faces"].values():
        assert f["jours"][0]["conseil"] == "favorable"
        assert all(j["conseil"] != "favorable" for j in f["jours"] if not j["bera_officiel"])


def test_vent_et_croute_font_baisser_la_note():
    """15 cm de neige ne valent pas pareil sur une vieille poudre, sur une croûte ou après un coup de vent."""
    def note(vieux=12.0, croute=0.0, vente=0.0):
        e = {k: np.array([[v]], float) for k, v in dict(frais=16, vieux=vieux, eau=0, croute=croute, cycles=2, vente=vente, gel_h=99, age=8).items()}
        t, n, _ = qualite.classer(e, np.array([[18.0]]), np.array([[150.0]]), np.array([2300.0]), np.array([[-8.0]]), np.zeros((1, 1)))
        return int(t[0, 0]), float(n[0, 0])
    assert note()[0] == qualite.POUDREUSE and note()[1] >= 80
    assert note(vente=.3)[1] <= note()[1] - 10
    assert note(vieux=2, croute=20)[0] == qualite.FRAICHE and note(vieux=2, croute=20)[1] < note(vieux=12, croute=20)[1]
    v = [note(vente=x)[1] for x in np.arange(0, .9, .05)]
    assert all(b <= a + 1e-9 for a, b in zip(v, v[1:]))


def _d(**kw):
    base = dict(niveau=2, p90=32.0, ecart=0.0, accu=0.0, hn72=0.0, hn5j=0.0, fonte=0.0, pluie=0.0, piege=0.0, glacier=0.0, incertitude=0.0, sans_bulletin=False, officiel=True, fragile=0.0)
    base.update(kw)
    x = {k: np.atleast_2d(np.asarray(base[k], float)) for k in ("accu", "hn72", "hn5j", "fonte", "pluie")}
    return float(danger.calculer(np.array([[base["niveau"]]]), np.array([base["p90"]]), np.array([base["ecart"]]), x["accu"], x["hn72"], x["hn5j"], x["fonte"], x["pluie"],
                                 np.array([base["piege"]]), np.array([base["glacier"]]), np.array([base["incertitude"]]), np.array([base["sans_bulletin"]]),
                                 np.array([base["officiel"]]), base["fragile"])[0][0, 0])


@pytest.mark.parametrize("champ,valeurs", [
    ("niveau", (1, 2, 3, 4, 5)), ("p90", tuple(np.arange(15, 55, 0.5))), ("accu", (0, 1, 4, 10, 40)), ("hn72", (0, 15, 30, 45, 80)),
    ("fonte", (0, 1, 3, 8)), ("pluie", (0, 2, 8)), ("piege", (0, 0.5, 1)), ("glacier", (0, 1)), ("sans_bulletin", (False, True)), ("fragile", (0, 0.4, 1)),
])
def test_danger_monotone(champ, valeurs):
    for niveau in (1, 2, 3, 4, 5):
        v = [_d(**({"niveau": niveau} | {champ: x})) for x in valeurs]
        assert all(b >= a - 1e-9 for a, b in zip(v, v[1:])), (champ, niveau, v)


def test_hors_versant_ne_descend_jamais_en_niveau_4():
    assert _d(niveau=4, ecart=180, p90=30) == _d(niveau=4, ecart=0, p90=30) >= 60
    assert _d(niveau=2, ecart=180) <= _d(niveau=2, ecart=0)


def test_plus_de_vent_plus_de_danger_sous_le_vent():
    ip, a, c = calcul.PENTES.index(30), A[2600], 1
    v = [lancer(pluie=chute40, vent=lambda h, x=x: x if -12 <= h <= 4 else 8.0, direction=0)[1]["danger"][c, a, ID_O["S"], ip] for x in (10, 30, 50, 80)]
    assert v == sorted(v) and v[-1] > v[0]


def test_plus_haut_plus_nord_plus_froid():
    e = fabriquer(t=lambda h: -3, nuages=lambda h: 0)
    m = Meteo(e.meteo, e.maintenant)
    t = m.stations["meribel"].temperature(np.array([1600, 2000, 2400, 2800, 3200]))
    assert (np.diff(t, axis=1) < 0).all()
    cols = calcul.colonnes_grille([])
    f = manteau.forcer(m, cols)
    i = m.index[(m.jours[0], 12)]
    ts = manteau.simuler(f, [i])["ts"][0].reshape(len(STATIONS), len(calcul.ALTITUDES), 8)
    assert (ts[:, :, ID_O["N"]] <= ts[:, :, ID_O["S"]] + 1e-6).all()
    assert (ts[:, :, ID_O["N"]][:, 1:] <= ts[:, :, ID_O["N"]][:, :-1] + 0.3).all()


def test_inversion_vue_grace_a_l_air_libre():
    # −6 °C dans la maille, mais +2 °C à 700 hPa : à 2 900 m il doit faire nettement plus doux que le gradient fixe
    e = fabriquer(t=lambda h: -6)
    for p in e.meteo["points"]:
        p["serie"]["t700"] = [2.0] * len(p["serie"]["t700"])
        p["serie"]["t850"] = [4.0] * len(p["serie"]["t850"])
    st = Meteo(e.meteo, e.maintenant).stations["courchevel"]
    assert st.temperature(2900).mean() > -2
    assert st.temperature(2300).mean() > -4


def test_champs_meteo_facultatifs_absents():
    e = fabriquer()
    for p in e.meteo["points"]:
        for k in ("t700", "t850", "z700", "z850"):
            del p["serie"][k]
        p["serie"]["iso0"] = [None] * len(p["serie"]["iso0"])
    s = calcul.calculer_tout(e)
    controler_regles(s, {f["id"]: f for f in e.faces})


def test_neige_ou_pluie():
    assert part_neige(-1) == 1 and part_neige(1.3) == 0 and 0 < part_neige(0.6) < 1
    assert thermometre_mouille(3.0, 40.0) < 0 < thermometre_mouille(3.0, 99.0)      # air sec : neige au-dessus de 0 °C


def test_soleil_de_decembre():
    utc = np.array(["2026-12-21T11:33:00"], "datetime64[s]")
    h, az = soleil.position(utc, 6.58, 45.33)
    assert abs(h[0] - 21.2) < 0.4 and abs(az[0] - 180) < 1.5
    tous = np.arange(np.datetime64("2026-12-10T00:00:00"), np.datetime64("2026-12-11T00:00:00"), np.timedelta64(600, "s"))
    h, az = soleil.position(tous, 6.58, 45.33)
    plein = np.full(len(tous), 800.0)
    _, soleil_n, expo_n = soleil.eclairement(h, az, plein, plein * 0, plein * 0, np.array([30.0]), np.array([0.0]), np.zeros((1, 36)))
    _, _, expo_s = soleil.eclairement(h, az, plein, plein * 0, plein * 0, np.array([35.0]), np.array([180.0]), np.zeros((1, 36)))
    assert not expo_n.any() and expo_s.sum() > 40


@pytest.mark.parametrize("maintenant", ["2026-12-10T05:45", "2026-12-10T17:30", "2026-12-10T23:50", "2027-03-25T09:30", "2026-10-23T12:30", "2026-12-31T20:30"])
def test_jours_heures_et_changement_d_heure(maintenant):
    b = bulletin(maintenant, 2, jours=2)
    e = fabriquer(maintenant=maintenant, bera=b)
    s = calcul.calculer_tout(e)
    auj = dt.date.fromisoformat(maintenant[:10])
    attendu = [(auj + dt.timedelta(d)).isoformat() for d in range(7)]
    assert s["conditions"]["jours"] == s["grille"]["jours"] == s["meteo"]["jours"] == attendu
    assert [j["date"] for j in s["bulletin"]["jours"]] == attendu
    assert s["bulletin"]["jours"][0]["officiel"] and s["bulletin"]["jours"][1]["officiel"] and not s["bulletin"]["jours"][2]["officiel"]
    assert s["conditions"]["prochaine_maj"] > s["conditions"]["genere_le"]
    g = s["grille"]
    n, ns, na, np_ = 28, len(g["stations"]), len(g["altitudes"]), len(g["pentes"])
    assert len(g["q"]) == len(g["n"]) == n * ns * na * 8 and len(g["d"]) == n * na * 8 * np_
    for st in s["meteo"]["stations"].values():
        assert len(st["horaire"]["temps"]) == 72 and all(len(v) == 72 for v in st["horaire"]["t"].values())
        for j in st["jours"]:
            assert all(x["min"] <= x["med"] <= x["max"] for x in j["neige_cm"].values())
    controler_regles(s, {f["id"]: f for f in e.faces})


def test_estimation_monte_apres_grosse_chute_et_baisse_au_calme():
    b = bulletin("2026-12-10T08:00", 2, jours=2)
    s, _ = lancer(bera=b, pluie=lambda h: 2.5 if 56 <= h < 78 else 0, vent=lambda h: 70 if 50 < h < 80 else 10)
    niv = [j["niveau_max"] for j in s["bulletin"]["jours"]]
    assert max(niv[2:5]) >= 4, niv
    calme, _ = lancer(bera=bulletin("2026-12-10T08:00", 3, jours=1))
    niv = [j["niveau_max"] for j in calme["bulletin"]["jours"]]
    assert niv == sorted(niv, reverse=True) and niv[-1] < 3 and niv[2] == 3, niv
    conf = [j["confiance"] for j in calme["meteo"]["stations"]["orelle"]["jours"]]
    assert conf == sorted(conf, reverse=True)


def test_desaccord_des_modeles_baisse_la_confiance_sans_baisser_le_danger():
    b = bulletin("2026-12-10T08:00", 2, jours=1)
    e1 = fabriquer(bera=b, pluie=lambda h: 0.5 if 24 < h < 60 else 0)
    e2 = fabriquer(bera=b, pluie=lambda h: 0.5 if 24 < h < 60 else 0)
    for p in e2.meteo["points"]:
        p["modeles"]["ICON"]["precip_mm"] = [x * 4 for x in p["modeles"]["ICON"]["precip_mm"]]
    s1, s2 = calcul.calculer_tout(e1), calcul.calculer_tout(e2)
    assert s2["meteo"]["stations"]["meribel"]["jours"][2]["confiance"] < s1["meteo"]["stations"]["meribel"]["jours"][2]["confiance"]
    d1, d2 = (max(s["conditions"]["faces"]["S-33.0-2100"]["d"][8:12]) for s in (s1, s2))
    assert d2 >= d1


def test_face_dont_le_bas_est_deneige():
    e = fabriquer(faces=[face("SO", 33, 1600, 2600)])
    for p in ("20", "40"):
        for a in e.s2m["hauteur_cm"][p]:
            e.s2m["hauteur_cm"][p][a] = {o: 5 if int(a) <= 1800 else 120 for o in ORIENTATIONS}
    f = calcul.calculer_tout(e)["conditions"]["faces"]["SO-33-1600"]
    assert f["jours"][0]["conseil"] != "non_skiable" and "kiable au-dessus de" in f["jours"][0]["resume"]


def test_neige_de_printemps_reste_possible_le_matin():
    """Danger du soir trop élevé par la chaleur : on peut y aller tôt, jamais en « favorable »."""
    temp = lambda h: -1 + 5 * np.sin((((h + 8) % 24) - 9) / 24 * 2 * np.pi)
    s, _ = lancer(maintenant="2027-03-27T08:00", t=temp, hr=lambda h: 45, faces=[face("S", 33, 2200, 2700)], bera=bulletin("2027-03-27T08:00", 1, 3))
    f = s["conditions"]["faces"]["S-33-2200"]
    for k, j in enumerate(f["jours"]):
        if max(f["d"][k * NH:(k + 1) * NH]) >= 60 and j["conseil"] == "prudence":
            assert "quitter avant" in j["resume"]
    controler_regles(s, {"S-33-2200": face("S", 33, 2200, 2700)})


def test_ecriture_atomique_et_marqueur(tmp_path):
    (tmp_path / ".maquette-essai.json").touch()
    calcul.ecrire(tmp_path, "essai.json", {"a": 1})
    assert json.loads((tmp_path / "essai.json").read_text()) == {"a": 1}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["essai.json"]


# ───────────────────────── barème recalé sur la méthode graphique ─────────────────────────

@pytest.mark.parametrize("niveau,p90,attendu", [
    (1, 40, 40), (1, 48, 60), (2, 35, 40), (2, 38.4, 53.6), (3, 30, 40), (3, 33.4, 53.6), (4, 25, 45), (4, 27, 48),
    (1, 10, 8), (2, 10, 15), (3, 10, 25), (4, 10, 45), (3, 29, 36), (1, 50, 64),
])
def test_indice_de_base(niveau, p90, attendu):
    assert abs(_d(niveau=niveau, p90=p90) - attendu) < 0.01


def test_risque_5_toujours_90():
    assert all(_d(niveau=5, p90=p) >= 90 for p in range(0, 60, 5))


def test_le_bulletin_n_est_pas_compte_deux_fois():
    """Niveau 3 officiel, 40 cm de neige, pente à 31° sans vent ni piège : marqué, pas fort. Et une face chargée
    par le vent, elle, passe au rouge."""
    assert 40 <= _d(niveau=3, p90=31, hn72=40) < 60
    assert _d(niveau=3, p90=33.2) < 60 <= _d(niveau=3, p90=33.2, hn72=40, accu=12)
    assert _d(niveau=3, p90=33, hn72=60) - _d(niveau=3, p90=33) < _d(niveau=3, p90=33, hn72=60, officiel=False) - _d(niveau=3, p90=33, officiel=False)


def test_pente_douce_insensible_au_vent_mais_pas_au_piege():
    ref = _d(niveau=3, p90=24)
    assert _d(niveau=3, p90=24, accu=40, hn72=80, fonte=10) == ref
    assert _d(niveau=3, p90=24, piege=1.0) == ref + 8


def test_bera_plus_pente_redonne_la_base():
    for n in (1, 2, 3, 4, 5):
        for p in (20, 28, 33, 41):
            un = np.zeros((1, 1))
            _, ef, *_ = danger.calculer(np.array([[n]]), np.array([p]), np.array([0.0]), un, un, un, un, un, 0.0, 0.0, np.zeros(1), np.array([False]), np.array([True]))
            assert abs(float(ef["bera"][0, 0] + ef["pente"][0, 0]) - float(danger.indice_base(n, p))) < 1e-9


def test_soleil_borne_par_les_nuages():
    f = lambda dni, neb: float(soleil.direct_sous_nuages(np.array([dni]), np.array([neb]))[0])
    assert f(250.0, 100.0) == 0 and f(700.0, 10.0) == 700 and f(450.0, 100.0) == 450     # cirrus : le soleil passe
    e = fabriquer(nuages=lambda h: 100.0, pluie=lambda h: 1.0 if 0 <= h < 40 else 0)
    for p in e.meteo["points"]:
        p["serie"]["dni"] = [250.0 if x > 0 else 0.0 for x in p["serie"]["diffus"]]     # le « direct » trompeur d'Open-Meteo
    s = calcul.calculer_tout(e)
    assert all(j["soleil_h"] == 0 for st in s["meteo"]["stations"].values() for j in st["jours"])
    assert all(j["soleil_h"] == 0 for x in s["conditions"]["faces"].values() for j in x["jours"])


def test_un_redoux_seul_ne_depasse_pas_le_niveau_3():
    s, _ = lancer(maintenant="2027-03-10T08:00", t=lambda h: 4.0 if h > 24 else -4.0, bera=bulletin("2027-03-10T08:00", 3, jours=1))
    assert max(j["niveau_max"] for j in s["bulletin"]["jours"]) == 3
    s, _ = lancer(maintenant="2027-03-10T08:00", t=lambda h: 5.0 if h > 24 else -4.0, pluie=lambda h: 1.0 if 50 < h < 75 else 0,
                  bera=bulletin("2027-03-10T08:00", 3, jours=1))
    assert max(j["niveau_max"] for j in s["bulletin"]["jours"]) >= 4              # la pluie, si


def test_stabilisation_apres_deux_jours_calmes_jamais_sous_2():
    s, _ = lancer(bera=bulletin("2026-12-10T08:00", 3, jours=1))
    assert [j["niveau_max"] for j in s["bulletin"]["jours"]] == [3, 3, 3, 2, 2, 2, 2]


def test_le_texte_du_bulletin_repete_la_meteo():
    """Un seul modèle voit 15 mm : la médiane est nulle, le texte annonce un désaccord et non une chute."""
    e = fabriquer(bera=bulletin("2026-12-10T08:00", 2, jours=1), pluie=lambda h: 1.0 if 64 < h < 79 else 0)
    for p in e.meteo["points"]:
        for nom in ("AROME", "ICON", "ECMWF"):
            p["modeles"][nom]["precip_mm"] = [0.0] * len(p["modeles"][nom]["precip_mm"])
    s = calcul.calculer_tout(e)
    for j, b in enumerate(s["bulletin"]["jours"]):
        med = max(x["jours"][j]["neige_cm"]["milieu"]["med"] for x in s["meteo"]["stations"].values())
        assert med == 0 and "environ" not in (b["commentaire"] or "")
    assert "divergent" in s["bulletin"]["jours"][3]["commentaire"]


def test_pente_limite():
    for niveau, limite in ((1, None), (2, 40), (3, 35), (4, 30), (5, 0)):
        s, _ = lancer(bera=bulletin("2026-12-10T08:00", niveau, versants=("N",)), faces=[face("N"), face("S")])
        n, sud = (s["conditions"]["faces"][f"{o}-33.0-2100"]["jours"][0]["pente_limite"] for o in "NS")
        assert n == limite
        assert sud == {1: None, 2: None, 3: 40, 4: 30, 5: 0}[niveau]       # hors versant : un niveau de moins, jamais dès le 4
    s, _ = lancer(bera=bulletin("2026-12-10T08:00", 2, apm=3))                # le pire créneau de la journée décide
    assert all(f["jours"][0]["pente_limite"] == 35 for f in s["conditions"]["faces"].values())
    e = fabriquer()
    e.bera = None
    assert all(j["pente_limite"] <= 35 for f in calcul.calculer_tout(e)["conditions"]["faces"].values() for j in f["jours"])


def test_classement_neige_d_abord_danger_ensuite():
    """Une très bonne neige en danger marqué passe devant une neige moyenne en danger limité ; jamais au-delà de 60."""
    note = lambda q, d: float(q * danger.facteur_score(d))
    assert note(70, 55) > note(44, 25)
    assert note(60, 45) > note(60, 58)
    assert note(100, 60) == 0


# ───────────────────────── frise de J−15 à J+15 ─────────────────────────

def avec_longue(e, averses, jours=16, recupere_le=None, un_point=False):
    """Ajoute des scénarios lointains : {nom: (jours depuis aujourd'hui, heure) -> mm par heure}."""
    debut = dt.datetime.combine(e.maintenant.date(), dt.time())
    n = jours * 24
    points = []
    for s in STATIONS:
        ref = next(p for p in e.meteo["points"] if p["station"] == s.id and p["niveau"] == "milieu")
        jour = {k: v[30 * 24:31 * 24] for k, v in ref["serie"].items()}
        points.append(dict(station=s.id, alt=ref["alt"], modeles={nom: {**{k: (v * jours)[:n] for k, v in jour.items()},
                      "precip_mm": [float(mm(i // 24, i % 24)) for i in range(n)]} for nom, mm in averses.items()}))
    if un_point:
        points = [{**points[0], "station": None}]
    dates = [(debut.date() + dt.timedelta(d)).isoformat() for d in range(jours)]
    e.longue = dict(recupere_le=(recupere_le or e.maintenant).isoformat(), temps=[(debut + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(n)],
                    dernier_jour=dates[-1], jours={nom: dates for nom in averses}, points=points)
    return e


def lancer_frise(e):
    s = calcul.calculer_tout(e)
    f = frise.construire(e, s)
    r = Rapport()
    controler_frise(f, s["meteo"], s["conditions"], {x["id"]: x for x in e.faces}, r)
    assert [m for m in r.erreurs if "pas pour aujourd'hui" not in m] == []
    return f, s


def faces_partout():
    return [face(o, station=s.id, id=f"{s.id}-{o}", surface_ha=ha) for s in STATIONS for o, ha in (("N", 10.0), ("S", 30.0))]


# il neige 5 cm le 5e jour avant, 8 cm le 2e jour après ; puis les modèles mondiaux ne sont plus d'accord
METEO_FRISE = dict(pluie=lambda h: 0.5 if -120 <= h < -110 or 48 <= h < 64 else 0.0)


def test_frise_trente_et_un_jours():
    e = avec_longue(fabriquer(faces=faces_partout(), **METEO_FRISE), {
        "A": lambda j, h: 1.0 if j == 10 else 0, "B": lambda j, h: 0.1 if j == 10 else 0, "C": lambda j, h: 0.0})
    f, s = lancer_frise(e)
    assert f["aujourdhui"] == "2026-12-10" and f["detail_jusqu_au"] == "2026-12-16" and f["scenarios"] == ["A", "B", "C"] and f["n_scenarios"] == 3
    for x in f["stations"].values():
        j = {y["date"]: y for y in x["jours"]}
        assert list(j) == [(dt.date(2026, 11, 25) + dt.timedelta(d)).isoformat() for d in range(31)]
        assert j["2026-12-05"]["neige_cm"]["haut"]["med"] >= 3                              # le passé, recalculé
        n = j["2026-12-20"]["neige_cm"]["haut"]                                             # J+10 : les modèles divergent
        assert n["min"] < n["med"] < n["max"]
        voisin = j["2026-12-19"]["neige_cm"]["haut"]                                        # la veille : peut-être plus tôt
        assert voisin["med"] == 0 < voisin["max"]
        assert j["2026-12-20"]["chute"]["haut"] == 33 and j["2026-12-19"]["chute"]["haut"] == 0 and j["2026-12-16"]["chute"] is None
        assert j["2026-12-21"]["q_min"] < j["2026-12-21"]["q_max"]
        assert all(y["q"] is not None and y["type"] for y in x["jours"])
        assert all(y["t"] and y["t"]["haut"]["min"] <= y["t"]["haut"]["max"] < y["t"]["bas"]["max"] for y in x["jours"])  # plus froid en haut
        assert [w["du"] for w in x["semaines"]][1:] == ["2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21"]


def test_neige_qui_tombe_froide_ventee_ou_lourde():
    assert chute.noter(-8, 10, 0) == 100 and chute.genre(-8, 10, 0) == "legere"
    assert chute.noter(-8, 50, 0) < 80 and chute.genre(-8, 50, 0) == "ventee"
    assert chute.noter(0, 10, 0) < 50 and chute.genre(0, 10, 0) == "lourde"
    assert chute.noter(0, 10, 0.4) < chute.noter(0, 10, 0) and chute.genre(0, 10, 40) == "mouillee"
    assert chute.genre(-4, 10, 0) == chute.genre(-8, 28, 0) == "dense"


def test_frise_note_la_neige_qui_tombe():
    froid = None
    for t, attendu in ((-3.0, "legere"), (4.5, None)):                                              # à 3 150 m : −8,5 et −1 °C
        f, _ = lancer_frise(fabriquer(faces=faces_partout(), t=lambda h, t=t: t, **METEO_FRISE))
        j = {y["date"]: y for y in f["stations"]["valthorens"]["jours"]}
        assert j["2026-12-03"]["en_tombant"] == {"bas": None, "milieu": None, "haut": None}       # rien ne tombe : rien à noter
        c = j["2026-12-12"]["en_tombant"]["haut"]                                               # 8 cm après-demain
        assert c["q_min"] == c["q"] == c["q_max"] and c["pluie"] == 0
        if attendu:
            assert c["genre"] == attendu and c["q"] >= 95 and c["t"] < -8
            froid = c["q"]
        else:
            assert c["genre"] == "lourde" and c["q"] < froid - 20


def test_frise_avec_des_dizaines_de_scenarios():
    averses = {f"ECMWF/{k:02d}": lambda j, h, k=k: 0.2 * k if j == 10 else 0 for k in range(10)} | {f"GFS/{k:02d}": lambda j, h: 0.0 for k in range(5)}
    f, _ = lancer_frise(avec_longue(fabriquer(faces=[face("N", surface_ha=5.0)]), averses, un_point=True))
    assert f["scenarios"] == ["ECMWF", "GFS"] and f["n_scenarios"] == 15
    j = {y["date"]: y for y in f["stations"]["courchevel"]["jours"]}
    assert j["2026-12-19"]["neige_cm"]["haut"] == {"min": 0, "med": 0, "max": 0}                    # assez nombreux : on les croit sur le jour
    n = j["2026-12-20"]["neige_cm"]["haut"]
    assert n["min"] == 0 < n["med"] < n["max"] and 30 < j["2026-12-20"]["chute"]["haut"] < 60       # le plus neigeux ne fait pas la fourchette
    w = f["stations"]["courchevel"]["semaines"][-2]["neige_cm"]["haut"]
    assert w["min"] == 0 < w["med"] == n["med"] < w["max"] == n["max"]


def test_frise_sans_modeles_mondiaux_s_arrete_a_la_prevision():
    for e in (fabriquer(faces=faces_partout()),
              avec_longue(fabriquer(faces=faces_partout()), {"A": lambda j, h: 0.0}),                # un seul modèle : pas d'écart à montrer
              avec_longue(fabriquer(faces=faces_partout()), {"A": lambda j, h: 0.0, "B": lambda j, h: 0.0}, recupere_le=dt.datetime(2026, 12, 8, tzinfo=PARIS))):
        f, _ = lancer_frise(e)
        assert len(f["stations"]["meribel"]["jours"]) == 22 and f["stations"]["meribel"]["jours"][-1]["date"] == f["detail_jusqu_au"]
        assert f["scenarios"] == []


def test_frise_station_sans_face_garde_sa_neige():
    f, _ = lancer_frise(fabriquer(faces=[face("N", surface_ha=5.0)]))                              # Courchevel seulement
    assert all(j["q"] is None and j["type"] is None for j in f["stations"]["orelle"]["jours"])
    assert all(w["q"] is None for w in f["stations"]["orelle"]["semaines"])
    assert f["stations"]["courchevel"]["jours"][0]["q"] is not None


def test_prolonger_la_meteo_sans_couture():
    e = avec_longue(fabriquer(), {"A": lambda j, h: j / 10})
    brut = frise.prolonger(e.meteo, e.longue, "A")
    assert len(brut["temps"]) == (30 + 16) * 24 and brut["temps"][:len(e.meteo["temps"])] == e.meteo["temps"]
    assert all(len(v) == len(brut["temps"]) for p in brut["points"] for v in p["serie"].values())
    bas, haut = (next(p for p in brut["points"] if p["station"] == "meribel" and p["niveau"] == n) for n in ("bas", "haut"))
    assert bas["serie"]["t"][-1] - haut["serie"]["t"][-1] == pytest.approx(0.0065 * (haut["alt"] - bas["alt"]), abs=0.01)
    assert len(e.meteo["points"][0]["serie"]["t"]) == len(e.meteo["temps"])                        # l'original n'est pas touché
    e.longue["temps"] = e.longue["temps"][8 * 24:]                                                 # un trou entre les deux
    assert frise.prolonger(e.meteo, e.longue, "A") is None


def test_semaines_de_la_frise():
    jour = lambda d, lo, med, hi: dict(date=d, q=50, neige_cm={"haut": dict(min=lo, med=med, max=hi)})
    lignes = [jour("2026-12-12", 4, 4, 4), jour("2026-12-13", 2, 5, 9), jour("2026-12-14", 0, 10, 30), jour("2026-12-15", 0, 20, 60)]
    vus = [{"2026-12-14": {"haut": 0.0}, "2026-12-15": {"haut": 10.0}}, {"2026-12-14": {"haut": 20.0}, "2026-12-15": {"haut": 30.0}}]
    a, b = frise.semaines(lignes, ["haut"], "2026-12-13", vus)
    assert (a["du"], a["au"], b["du"], b["au"]) == ("2026-12-12", "2026-12-13", "2026-12-14", "2026-12-15")
    assert a["neige_cm"]["haut"] == {"tombe": 4, "min": 6, "med": 9, "max": 13}
    assert b["neige_cm"]["haut"] == {"tombe": 0, "min": 10, "med": 30, "max": 50}                  # le scénario le plus sec, le plus neigeux


def test_quantile_pondere():
    assert frise.quantile([1, 2, 3], [1, 1, 1], 0.5) == 2
    assert frise.quantile([0, 10], [3, 1], 0.5) < 5 < frise.quantile([0, 10], [1, 3], 0.5)
    assert [frise.arrondi(x) for x in (0.4, 0.5, 2.5)] == [0, 1, 3]


# ───────────────────────── tendance de l'hiver ─────────────────────────

FORTS = (1965, 1972, 1982, 1997, 2015, 2023)          # années des forts El Niño


def avec_climat(e, neige=lambda d: 2.0, hauteur=lambda d: 80, oni=2.7, saison="SON", annee=None):
    premier, dernier = dt.date(1958, 8, 2), e.maintenant.date()
    jours = [premier + dt.timedelta(k) for k in range((dernier - premier).days)]
    e.climat = dict(altitude=2400, premier_jour=premier.isoformat(), neige_cm=[neige(d) for d in jours], hauteur_cm=[hauteur(d) for d in jours],
                    ao={k: {"cm": c, "n": 100} for k, c in (("basse", 37), ("moyenne", 35), ("haute", 26))})
    annee = annee or e.maintenant.year
    table = [dict(saison=saison, annee=a, ecart=2.0 if a in FORTS else 0.1) for a in range(1950, annee)]
    e.indices = dict(oni=table + [dict(saison=saison, annee=annee, ecart=oni)],
                     ao=dict(date=e.maintenant.date().isoformat(), jours=[(e.maintenant.date() + dt.timedelta(d)).isoformat() for d in range(16)],
                             membres=[[0.1 * m - 0.1 * d for d in range(16)] for m in range(31)]))
    return e


def _verdicts(t):
    r = Rapport()
    controler_tendance(t, r)
    assert r.erreurs == []
    return [p["verdict"] for p in t["periodes"]]


@pytest.mark.parametrize("jour,attendu", [
    ("2026-12-11", ["2026-12-27/2027-01-09", "2027-01-10/2027-01-23", "2027-01-01/2027-01-31", "2027-02-01/2027-02-28", "2027-03-01/2027-03-31"]),
    ("2027-01-06", ["2027-01-22/2027-02-04", "2027-02-05/2027-02-18", "2027-02-01/2027-02-28", "2027-03-01/2027-03-31", "2027-04-01/2027-04-30"]),
    ("2027-03-28", ["2027-04-13/2027-04-26", "2027-04-01/2027-04-30"]),
    ("2027-07-14", ["2027-11-01/2027-11-30", "2027-12-01/2027-12-31", "2028-01-01/2028-01-31"]),
    ("2027-10-10", ["2027-11-01/2027-11-30", "2027-12-01/2027-12-31", "2028-01-01/2028-01-31"]),
    ("2027-10-28", ["2027-11-13/2027-11-26", "2027-11-27/2027-12-10", "2027-12-01/2027-12-31", "2028-01-01/2028-01-31", "2028-02-01/2028-02-29"]),
])
def test_periodes(jour, attendu):
    assert [f"{a}/{b}" for a, b in tendance.periodes(dt.date.fromisoformat(jour))] == attendu


def test_verdict_jamais_sur_trop_peu():
    assert tendance.verdict([90, 95, 99, 80], 10) is None                # quatre hivers
    assert tendance.verdict([40, 90, 95, 99, 80, 70], 50) == "plus"      # cinq sur six, et nettement
    assert tendance.verdict([40, 51, 52, 53, 54, 55], 50) == "partage"   # cinq sur six, mais de peu
    assert tendance.verdict([40, 45, 90, 95, 99, 80], 50) == "partage"   # quatre sur six
    assert tendance.verdict([10, 12, 15, 20, 11, 60], 50) == "moins"


def test_tendance_el_nino():
    # les hivers de fort El Niño, il tombe deux fois plus de neige en janvier
    e = avec_climat(fabriquer(), neige=lambda d: 4.0 if d.month == 1 and d.year - 1 in FORTS else 2.0)
    t = tendance.construire(e)
    assert _verdicts(t) == [None, None, "plus", "partage", "partage"]      # sur quinze jours, ces hivers ne disent rien
    assert t["enso"]["classe"] == 2 and t["enso"]["record"] and t["enso"]["hivers"] == ["1965-66", "1972-73", "1982-83", "1997-98", "2015-16", "2023-24"]
    janvier = t["periodes"][2]
    assert janvier["hivers"][0] == {"hiver": "1965-66", "cm": 124} and janvier["normale"]["p50"] == 62 and janvier["modele"] is None
    assert t["manteau"] == {"date": "2026-12-09", "cm": 150, "normale": {"p10": 80, "p50": 80, "p90": 80}, "rang": 30, "sur": 30}
    assert t["ao"]["scenarios"] == 31 and len(t["ao"]["jours"]) == 16 and t["ao"]["fin"]["p50"] == pytest.approx(0.2, abs=0.11)


def test_tendance_neutre_et_la_nina():
    t = tendance.construire(avec_climat(fabriquer(), oni=0.2))
    assert t["enso"]["classe"] == 0 and not t["enso"]["record"] and len(t["enso"]["hivers"]) > 50
    assert _verdicts(t) == [None, None, "partage", "partage", "partage"]
    t = tendance.construire(avec_climat(fabriquer(), oni=-1.8))          # aucune autre La Niña dans cet historique
    assert t["enso"]["classe"] == -2 and t["enso"]["hivers"] == [] and set(_verdicts(t)) == {None}


def test_tendance_l_el_nino_de_l_hiver_ne_dit_rien_du_suivant():
    e = avec_climat(fabriquer(maintenant="2027-04-20T08:00"), saison="FMA", annee=2027)
    t = tendance.construire(e)
    assert t["periodes"][0]["du"] == "2027-11-01" and set(_verdicts(t)) == {None}
    e = avec_climat(fabriquer(maintenant="2027-10-20T08:00"), saison="JAS", annee=2027)                  # l'été, si
    assert tendance.construire(e)["periodes"][2]["verdict"] == "partage"


def test_tendance_sources_en_panne_ou_trop_vieilles():
    e = avec_climat(fabriquer())
    e.indices, e.s2m = None, None
    t = tendance.construire(e)
    assert t["enso"] is t["ao"] is t["manteau"] is None and set(_verdicts(t)) == {None}
    e = avec_climat(fabriquer())
    e.indices["oni"][-1]["annee"] = 2025
    e.indices["ao"]["date"] = "2026-12-01"
    e.s2m["date"] = "2026-12-01"
    t = tendance.construire(e)
    assert t["enso"] is t["ao"] is t["manteau"] is None
    e.climat = None
    with pytest.raises(RuntimeError):
        tendance.construire(e)


def avec_saison(e, facteur=1.0, jours=180):
    """51 scénarios réguliers, de 2 à 6 mm par jour (× `facteur`), pour une normale de 4 mm par jour."""
    premier = e.maintenant.date()
    mois = [dt.date(premier.year + (premier.month - 1 + k) // 12, (premier.month - 1 + k) % 12 + 1, 1) for k in range(8)]
    e.saison = dict(recupere_le=e.maintenant.isoformat(), premier_jour=premier.isoformat(), membres=[[facteur * (2 + 4 * m / 50)] * jours for m in range(51)],
                    normales=[dict(du=a.isoformat(), au=(b - dt.timedelta(1)).isoformat(), mm=4.0 * (b - a).days, ecart_t=1.0) for a, b in zip(mois, mois[1:])])
    return e


def test_tendance_prevision_saisonniere():
    for facteur, attendu in ((1.0, "partage"), (1.5, "plus"), (0.6, "moins")):
        t = tendance.construire(avec_saison(avec_climat(fabriquer(), neige=lambda d: d.year % 7), facteur))
        assert _verdicts(t) == [attendu] * 5
        for p in t["periodes"]:
            m = p["modele"]
            assert m["p50"] == pytest.approx(facteur * p["normale"]["p50"], abs=1) and m["p10"] <= m["p50"] <= m["p90"]
            assert m["scenarios"] == 51 and m["ecart_t"] == 1.0
    e = avec_saison(avec_climat(fabriquer()))
    e.saison["normales"].insert(0, dict(du="2026-12-21", au="2027-01-24", mm=8.0 * 35, ecart_t=None))     # ses semaines priment sur ses mois
    q1, q2, janvier, fevrier, _ = tendance.construire(e)["periodes"]
    assert q1["verdict"] == q2["verdict"] == janvier["verdict"] == "moins" and fevrier["verdict"] == "partage" and q1["modele"]["ecart_t"] is None


def test_tendance_prevision_saisonniere_trop_courte_ou_trop_vieille():
    t = tendance.construire(avec_saison(avec_climat(fabriquer()), jours=60))
    assert [p["modele"] is not None for p in t["periodes"]] == [True, True, True, False, False]
    e = avec_saison(avec_climat(fabriquer()))
    e.saison["recupere_le"] = "2026-12-05T08:00:00+01:00"
    assert all(p["modele"] is None for p in tendance.construire(e)["periodes"])


def test_tendance_deux_indices_qui_se_contredisent():
    m = lambda part: {"part": part}
    assert tendance.conclure(None, "plus") == "plus" and tendance.conclure(None, None) is None
    assert tendance.conclure(m(70), None) == tendance.conclure(m(70), "partage") == tendance.conclure(m(55), "plus") == "plus"
    assert tendance.conclure(m(30), None) == tendance.conclure(m(45), "moins") == "moins"
    assert {tendance.conclure(*x) for x in ((m(70), "moins"), (m(30), "plus"), (m(45), "plus"), (m(55), "moins"), (m(60), None), (m(40), "partage"))} == {"partage"}


def test_tendance_29_fevrier():
    c = tendance.Climat(avec_climat(fabriquer()).climat)
    assert len(c.par_hiver(dt.date(2028, 2, 20), dt.date(2028, 2, 29))) >= 67


def test_annexe_en_panne_n_empeche_rien(tmp_path, monkeypatch):
    """Une panne de la frise ou de la tendance ne doit pas arrêter le calcul du danger."""
    e = fabriquer(faces=faces_partout())
    monkeypatch.setattr(calcul, "lire", lambda maintenant: e)
    calcul.calculer(dossier=tmp_path)                                     # sans climat : la tendance manque
    noms = {p.name for p in tmp_path.glob("*.json")}
    assert {"conditions.json", "grille.json", "meteo.json", "bulletin.json", "frise.json"} <= noms and "tendance.json" not in noms


def test_neige_en_trois_tiers_de_journee():
    """Le total du jour, réparti en 0–8 h, 8–16 h, 16–24 h : des entiers qui le refont exactement."""
    assert frise.repartir(10, [1, 1, 1]) == [4, 3, 3]
    assert frise.repartir(7, [0, 5.2, 0.1]) == [0, 7, 0]
    assert frise.repartir(0, [3, 0, 0]) == [0, 0, 0]
    assert frise.repartir(4, [0, 0, 0]) is None
    # il ne neige que la nuit (0–8 h) le 10e jour, dans tous les scénarios
    e = avec_longue(fabriquer(faces=faces_partout(), **METEO_FRISE), {
        "A": lambda j, h: 1.0 if j == 10 and h < 8 else 0, "B": lambda j, h: 0.8 if j == 10 and h < 8 else 0})
    f, _ = lancer_frise(e)
    for x in f["stations"].values():
        for j in x["jours"]:
            for nv, t in j["tiers_cm"].items():
                assert t is None or sum(x["med"] for x in t) == j["neige_cm"][nv]["med"]
        nuit = next(j for j in x["jours"] if j["date"] == "2026-12-20")
        haut = nuit["tiers_cm"]["haut"]
        assert nuit["neige_cm"]["haut"]["med"] > 0 and [x["max"] for x in haut[1:]] == [0, 0]
        assert haut[0]["min"] < haut[0]["med"] <= haut[0]["max"]   # deux scénarios : 1 et 0,8 mm par heure
