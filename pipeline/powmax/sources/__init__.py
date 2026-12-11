"""Collecteurs de données : `uv run python -m powmax.sources` ou `powmax.sources.collecter()`.

Chaque source tourne seule : une panne n'arrête jamais les autres. Si une source tombe, son cache précédent est
conservé et son état passe à `degrade` avec l'âge de la donnée. Écrit web/public/data/direct/sources.json.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta

from .. import config
from . import _http, bera, domaine, indices, longue, openmeteo, postes, s2m, saison

DELAI_SOURCE = 50.0                          # secondes, par source
SOURCES = (bera, openmeteo, s2m, postes, domaine, longue, saison, indices)
# Fichier de cache de chaque source (pour savoir si on peut retomber sur l'ancienne donnée).
CACHES = {"bera": config.CACHE / "bera.json", "meteo": config.CACHE / "meteo.json", "s2m": config.CACHE / "s2m.json",
          "postes": config.CACHE / "postes.json", "domaine": config.DIRECT / "domaine.json",
          "longue": config.CACHE / "longue.json", "saison": config.CACHE / "saison.json", "indices": config.CACHE / "indices.json"}
AGE_MAX = {"s2m": timedelta(days=2), "postes": timedelta(days=3), "indices": timedelta(days=4)}   # au-delà, la donnée est signalée vieille


def _age(depuis: datetime, maintenant: datetime) -> str:
    d = maintenant - depuis
    h = d.total_seconds() / 3600
    return f"{round(h)} h" if h < 48 else f"{d.days} jours"


def _en_datetime(texte: str | None) -> datetime | None:
    if not texte:
        return None
    try:
        d = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=config.PARIS)


async def _lancer(module, client, maintenant, ancien, attendre) -> dict:
    entree = {"id": module.ID, "nom": module.NOM, "role": module.ROLE, "url": module.URL, "etat": "ok",
              "date_donnee": None, "recupere_le": maintenant.isoformat(timespec="seconds"), "detail": None}
    try:
        if module is domaine:
            res = await asyncio.wait_for(module.collecter(client, attendre), DELAI_SOURCE)
        else:
            res = await asyncio.wait_for(module.collecter(client), DELAI_SOURCE)
    except asyncio.TimeoutError:
        erreur = f"délai dépassé ({int(DELAI_SOURCE)} s)"
    except _http.ErreurSource as e:
        erreur = str(e)
    except Exception as e:   # une source ne doit jamais faire tomber les autres
        erreur = f"erreur inattendue ({type(e).__name__}: {e})"
    else:
        entree["date_donnee"] = res.get("date_donnee")
        notes = [a for a in res.get("avertissements", []) if a]
        etat = "degrade" if res.get("degrade") else "ok"
        if module is bera:
            etat = {"a_jour": etat, "perime": "degrade", "absent": "erreur"}[res["etat_bulletin"]]
            if res["etat_bulletin"] != "a_jour":
                notes.insert(0, "bulletin avalanche périmé : le dernier ne couvre plus l'instant présent"
                             if res["etat_bulletin"] == "perime" else "aucun bulletin avalanche récent")
        d = _en_datetime(res.get("date_donnee"))
        if module.ID in AGE_MAX and d and maintenant - d > AGE_MAX[module.ID]:
            etat = "degrade"
            notes.insert(0, f"donnée ancienne ({_age(d, maintenant)})")
        entree["etat"], entree["detail"] = etat, " ; ".join(notes) or None
        return entree

    # Échec : on garde le cache précédent, s'il existe.
    entree["date_donnee"] = (ancien or {}).get("date_donnee")
    chemin = CACHES[module.ID]
    maquette = module is domaine and (config.DIRECT / ".maquette-domaine.json").exists()
    if chemin.exists() and not maquette:
        d = _en_datetime(entree["date_donnee"]) or datetime.fromtimestamp(chemin.stat().st_mtime, config.PARIS)
        entree["date_donnee"] = entree["date_donnee"] or d.isoformat(timespec="seconds")
        entree["etat"] = "degrade"
        entree["detail"] = f"{erreur} ; ancienne donnée conservée (âgée de {_age(d, maintenant)})"
    else:
        entree["etat"], entree["detail"] = "erreur", f"{erreur} ; aucune donnée en cache"
    return entree


async def _tout() -> tuple[list[dict], dict]:
    maintenant = datetime.now(config.PARIS)
    precedent = {e["id"]: e for e in (_http.lire_json(config.DIRECT / "sources.json") or []) if isinstance(e, dict)}
    async with _http.nouveau_client() as client:
        # `postes` doit finir avant l'assemblage de `domaine` (qui y lit la mesure de chaque station).
        t_postes = asyncio.ensure_future(_lancer(postes, client, maintenant, precedent.get("postes"), None))
        autres = [_lancer(m, client, maintenant, precedent.get(m.ID), t_postes if m is domaine else None)
                  for m in SOURCES if m is not postes]
        resultats = await asyncio.gather(t_postes, *autres)
    ordre = {m.ID: i for i, m in enumerate(SOURCES)}
    return sorted(resultats, key=lambda e: ordre[e["id"]]), {}


def collecter() -> list[dict]:
    debut = time.monotonic()
    etats, _ = asyncio.run(_tout())
    _http.ecrire_json(config.DIRECT / "sources.json", etats, compact=False)
    (config.DIRECT / ".maquette-sources.json").unlink(missing_ok=True)
    for e in etats:
        print(f"{e['id']:8s} {e['etat']:8s} {e['date_donnee'] or '-'}  {e['detail'] or ''}")
    print(f"collecte terminée en {time.monotonic() - debut:.1f} s")
    return etats
