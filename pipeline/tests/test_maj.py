"""Une mise à jour ratée ne doit jamais remplacer de bonnes données, et doit se voir."""
import json
import re

import pytest

import powmax.maj as maj
import powmax.modele
import powmax.sources
from powmax.config import HEURES_MAJ, MOIS_SAISON, RACINE
from powmax.valider import Rapport

SOURCES = [{"id": "bera", "nom": "Bulletin", "etat": "ok"}]


@pytest.fixture
def site(tmp_path, monkeypatch):
    direct, cache = tmp_path / "direct", tmp_path / "cache"
    direct.mkdir()
    (direct / "conditions.json").write_text('{"genere_le": "ancien"}')
    (direct / ".maquette-conditions.json").touch()
    monkeypatch.setattr(maj, "DIRECT", direct)
    monkeypatch.setattr(maj, "CACHE", cache)

    def collecter():
        (direct / "sources.json").write_text(json.dumps(SOURCES))
        return SOURCES
    monkeypatch.setattr(powmax.sources, "collecter", collecter)
    monkeypatch.setattr(powmax.modele, "calculer", lambda dossier: (dossier / "conditions.json").write_text('{"genere_le": "nouveau"}'))
    return direct


def controle(monkeypatch, *erreurs):
    def valider(dossier):
        r = Rapport()
        assert json.loads((dossier / "conditions.json").read_text())["genere_le"] == "nouveau"
        r.erreurs += erreurs
        return r
    monkeypatch.setattr(maj, "valider", valider)


def etat(direct):
    return json.loads((direct / "conditions.json").read_text())["genere_le"], {e["id"]: e["etat"] for e in json.loads((direct / "sources.json").read_text())}


def test_publie_si_le_controle_passe(site, monkeypatch):
    controle(monkeypatch)
    assert maj.maj() == 0
    assert etat(site) == ("nouveau", {"bera": "ok"})
    assert not (site / ".maquette-conditions.json").exists()


def test_refuse_si_le_controle_trouve_une_erreur(site, monkeypatch):
    controle(monkeypatch, "danger trop bas")
    assert maj.maj() == 1
    assert etat(site) == ("ancien", {"bera": "ok", "calcul": "erreur"})


@pytest.mark.parametrize("ou", ["sources", "modele"])
def test_panne_imprevue(site, monkeypatch, ou):
    def casser(*a, **k):
        raise RuntimeError("panne")
    controle(monkeypatch)
    monkeypatch.setattr(*((powmax.sources, "collecter") if ou == "sources" else (powmax.modele, "calculer")), casser)
    assert maj.maj() == 1
    assert etat(site)[0] == "ancien" and etat(site)[1]["calcul"] == "erreur"


def test_l_erreur_s_efface_a_la_mise_a_jour_suivante(site, monkeypatch):
    controle(monkeypatch, "danger trop bas")
    maj.maj(), maj.maj()
    assert list(etat(site)[1]) == ["bera", "calcul"]           # une seule ligne, pas une par échec
    controle(monkeypatch)
    maj.maj()
    assert etat(site) == ("nouveau", {"bera": "ok"})


def test_une_frise_fausse_n_arrete_pas_la_mise_a_jour(site, monkeypatch):
    """Elle garde sa version d'avant, le reste est publié."""
    (site / "frise.json").write_text('"ancienne"')

    def calculer(dossier):
        (dossier / "conditions.json").write_text('{"genere_le": "nouveau"}')
        (dossier / "frise.json").write_text('"fausse"')
    monkeypatch.setattr(powmax.modele, "calculer", calculer)

    def valider(dossier):
        r = Rapport()
        r.a_retirer["frise.json"] = ["frise : la neige n'est pas celle de meteo.json"]
        return r
    monkeypatch.setattr(maj, "valider", valider)
    assert maj.maj() == 0
    assert etat(site) == ("nouveau", {"bera": "ok"}) and (site / "frise.json").read_text() == '"ancienne"'


def test_heures_de_mise_en_ligne():
    """GitHub met le site à jour aux heures annoncées, à l'heure de Paris."""
    texte = (RACINE / ".github" / "workflows" / "maj.yml").read_text(encoding="utf-8")
    crons = re.findall(r"- cron: '(\d+) (\d+) \S+ \S+ \S+'\n +timezone: Europe/Paris\n", texte)
    assert tuple(f"{int(h):02d}:{int(m):02d}" for m, h in crons) == HEURES_MAJ
    assert texte.count("- cron:") == len(HEURES_MAJ)
    # la première heure toute l'année, les autres en saison seulement (comme powmax.reveil)
    mois = [_mois_cron(m) for m in re.findall(r"- cron: '\S+ \S+ \S+ (\S+) \S+'", texte)]
    assert mois[0] == set(range(1, 13)) and all(m == set(MOIS_SAISON) for m in mois[1:])


def _mois_cron(champ: str) -> set[int]:
    if champ == "*":
        return set(range(1, 13))
    mois = set()
    for morceau in champ.split(","):
        debut, _, fin = morceau.partition("-")
        mois |= set(range(int(debut), int(fin or debut) + 1))
    return mois
