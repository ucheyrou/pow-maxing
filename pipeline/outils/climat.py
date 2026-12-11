"""La neige de la Vanoise depuis 1958 : ce qui est normal, et ce qu'ont donné les hivers qui ressemblent au nôtre.

    cd pipeline && uv run python outils/climat.py

À lancer une fois par an, en été. Lit les archives de la simulation S2M de Météo-France (un fichier de 11 Mo par année,
dont on ne garde que la Vanoise, sur terrain plat ; reprend où il s'est arrêté) et l'historique de l'oscillation
arctique de la NOAA. Écrit donnees/climat/neige_2400.json, que lit modele/tendance.py.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from powmax import config  # noqa: E402
from powmax.sources import _http, s2m  # noqa: E402

DOSSIER = config.CLIMAT / "s2m"
ALTITUDES = ("1800", "2100", "2400", "2700", "3000")
ALTITUDE = "2400"          # celle des faces, au milieu du domaine
PREMIERE = 1958
PAUSE = 1.0                # secondes entre deux fichiers
CM_PAR_MM = 0.83           # une neige fraîche à 120 kg/m³
AO = "https://ftp.cpc.ncep.noaa.gov/cwlinks/norm.daily.ao.cdas.z1000.19500101_current.csv"
AO_BASSE, AO_HAUTE = -1.0, 1.0


async def telecharger(client) -> None:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    derniere = dt.datetime.now(config.PARIS).year
    for annee in range(PREMIERE, derniere + 1):
        cible = DOSSIER / f"{annee}.csv"
        if cible.exists() and annee < derniere:
            continue
        garder = tuple(f";{a};-1;0;" for a in ALTITUDES)
        entete, lignes = await _http.lignes_csv_gz(
            client, s2m.FICHIER.format(a=annee), conditionnel=False, memoriser=False,
            prefiltre=lambda l: l.startswith(f"{config.MASSIF_BRA};") and any(g in l for g in garder))
        cols = entete.split(";")
        i = {c: cols.index(c) for c in ("dat", "altitude", "neigetot", "equivalent_eau")}
        sortie = [";".join(v[i[c]] for c in ("dat", "altitude", "neigetot", "equivalent_eau")) for v in (l.split(";") for l in lignes)]
        tmp = cible.with_suffix(".tmp")
        tmp.write_text("jour;altitude;hauteur_cm;equivalent_eau\n" + "\n".join(sorted(sortie)) + "\n", encoding="utf-8")
        tmp.replace(cible)
        print(annee, len(sortie), flush=True)
        await asyncio.sleep(PAUSE)


def lire() -> tuple[dt.date, list[float], list[int]]:
    """(premier jour, neige tombée chaque jour en cm, hauteur en cm), sans trou."""
    eau, haut = {}, {}
    for f in sorted(DOSSIER.glob("*.csv")):
        for l in f.read_text(encoding="utf-8").splitlines()[1:]:
            j, a, h, e = l.split(";")
            if a == ALTITUDE and e:
                d = dt.date(int(j[:4]), int(j[4:6]), int(j[6:8]))
                eau[d], haut[d] = float(e), float(h)
    jours = sorted(eau)
    if (jours[-1] - jours[0]).days + 1 != len(jours):
        raise SystemExit("il manque des jours dans les archives")
    # la neige tombée : ce que le manteau a pris de poids dans la journée
    return jours[1], [round(max(0.0, eau[b] - eau[a]) * CM_PAR_MM, 1) for a, b in zip(jours, jours[1:])], [round(haut[j]) for j in jours[1:]]


def effet_ao(texte: str, premier: dt.date, neige: list[float]) -> dict:
    """Neige moyenne en dix jours, de décembre à mars, selon l'oscillation arctique de ces dix jours."""
    ao = {}
    for l in texte.splitlines()[1:]:
        a, m, j, v = l.split(",")
        try:
            ao[dt.date(int(a), int(m), int(j))] = float(v)
        except ValueError:
            continue
    tas: dict[str, list[float]] = {"basse": [], "moyenne": [], "haute": []}
    for hiver in range(PREMIERE, premier.year + 200):
        d = dt.date(hiver, 12, 1)
        while d + dt.timedelta(9) < dt.date(hiver + 1, 4, 1):
            i = (d - premier).days
            x = [ao[k] for n in range(10) if (k := d + dt.timedelta(n)) in ao]
            if i >= 0 and i + 10 <= len(neige) and len(x) == 10:
                m = sum(x) / 10
                tas["basse" if m < AO_BASSE else "haute" if m > AO_HAUTE else "moyenne"].append(sum(neige[i:i + 10]))
            d += dt.timedelta(10)
    return {k: {"cm": round(sum(v) / len(v)), "n": len(v)} for k, v in tas.items()}


async def main() -> None:
    async with _http.nouveau_client() as client:
        await telecharger(client)
        rep = await _http.lire(client, AO)
    premier, neige, hauteur = lire()
    obj = {"altitude": int(ALTITUDE), "premier_jour": premier.isoformat(), "neige_cm": neige, "hauteur_cm": hauteur,
           "ao": effet_ao(rep.texte, premier, neige)}
    cible = config.CLIMAT / "neige_2400.json"
    cible.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    print(cible, len(neige), "jours", obj["ao"])


if __name__ == "__main__":
    asyncio.run(main())
