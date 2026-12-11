"""Au-delà de quinze jours : ce qui est normal, de quel côté penche la prévision saisonnière, ce qu'ont donné les hivers qui
ressemblent au nôtre, où en sont les grands phénomènes. Aucune prévision de jour : à cette distance, personne ne sait.

Testés depuis 1958 sur la neige de Vanoise et laissés de côté, faute d'effet : l'oscillation nord-atlantique (corrélation
0,05) et les ruptures du vortex polaire (23 fois sur 45 plus de neige que la médiane dans le mois qui suit).
"""
from __future__ import annotations

import datetime as dt
from math import comb

import numpy as np

from ..config import JOURS_FRISE
from .entrees import Entrees
from .frise import arrondi

HIVERS_NORMALE = 30                  # la normale : les trente derniers hivers complets
QUINZAINES, QUINZAINE = 2, 14        # deux fois quatorze jours : jusque-là, la prévision à six semaines est refaite chaque jour
MOIS = 3
DEBUT_SAISON, FIN_SAISON = (11, 1), (4, 30)
RESTE_MIN = 10                       # jours : en dessous, une fin de saison n'apprend plus rien
COMPARABLES_MIN = 5                  # hivers ; en dessous, aucune conclusion
HASARD = 0.12                        # « plutôt plus » : moins d'une chance sur huit que ce soit le hasard…
ECART_MIN = 0.2                      # … et au moins 20 % d'écart avec la normale
PART_NETTE = 65                      # % : la prévision saisonnière penche si deux scénarios sur trois sont du même côté
ONI_FORT, ONI_FAIBLE = 1.5, 0.5      # seuils de la NOAA, en °C
MILIEU = {"DJF": 1, "JFM": 2, "FMA": 3, "MAM": 4, "AMJ": 5, "MJJ": 6, "JJA": 7, "JAS": 8, "ASO": 9, "SON": 10, "OND": 11, "NDJ": 12}
AGE_ONI, AGE_AO, AGE_MANTEAU, AGE_SAISON = (dt.timedelta(days=d) for d in (150, 4, 5, 4))
JOURS_AO = 5                         # on retient la fin de la prévision : c'est elle qui regarde loin


# ───────────────────────────── calendrier ─────────────────────────────

def hiver_de(d: dt.date) -> int:
    """L'hiver 2027 va de l'automne 2026 à l'été 2027."""
    return d.year + (d.month >= 8)


def nom_hiver(h: int) -> str:
    return f"{h - 1}-{h % 100:02d}"


def _jour(annee: int, mois: int, jour: int) -> dt.date:
    """Le 29 février devient le 28 les années qui n'en ont pas."""
    try:
        return dt.date(annee, mois, jour)
    except ValueError:
        return dt.date(annee, mois, 28)


def _fin_de_mois(d: dt.date) -> dt.date:
    return dt.date(d.year + d.month // 12, d.month % 12 + 1, 1) - dt.timedelta(1)


def periodes(aujourdhui: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Deux quinzaines après la frise, puis les trois mois à venir, entiers pour que leur verdict ne change pas d'un jour
    à l'autre, jusqu'à fin avril. Hors saison : le début de l'hiver qui vient."""
    debut = aujourdhui + dt.timedelta(JOURS_FRISE + 1)
    fin = dt.date(hiver_de(debut), *FIN_SAISON)
    if debut > fin - dt.timedelta(RESTE_MIN):
        fin = dt.date(fin.year + 1, *FIN_SAISON)
    saison = dt.date(fin.year - 1, *DEBUT_SAISON)
    quinzaines = [(du, min(du + dt.timedelta(QUINZAINE - 1), fin)) for k in range(QUINZAINES)
                  if saison <= (du := debut + dt.timedelta(k * QUINZAINE)) <= fin - dt.timedelta(RESTE_MIN) and debut >= saison]
    mois: list[tuple[dt.date, dt.date]] = []
    du = max(saison, _fin_de_mois(aujourdhui) + dt.timedelta(1))
    while du <= fin and len(mois) < MOIS:
        au = _fin_de_mois(du)
        if not quinzaines or au > quinzaines[-1][1]:         # sinon les quinzaines l'ont déjà dit
            mois.append((du, au))
        du = au + dt.timedelta(1)
    return quinzaines + mois


# ───────────────────────────── climat ─────────────────────────────

class Climat:
    """Neige de chaque jour depuis 1958, à 2 400 m."""

    def __init__(self, brut: dict):
        self.premier = dt.date.fromisoformat(brut["premier_jour"])
        self.neige = np.array(brut["neige_cm"], float)
        self.hauteur = np.array(brut["hauteur_cm"], float)
        self.altitude = int(brut["altitude"])
        self.ao = brut.get("ao")

    def _rang(self, d: dt.date) -> int:
        return (d - self.premier).days

    def cumul(self, du: dt.date, au: dt.date) -> float | None:
        a, b = self._rang(du), self._rang(au)
        return float(self.neige[a:b + 1].sum()) if 0 <= a <= b < len(self.neige) else None

    def par_hiver(self, du: dt.date, au: dt.date) -> dict[int, float]:
        """{hiver: neige tombée entre ces deux dates du calendrier}, pour tous les hivers complets."""
        sortie = {}
        for h in range(self.premier.year, hiver_de(du)):
            k = hiver_de(du) - h
            x = self.cumul(_jour(du.year - k, du.month, du.day), _jour(au.year - k, au.month, au.day))
            if x is not None:
                sortie[h] = x
        return sortie

    def hauteurs(self, jour: dt.date) -> dict[int, float]:
        sortie = {}
        for h in range(self.premier.year, hiver_de(jour)):
            i = self._rang(_jour(jour.year - (hiver_de(jour) - h), jour.month, jour.day))
            if 0 <= i < len(self.hauteur):
                sortie[h] = float(self.hauteur[i])
        return sortie


def _derniers(valeurs: dict[int, float]) -> list[float]:
    return [valeurs[h] for h in sorted(valeurs)[-HIVERS_NORMALE:]]


def normale(valeurs: dict[int, float]) -> dict:
    return {k: arrondi(np.percentile(_derniers(valeurs), p)) for k, p in (("p10", 10), ("p50", 50), ("p90", 90))}


def verdict(valeurs: list[float], mediane: float) -> str | None:
    """Les hivers comparables tombent-ils du même côté de la médiane, plus que le hasard ne le ferait, et nettement ?"""
    n = len(valeurs)
    if n < COMPARABLES_MIN:
        return None
    queue = lambda k: sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n
    m = float(np.median(valeurs))
    if queue(sum(x > mediane for x in valeurs)) <= HASARD and m >= (1 + ECART_MIN) * mediane:
        return "plus"
    if queue(sum(x < mediane for x in valeurs)) <= HASARD and m <= (1 - ECART_MIN) * mediane:
        return "moins"
    return "partage"


# ───────────────────────────── prévision saisonnière ─────────────────────────────

class Saison:
    """La prévision saisonnière du centre européen, ramenée à la neige d'ici.

    Ses millimètres ne se comparent pas à notre neige : sa maille fait 36 km, et ses hivers sont plus réguliers que les
    vrais. On n'en retient que l'écart de ses scénarios à leur propre normale, et on l'applique à nos trente derniers
    hivers, qui donnent la fourchette.
    """

    def __init__(self, brut: dict):
        self.premier = dt.date.fromisoformat(brut["premier_jour"])
        self.mm = np.array(brut["membres"], float)              # (scénarios, jours)
        n = self.mm.shape[1]
        self.normale, self.ecart_t = np.full(n, np.nan), np.full(n, np.nan)
        for x in reversed(brut["normales"]):                    # les mois, puis les semaines, qui priment
            a, b = self._rang(x["du"]), self._rang(x["au"]) + 1
            k = slice(max(a, 0), max(b, 0))
            self.normale[k] = x["mm"] / (b - a)
            self.ecart_t[k] = np.nan if x["ecart_t"] is None else x["ecart_t"]

    def _rang(self, jour) -> int:
        return ((dt.date.fromisoformat(jour) if isinstance(jour, str) else jour) - self.premier).days

    def _median(self, n: int) -> float:
        """Le total de n jours qu'une période sur deux dépasse, pour une moyenne de 1 : un peu moins, car quelques
        grosses tempêtes tirent la moyenne vers le haut. Mesuré sur toutes les périodes lointaines de la prévision."""
        totaux = [self.mm[:, i:i + n].sum(1) for i in range(JOURS_FRISE + 1, self.mm.shape[1] - n + 1, n // 2)]
        return float(np.median(np.concatenate([x / x.mean() for x in totaux if x.mean() > 0])))

    def periode(self, du: dt.date, au: dt.date, neige: list[float]) -> dict | None:
        """`neige` : ce qui est tombé ici à la même période, les trente derniers hivers."""
        a, b = self._rang(du), self._rang(au) + 1
        if a < 0 or b > self.mm.shape[1] or np.isnan(self.normale[a:b]).any():
            return None
        totaux = self.mm[:, a:b].sum(1) / self.normale[a:b].sum()           # 1 : la moyenne habituelle de ce modèle
        ecart_t = self.ecart_t[a:b]
        return dict(**{f"p{p}": arrondi(totaux.mean() * np.percentile(neige, p)) for p in (10, 50, 90)},
                    part=arrondi(100 * np.mean(totaux > self._median(b - a))),
                    ecart_t=None if np.isnan(ecart_t).any() else round(float(ecart_t.mean()), 1) + 0.0, scenarios=len(totaux))


def saison_du_jour(brut: dict | None, maintenant: dt.datetime) -> Saison | None:
    if not brut or maintenant - dt.datetime.fromisoformat(brut["recupere_le"]) > AGE_SAISON:
        return None
    return Saison(brut)


def conclure(modele: dict | None, hivers: str | None) -> str | None:
    """Deux indices, la prévision saisonnière et les hivers comparables : un seul suffit s'il est net et si l'autre ne
    penche pas du côté opposé."""
    if modele is None:
        return hivers
    part = modele["part"]
    if (part >= PART_NETTE and hivers != "moins") or (hivers == "plus" and part >= 50):
        return "plus"
    if (part <= 100 - PART_NETTE and hivers != "plus") or (hivers == "moins" and part <= 50):
        return "moins"
    return "partage"


# ───────────────────────────── phénomènes ─────────────────────────────

def _classe(ecart: float) -> int:
    """−2 La Niña forte, −1 La Niña, 0 neutre, 1 El Niño, 2 El Niño fort."""
    a = abs(ecart)
    return int(np.sign(ecart)) * (2 if a >= ONI_FORT else 1 if a >= ONI_FAIBLE else 0)


def _hiver_oni(x: dict) -> int:
    """L'hiver que cette saison renseigne : dès l'été, le Pacifique annonce l'hiver qui vient. Au printemps, il ne dit
    encore rien du suivant."""
    return x["annee"] + (MILIEU[x["saison"]] >= 7)


def enso(indices: dict | None, maintenant: dt.datetime, climat: Climat) -> dict | None:
    """El Niño, La Niña ou neutre, et les hivers passés qui leur ressemblent à la même saison."""
    table = (indices or {}).get("oni")
    if not table:
        return None
    x = table[-1]
    if maintenant.date() - dt.date(x["annee"], MILIEU[x["saison"]], 15) > AGE_ONI:
        return None
    meme = {_hiver_oni(y): y["ecart"] for y in table if y["saison"] == x["saison"] and y is not x}
    # dernier hiver dont on connaisse toute la neige : celui d'avant
    vus = {h: e for h, e in meme.items() if climat.premier.year < h < hiver_de(maintenant.date())}
    classe = _classe(x["ecart"])
    hivers = sorted(h for h, e in vus.items() if _classe(e) == classe)
    if len(hivers) < COMPARABLES_MIN and classe:          # trop rares : on prend tous ceux du même signe
        hivers = sorted(h for h, e in vus.items() if _classe(e) * classe > 0)
    avant = list(meme.values())
    return dict(hiver=_hiver_oni(x), saison=x["saison"], annee=x["annee"], ecart=x["ecart"], classe=classe,
                record=bool(classe and x["ecart"] * np.sign(classe) > max(e * np.sign(classe) for e in avant)), depuis=min(y["annee"] for y in table), hivers=hivers)


def oscillation(indices: dict | None, maintenant: dt.datetime, climat: Climat) -> dict | None:
    """Oscillation arctique : l'air froid reste au pôle (positive) ou descend vers nous (négative)."""
    x = (indices or {}).get("ao")
    if not x or maintenant.date() - dt.date.fromisoformat(x["date"]) > AGE_AO:
        return None
    m = np.array(x["membres"], float)
    garde = [i for i, j in enumerate(x["jours"]) if j >= maintenant.date().isoformat()]
    if len(garde) < JOURS_AO:
        return None
    m, jours = m[:, garde], [x["jours"][i] for i in garde]
    r = lambda v: round(float(v), 1) + 0.0
    q = lambda p: [r(v) for v in np.percentile(m, p, axis=0)]
    fin = m[:, -JOURS_AO:].mean(1)       # un chiffre par scénario
    return dict(date=x["date"], jours=jours, bas=q(10), median=q(50), haut=q(90), scenarios=len(m),
                fin=dict(p10=r(np.percentile(fin, 10)), p50=r(np.median(fin)), p90=r(np.percentile(fin, 90))), effet=climat.ao)


def manteau_actuel(s2m: dict | None, maintenant: dt.datetime, climat: Climat) -> dict | None:
    """Épaisseur de neige du jour, comparée à celle des trente derniers hivers à la même date."""
    cm = ((s2m or {}).get("plat_cm") or {}).get(str(climat.altitude))
    if cm is None:
        return None
    jour = dt.date.fromisoformat(s2m["date"])
    if maintenant.date() - jour > AGE_MANTEAU:
        return None
    h = climat.hauteurs(jour)
    derniers = [h[k] for k in sorted(h)[-HIVERS_NORMALE:]]
    return dict(date=s2m["date"], cm=arrondi(cm), normale=normale(h), rang=int(sum(x < cm for x in derniers)), sur=len(derniers))


def construire(e: Entrees) -> dict:
    if not e.climat:
        raise RuntimeError("donnees/climat/neige_2400.json absent : lancer outils/climat.py")
    climat = Climat(e.climat)
    nino = enso(e.indices, e.maintenant, climat)
    saison = saison_du_jour(e.saison, e.maintenant)
    lignes = []
    for du, au in periodes(e.maintenant.date()):
        tous = climat.par_hiver(du, au)
        derniers = _derniers(tous)
        mediane = float(np.median(derniers))
        # les hivers comparables ne parlent que pour un mois entier : sur quinze jours, c'est la loterie
        pareils = {h: tous[h] for h in nino["hivers"] if h in tous} if nino and nino["hiver"] == hiver_de(du) and du.day == 1 and au == _fin_de_mois(du) else {}
        modele = saison.periode(du, au, derniers) if saison else None
        passe = verdict(list(pareils.values()), mediane)
        lignes.append(dict(du=du.isoformat(), au=au.isoformat(), normale=normale(tous), modele=modele, verdict=conclure(modele, passe), verdict_hivers=passe,
                           au_dessus=sum(x > mediane for x in pareils.values()),
                           hivers=[dict(hiver=nom_hiver(h), cm=arrondi(x)) for h, x in pareils.items()]))
    if nino:
        del nino["hiver"]
        nino["hivers"] = [nom_hiver(h) for h in nino["hivers"]]
    return dict(genere_le=e.maintenant.isoformat(timespec="seconds"), altitude=climat.altitude, hivers_normale=HIVERS_NORMALE, depuis=climat.premier.year,
                periodes=lignes, manteau=manteau_actuel(e.s2m, e.maintenant, climat), enso=nino, ao=oscillation(e.indices, e.maintenant, climat))
