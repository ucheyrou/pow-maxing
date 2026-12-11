"""Un réveil ne refait les données qu'une fois par heure de mise à jour : le premier arrivé, pas les suivants."""
import json
from datetime import datetime

from powmax import reveil
from powmax.config import PARIS


def paris(texte: str) -> datetime:
    return datetime.fromisoformat(texte).replace(tzinfo=PARIS)


def test_dernier_rendez_vous():
    assert reveil.dernier_rendez_vous(paris("2026-12-12T05:45")) == paris("2026-12-12T05:45")
    assert reveil.dernier_rendez_vous(paris("2026-12-12T07:30")) == paris("2026-12-12T05:45")
    assert reveil.dernier_rendez_vous(paris("2026-12-12T05:30")) == paris("2026-12-11T20:30")
    assert reveil.dernier_rendez_vous(paris("2026-12-12T23:59")) == paris("2026-12-12T20:30")
    # hors saison, une seule mise à jour par jour ; le 31 mai est encore en saison
    assert reveil.dernier_rendez_vous(paris("2026-07-14T20:45")) == paris("2026-07-14T05:45")
    assert reveil.dernier_rendez_vous(paris("2026-06-01T05:30")) == paris("2026-05-31T20:30")
    # l'heure de la machine (UTC sur GitHub) ne change rien, même le jour du passage à l'heure d'été
    assert reveil.dernier_rendez_vous(datetime.fromisoformat("2027-03-28T05:00+00:00")) == paris("2027-03-28T05:45")


def test_premier_arrive_seulement():
    assert reveil.a_refaire(None, paris("2026-12-12T07:45"))                                 # site illisible
    assert reveil.a_refaire(paris("2026-12-12T05:46"), paris("2026-12-12T07:46"))            # 7 h 45 pas faite
    assert not reveil.a_refaire(paris("2026-12-12T07:45:30"), paris("2026-12-12T07:49"))     # déjà faite
    assert not reveil.a_refaire(paris("2026-12-12T05:46"), paris("2026-12-12T07:30"))        # réveil entre deux heures


def test_derniere_en_ligne(tmp_path):
    (tmp_path / "data" / "direct").mkdir(parents=True)
    (tmp_path / "data" / "direct" / "sources.json").write_text(json.dumps([
        {"id": "bera", "recupere_le": "2026-12-11T21:28:55+01:00"},
        {"id": "meteo", "recupere_le": "2026-12-11T21:28:56+01:00"},
        {"id": "jamais", "recupere_le": None},
    ]))
    assert reveil.derniere_en_ligne(tmp_path.as_uri()) == paris("2026-12-11T21:28:56")
    assert reveil.derniere_en_ligne((tmp_path / "absent").as_uri()) is None


def test_sortie(capsys, monkeypatch):
    monkeypatch.setattr(reveil, "derniere_en_ligne", lambda site: None)
    reveil.main("https://exemple.invalid/")
    sortie = capsys.readouterr()
    assert sortie.out == "utile=true\n" and "illisible" in sortie.err
