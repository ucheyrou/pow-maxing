"""Outils réseau communs : client générique, reprises, cache brut de développement, écriture atomique."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Callable

import httpx

from .. import config

BRUT = config.CACHE / "brut"
META_HTTP = config.CACHE / "meta_http.json"
DELAIS_REPRISE = (1.5, 4.0)          # deux reprises espacées, erreur réseau ou 5xx seulement
REJOUER = os.environ.get("POWMAX_BRUT") == "1"   # développement : relire donnees/cache/brut/ au lieu de télécharger


class ErreurSource(Exception):
    """Échec d'une source, message en français destiné à sources.json."""


class Refus(ErreurSource):
    """Le serveur refuse (401, 403, 429) : on s'arrête, sans autre tentative."""


@dataclass
class Reponse:
    statut: int
    contenu: bytes
    entetes: dict

    @property
    def texte(self) -> str:
        return self.contenu.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.contenu)


def nouveau_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": config.AGENT_HTTP},
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
        limits=httpx.Limits(max_connections=6),
    )


# Raison d'un 429 d'Open-Meteo : quelle limite d'appels est atteinte (celle d'une adresse partagée, sur GitHub).
LIMITES = {"minutely": "de la minute", "hourly": "de l'heure", "daily": "du jour", "monthly": "du mois"}


def _limite(r: httpx.Response) -> str:
    try:
        raison = str(r.json().get("reason", "")).lower()
    except Exception:  # corps illisible, pas du JSON, ou réponse lue en flux
        return ""
    return next((f", limite d'appels {nom} atteinte" for mot, nom in LIMITES.items() if mot in raison), "")


def _verifier(r: httpx.Response, url: str) -> None:
    if r.status_code in (401, 403, 429):
        limite = _limite(r) if r.status_code == 429 else ""
        raise Refus(f"refus du serveur (HTTP {r.status_code}) sur {httpx.URL(url).host}{limite}")
    if r.status_code >= 400 and r.status_code != 404:
        raise ErreurSource(f"HTTP {r.status_code} sur {httpx.URL(url).host}")


async def _avec_reprises(faire: Callable, url: str):
    """Exécute `faire()` ; 2 reprises espacées sur erreur réseau ou 5xx, jamais sur un refus."""
    derniere: Exception | None = None
    for essai in range(len(DELAIS_REPRISE) + 1):
        try:
            return await faire()
        except Refus:
            raise
        except (httpx.TransportError, _Serveur) as e:
            derniere = e
            if essai < len(DELAIS_REPRISE):
                await asyncio.sleep(DELAIS_REPRISE[essai])
    raise ErreurSource(f"réseau indisponible pour {httpx.URL(url).host} ({type(derniere).__name__})")


class _Serveur(Exception):
    pass


def _chemin_brut(nom: str) -> Path:
    return BRUT / nom


async def lire(client: httpx.AsyncClient, url: str, *, params: dict | None = None,
               headers: dict | None = None, brut: str | None = None) -> Reponse:
    """GET unique. 404 renvoyé tel quel (réponse normale pour un bulletin pas encore publié)."""
    if REJOUER and brut and _chemin_brut(brut).exists():
        return Reponse(200, _chemin_brut(brut).read_bytes(), {})

    async def faire():
        r = await client.get(url, params=params, headers=headers)
        if r.status_code >= 500:
            raise _Serveur()
        _verifier(r, url)
        return Reponse(r.status_code, r.content, dict(r.headers))

    rep = await _avec_reprises(faire, url)
    if REJOUER and brut and rep.statut == 200:
        BRUT.mkdir(parents=True, exist_ok=True)
        _chemin_brut(brut).write_bytes(rep.contenu)
    return rep


async def lire_si_change(client: httpx.AsyncClient, url: str, *, conditionnel: bool = True, brut: str | None = None):
    """GET d'un gros fichier texte. Renvoie INCHANGE si le serveur répond 304, sinon la réponse et une fonction qui la
    mémorise : à n'appeler qu'une fois le contenu lu, sinon un fichier mal formé ne serait jamais redemandé."""
    cond = {}
    if conditionnel:
        m = _meta().get(url, {})
        cond = {h: m[c] for h, c in (("If-None-Match", "etag"), ("If-Modified-Since", "last-modified")) if c in m}
    rep = await lire(client, url, headers=cond, brut=brut)
    if rep.statut == 304:
        return INCHANGE, lambda: None
    if rep.statut != 200:
        raise ErreurSource(f"HTTP {rep.statut} sur {httpx.URL(url).host}")
    return rep, lambda: _memoriser(url, {k.lower(): v for k, v in rep.entetes.items()})


# --- gros fichiers .csv.gz lus en flux ---------------------------------------------------

def _meta() -> dict:
    try:
        return json.loads(META_HTTP.read_text())
    except (OSError, ValueError):
        return {}


def _memoriser(url: str, entetes: dict) -> None:
    m = _meta()
    m[url] = {k: entetes[k] for k in ("etag", "last-modified") if k in entetes}
    ecrire_json(META_HTTP, m)


INCHANGE = object()


async def lignes_csv_gz(client: httpx.AsyncClient, url: str, *, prefiltre: Callable[[str], bool],
                        conditionnel: bool = True, brut: str | None = None, memoriser: bool = True):
    """Télécharge un .csv.gz en flux, décompresse au fil de l'eau, ne garde que les lignes retenues.

    `memoriser` : retenir la version du fichier, pour que la prochaine lecture conditionnelle ne le reprenne que changé.
    Renvoie (en-tête, lignes brutes retenues), ou INCHANGE si le serveur répond 304.
    """
    async def morceaux() -> AsyncIterator[bytes]:
        if REJOUER and brut and _chemin_brut(brut).exists():
            with open(_chemin_brut(brut), "rb") as f:
                while c := f.read(1 << 16):
                    yield c
            return
        cond = {}
        if conditionnel:
            m = _meta().get(url, {})
            if "etag" in m:
                cond["If-None-Match"] = m["etag"]
            if "last-modified" in m:
                cond["If-Modified-Since"] = m["last-modified"]
        async with client.stream("GET", url, headers=cond) as r:
            if r.status_code == 304:
                raise _NonModifie()
            if r.status_code >= 500:
                raise _Serveur()
            _verifier(r, url)
            if r.status_code == 404:
                raise ErreurSource(f"fichier introuvable sur {httpx.URL(url).host}")
            sortie = (BRUT / brut) if (REJOUER and brut) else None
            fh = None
            if sortie:
                BRUT.mkdir(parents=True, exist_ok=True)
                fh = open(sortie, "wb")
            try:
                async for c in r.aiter_raw():
                    if fh:
                        fh.write(c)
                    yield c
            finally:
                if fh:
                    fh.close()
            if memoriser:
                _memoriser(url, {k.lower(): v for k, v in r.headers.items()})

    async def faire():
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        reste = b""
        entete = None
        gardees: list[str] = []
        try:
            async for c in morceaux():
                bloc = reste + d.decompress(c)
                lignes = bloc.split(b"\n")
                reste = lignes.pop()
                for lb in lignes:
                    l = lb.decode("utf-8", errors="replace").rstrip("\r")
                    if entete is None:
                        entete = l
                    elif prefiltre(l):
                        gardees.append(l)
        except _NonModifie:
            return INCHANGE
        if reste:
            l = reste.decode("utf-8", errors="replace").rstrip("\r")
            if entete is not None and prefiltre(l):
                gardees.append(l)
        return entete, gardees

    return await _avec_reprises(faire, url)


class _NonModifie(Exception):
    pass


# --- écriture atomique -------------------------------------------------------------------

def ecrire_json(chemin: Path, objet, *, compact: bool = True) -> None:
    """Écrit dans un fichier temporaire du même dossier, puis renomme : jamais de fichier à moitié écrit."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=chemin.parent, prefix=f".{chemin.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(objet, f, ensure_ascii=False, separators=(",", ":") if compact else None,
                      indent=None if compact else 1, allow_nan=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, chemin)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def lire_json(chemin: Path):
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
