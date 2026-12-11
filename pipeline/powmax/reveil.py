"""Faut-il refaire les données ? Réponse pour un passage programmé de GitHub ou un réveil extérieur.

Depuis décembre 2026, GitHub lance ses passages programmés en retard, ou pas du tout. Un service extérieur réveille
donc aussi le workflow, aux minutes 30 et 45 des heures de mise à jour. Le premier arrivé après une heure de
HEURES_MAJ refait les données ; les suivants voient sur le site public qu'elles sont faites, et s'arrêtent.
Site illisible : on refait. Mieux vaut une mise à jour de trop qu'une de moins.

Bibliothèque standard seulement : le workflow lance ce module avec le Python de la machine, sans installer le pipeline.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import date, datetime, time, timedelta

from .config import AGENT_HTTP, HEURES_MAJ, MOIS_SAISON, PARIS


def heures_du_jour(jour: date) -> tuple[str, ...]:
    """Heures de mise à jour d'un jour : hors saison, la première seulement."""
    return HEURES_MAJ if jour.month in MOIS_SAISON else HEURES_MAJ[:1]


def dernier_rendez_vous(maintenant: datetime) -> datetime:
    """Dernière heure de mise à jour prévue, au plus tard maintenant."""
    ici = maintenant.astimezone(PARIS)
    for jour in (ici.date(), ici.date() - timedelta(days=1)):
        for h in reversed(heures_du_jour(jour)):
            moment = datetime.combine(jour, time.fromisoformat(h), tzinfo=PARIS)
            if moment <= ici:
                return moment
    raise ValueError("aucune heure de mise à jour la veille")  # impossible : chaque jour en a au moins une


def derniere_en_ligne(site: str) -> datetime | None:
    """Heure de la dernière collecte publiée sur le site ; None s'il ne répond pas ou ne se lit pas."""
    requete = urllib.request.Request(site.rstrip("/") + "/data/direct/sources.json",
                                     headers={"User-Agent": AGENT_HTTP})
    try:
        with urllib.request.urlopen(requete, timeout=20) as r:
            return max(datetime.fromisoformat(s["recupere_le"]) for s in json.load(r) if s.get("recupere_le"))
    except Exception:
        return None


def a_refaire(derniere: datetime | None, maintenant: datetime) -> bool:
    return derniere is None or derniere < dernier_rendez_vous(maintenant)


def main(site: str) -> None:
    """Écrit `utile=true` ou `utile=false` (pour GITHUB_OUTPUT), et la raison dans le journal."""
    maintenant = datetime.now(PARIS)
    derniere = derniere_en_ligne(site) if site else None
    refaire = a_refaire(derniere, maintenant)
    vu = f"{derniere.astimezone(PARIS):%d/%m à %H:%M}" if derniere else "illisible"
    print(f"Rendez-vous du {dernier_rendez_vous(maintenant):%d/%m à %H:%M}, dernière mise à jour en ligne : {vu}. "
          + ("On la refait." if refaire else "Déjà faite : rien à refaire."), file=sys.stderr)
    print(f"utile={'true' if refaire else 'false'}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
