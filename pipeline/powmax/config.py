"""Configuration partagée : emprise, stations, horaires, chemins. Ne pas dupliquer ces valeurs ailleurs."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parents[2]
DONNEES = RACINE / "donnees"
CACHE = DONNEES / "cache"            # sorties normalisées des collecteurs
CLIMAT = DONNEES / "climat"          # neige de la Vanoise depuis 1958 (outils/climat.py)
ECHANTILLONS = DONNEES / "echantillons"  # vraies réponses du 10/12/2026, pour les tests hors ligne
MNT = DONNEES / "dem" / "mnt_10m_l93.tif"  # IGN LiDAR HD, 10 m, Lambert-93 (outils/mnt.py)
STATIQUE = RACINE / "web" / "public" / "data" / "statique"
DIRECT = RACINE / "web" / "public" / "data" / "direct"

PARIS = ZoneInfo("Europe/Paris")

# Emprise (lon min, lat min, lon max, lat max)
EMPRISE = (6.44, 45.19, 6.73, 45.48)

# Nom de client envoyé aux serveurs. Générique : jamais de nom, d'e-mail ni de nom de projet.
# On ne le change JAMAIS pour contourner un refus (voir CLAUDE.md).
AGENT_HTTP = "snow-conditions-bot/1.0"

MASSIF_BRA = 10                      # Vanoise : couvre les 3 Vallées et Orelle
REGION_EAWS = "FR-10"

JOURS_PREVISION = 7
JOURS_HISTORIQUE = 30                # passé rejoué par le modèle de neige
JOURS_FRISE = 15                     # la frise va de J−15 à J+15
HEURES_CRENEAUX = (9, 11, 13, 15)

# Mises à jour quotidiennes, heure de Paris. Justification dans CLAUDE.md.
HEURES_MAJ = ("05:45", "07:45", "09:30", "12:30", "16:45", "20:30")
MOIS_SAISON = (11, 12, 1, 2, 3, 4, 5)  # hors de ces mois, seule la première heure

ORIENTATIONS = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")


@dataclass(frozen=True)
class Station:
    id: str
    nom: str
    detail: str
    depart: tuple[float, float, int]      # lon, lat, alt du front de neige
    meteo: tuple[float, float]            # lon, lat du point météo
    niveaux: tuple[int, int, int]         # altitudes bas / milieu / haut
    pages_l3v: tuple[str, ...]            # slugs sur les3vallees.com
    postes: tuple[str, ...]               # noms dans les observations Météo-France


STATIONS: tuple[Station, ...] = (
    Station("courchevel", "Courchevel", "La Tania, Le Praz, Moriond",
            (6.6331, 45.4148, 1756), (6.635, 45.393), (1800, 2300, 2700), ("courchevel",), ("Courchevel",)),
    Station("meribel", "Méribel", "Mottaret, Brides-les-Bains",
            (6.5672, 45.3912, 1435), (6.585, 45.375), (1700, 2300, 2900), ("meribel", "brides-les-bains"), ("Meribel Mottaret",)),
    Station("menuires", "Les Menuires", "Saint-Martin-de-Belleville",
            (6.5388, 45.3230, 1815), (6.545, 45.325), (1800, 2300, 2800), ("les-menuires", "saint-martin-de-belleville"), ("Les Menuires",)),
    Station("valthorens", "Val Thorens", "",
            (6.5822, 45.2945, 2284), (6.585, 45.280), (2300, 2700, 3150), ("val-thorens",), ("VAL THORENS",)),
    Station("orelle", "Orelle", "Vallée de la Maurienne",
            (6.5461, 45.2077, 885), (6.580, 45.250), (2350, 2700, 3200), ("orelle",), ("Orelle",)),
)
STATION = {s.id: s for s in STATIONS}
