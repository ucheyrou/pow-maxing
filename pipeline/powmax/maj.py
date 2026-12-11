"""Une mise à jour complète : collecte, calcul, contrôle, publication.

    uv run python -m powmax.maj

Le calcul s'écrit dans un dossier d'essai. Il n'est publié que si le contrôle ne trouve aucune erreur : sinon le site
garde la dernière version correcte, avec son heure, et l'onglet Méthode dit que la mise à jour a échoué.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

from .config import CACHE, DIRECT, PARIS
from .valider import valider


def _journal(message: str) -> None:
    ligne = f"{dt.datetime.now(PARIS):%Y-%m-%d %H:%M:%S}  {message}"
    print(ligne, flush=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / "maj.log").open("a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def _lire(fichier: Path, defaut):
    try:
        return json.loads(fichier.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def _signaler(probleme: str) -> None:
    """Une mise à jour ratée doit se voir sur le site, pas seulement dans le journal. La collecte suivante l'efface."""
    cible = DIRECT / "sources.json"
    etats = [e for e in _lire(cible, []) if e.get("id") != "calcul"]
    etats.append({
        "id": "calcul", "nom": "Calcul du site", "role": "Notes de neige et indices de danger", "url": "", "etat": "erreur",
        "date_donnee": _lire(DIRECT / "conditions.json", {}).get("genere_le"),
        "recupere_le": dt.datetime.now(PARIS).isoformat(timespec="seconds"), "detail": probleme,
    })
    tmp = DIRECT / ".sources.json.tmp"
    tmp.write_text(json.dumps(etats, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, cible)


def _publier(essai: Path) -> None:
    for f in sorted(essai.glob("*.json")):
        os.replace(f, DIRECT / f.name)
        (DIRECT / f".maquette-{f.name}").unlink(missing_ok=True)


def maj() -> int:
    debut = time.monotonic()
    DIRECT.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    # Dossier d'essai à côté du cache : même disque que le site, la publication est un simple renommage.
    with (CACHE / ".verrou").open("w") as verrou, tempfile.TemporaryDirectory(dir=CACHE, prefix=".essai-") as tmp:
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            _journal("une mise à jour est déjà en cours, rien à faire")
            return 0
        essai = Path(tmp)
        try:
            from .modele import calculer
            from .sources import collecter

            etats = collecter() or []
            pannes = [e["nom"] for e in etats if e["etat"] != "ok"]
            _journal("collecte terminée" + (f", en panne ou dégradé : {', '.join(pannes)}" if pannes else ""))
            calculer(dossier=essai)
            r = valider(essai)
        except Exception:  # noqa: BLE001 - toute panne, même imprévue, doit laisser l'ancienne version en place
            _journal("ÉCHEC du calcul, données précédentes conservées\n" + traceback.format_exc())
            _signaler("La dernière mise à jour a échoué : les notes et le danger affichés sont ceux du calcul précédent.")
            return 1
        # La frise et la tendance complètent le site : fausses, on garde leur version d'avant et on publie le reste.
        for nom, erreurs in r.a_retirer.items():
            (essai / nom).unlink(missing_ok=True)
            _journal(f"{nom} refusé par le contrôle : " + " ; ".join(erreurs[:4]))
        if r.erreurs:
            _journal(f"REFUSÉ par le contrôle, données précédentes conservées : {len(r.erreurs)} erreur(s)\n    " + "\n    ".join(r.erreurs[:8]))
            _signaler("La dernière mise à jour n'a pas passé le contrôle : les notes et le danger affichés sont ceux du calcul précédent.")
            return 1
        _publier(essai)
        _journal(f"publié en {time.monotonic() - debut:.0f} s" + (f", {len(r.avertissements)} avertissement(s) : " + " ; ".join(r.avertissements[:4]) if r.avertissements else ""))
        return 0


if __name__ == "__main__":
    sys.exit(maj())
