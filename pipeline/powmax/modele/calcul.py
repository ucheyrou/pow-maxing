"""Chef d'orchestre : entrées → simulation → qualité et danger par face → quatre fichiers JSON, et deux annexes."""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import traceback
from pathlib import Path

import numpy as np

from ..config import DIRECT, HEURES_CRENEAUX, HEURES_MAJ, ORIENTATIONS, PARIS, STATIONS
from . import danger, manteau, previsions, qualite, textes
from .entrees import Entrees, lire
from .meteo import Meteo

NH = len(HEURES_CRENEAUX)
ALTITUDES = tuple(range(1400, 3601, 200))        # 3 600 m : au-dessus du plus haut point skiable
PENTES = (20, 27, 30, 35, 40, 45)                # les seuils de la réduction élémentaire sont des points de la grille
PENTE_GRILLE = 30.0                              # pente type des cases de la grille
PARTS = np.array([0.25, 0.40, 0.35])             # poids du bas, du milieu et du haut de la face dans sa note
IDS = [s.id for s in STATIONS]


def colonnes_faces(faces: list[dict]) -> manteau.Colonnes:
    col = lambda k: np.repeat([float(f[k]) for f in faces], 3)
    bas, haut = np.array([f["alt_min"] for f in faces], float), np.array([f["alt_max"] for f in faces], float)
    # les extrémités exactes ne représentent rien : on prend à 12 % du bas et 8 % du haut
    alts = np.stack([bas + 0.12 * (haut - bas), np.array([f["alt_moy"] for f in faces], float), haut - 0.08 * (haut - bas)], 1)
    return manteau.Colonnes(np.repeat([IDS.index(f["station"]) for f in faces], 3), alts.ravel(), col("orientation_deg"),
                            col("pente_moy"), np.repeat([f["horizon"] for f in faces], 3, axis=0))


def colonnes_grille(faces: list[dict]) -> manteau.Colonnes:
    s, a, o = np.meshgrid(range(len(IDS)), ALTITUDES, range(8), indexing="ij")
    # horizon type : médiane des faces réelles de la station dans cette orientation, sinon 6° tout autour
    hz = np.full((len(IDS), 8, 36), 6.0)
    for i, ident in enumerate(IDS):
        for k, ori in enumerate(ORIENTATIONS):
            v = [f["horizon"] for f in faces if f["station"] == ident and f["orientation"] == ori]
            if v:
                hz[i, k] = np.median(v, axis=0)
    s, a, o = s.ravel(), a.ravel().astype(float), o.ravel()
    return manteau.Colonnes(s, a, o * 45.0, np.full(len(s), PENTE_GRILLE), hz[s, o])


def surface(meteo: Meteo, cols: manteau.Colonnes, hauteur: manteau.Hauteur, instants: list[int], trace=0.0) -> dict:
    """La neige d'un jeu de colonnes aux instants demandés, sans rien dire du danger."""
    f = manteau.forcer(meteo, cols)
    sim = manteau.simuler(f, instants)
    h = manteau.hauteur_totale(hauteur, cols, f, sim, meteo, instants)
    k = np.array(instants)
    vis = np.empty((len(k), len(cols)))
    for i, s in enumerate(IDS):
        q = cols.station == i
        st = meteo.stations[s]
        vis[:, q] = qualite.gene_visibilite(st.nebulosite[k][:, None], f.hr[k][:, q], st.precip_sim[k][:, None], f.vent[k][:, q])
    hn72 = manteau.cumul(f.neige, instants, 72)
    ty, note, _ = qualite.classer(sim, hn72, h, cols.alt, f.ta[k], vis, trace)
    return dict(f=f, sim=sim, h=h, vis=vis, hn72=hn72, type=ty, q=note)


def noter_faces(v: dict, nf: int):
    """Note et type de neige de chaque face : sa partie skiable, avec une remise si elle est courte.
    Renvoie (note, type, partie skiable), formes (K, faces), (K, faces), (K, faces, 3)."""
    r = lambda x: x.reshape(len(x), nf, 3)
    q3, t3, h3 = r(v["q"]), r(v["type"]), r(v["h"])
    ok = h3 >= qualite.HAUTEUR_MIN
    poids = PARTS[None, None, :] * ok
    total = poids.sum(2)
    qf = np.where(total > 0, (q3 * poids).sum(2) / np.maximum(total, 1e-9) - 12 * (1 - total), q3.mean(2))
    votes = np.stack([((t3 == n) * poids).sum(2) for n in range(9)], 2)
    tf = np.where(total > 0, votes.argmax(2), qualite.INSUFFISANTE)
    qf = np.clip(np.where(total > 0, np.maximum(qf, 3), np.minimum(qf, 10)), 0, 100)
    return np.rint(qf).astype(int), tf, ok


def evaluer(meteo: Meteo, cols: manteau.Colonnes, hauteur: manteau.Hauteur, instants: list[int], trace=0.0) -> dict:
    """Tout ce qu'il faut savoir d'un jeu de colonnes aux créneaux demandés : la neige et ce qui fait le danger."""
    v = surface(meteo, cols, hauteur, instants, trace)
    f, sim = v["f"], v["sim"]
    fp = manteau.forcer(meteo, cols, pessimiste=True)
    simp = manteau.simuler(fp, instants)
    fonte_j = np.array([simp["fonte_h"][(meteo.date == meteo.date[i]) & (np.arange(meteo.n) <= i)].sum(0) for i in instants])
    pluie12 = np.array([fp.pluie[max(0, i - 11): i + 1].sum(0) for i in instants])
    return dict(**v, hn24=manteau.cumul(f.neige, instants, 24),
                fragile=np.clip((sim["vieux"] - 5) / 7, 0, 1),       # vieille poudre sous la neige récente : 5 à 12 cm
                accu=simp["accu"], hn72p=manteau.cumul(f.charge, instants, 72), hn5jp=manteau.cumul(f.charge, instants, 120),
                fonte=fonte_j, pluie=pluie12)


def _ent(a) -> list[int]:
    return [int(x) for x in np.rint(np.asarray(a, float)).ravel()]


def calculer_tout(e: Entrees, details: dict | None = None) -> dict[str, dict]:
    """Fonction pure : entrées → {"conditions": …, "grille": …, "meteo": …, "bulletin": …}."""
    meteo = Meteo(e.meteo, e.maintenant)
    hauteur = manteau.Hauteur(e.s2m, e.postes, meteo)
    instants = [meteo.index[(j, h)] for j in meteo.jours for h in HEURES_CRENEAUX]
    nj = len(meteo.jours)

    # ── grille ──
    cg = colonnes_grille(e.faces)
    g = evaluer(meteo, cg, hauteur, instants)
    couche = sous_couche_fragile(e.bera)
    g["fragile"] *= couche
    forme = (len(IDS), len(ALTITUDES), 8)
    # fonte sur les pentes sud entre 2 000 et 2 800 m : le vrai signal de réchauffement pour les jours estimés
    zone = np.isin(cg.orient, (135, 180, 225)) & (cg.alt >= 2000) & (cg.alt <= 2800)
    indices = previsions.indices_jour(meteo, g["sim"]["fonte_h"][:, zone].mean(1))
    jb, etat = previsions.niveaux(e.bera, meteo, indices)
    sans_bulletin = np.repeat([j["force"] for j in jb], NH)
    vieux = 3.0 if meteo.age_h > 12 else 0.0            # météo de plus de 12 h : deux mises à jour manquées
    incert = np.repeat([0.0 if j["officiel"] else float(previsions.INCERTITUDE[i]) for i, j in enumerate(jb)], NH) + vieux
    gd = grille_danger(g, forme, jb, incert, sans_bulletin)
    grille = dict(jours=meteo.jours, heures=list(HEURES_CRENEAUX), stations=IDS, altitudes=list(ALTITUDES), orientations=list(ORIENTATIONS),
                  pentes=list(PENTES), q=_ent(g["q"]), n=[int(x) for x in g["type"].ravel()], d=_ent(gd))

    ecarts = previsions.ecarts_modeles(meteo)
    conditions = conditions_faces(e, meteo, hauteur, instants, jb, incert, sans_bulletin, ecarts, couche) if e.faces else {}
    genere = meteo.maintenant.isoformat(timespec="seconds")
    if details is not None:
        details.update(meteo=meteo, grille=g, forme=forme, danger=gd, jours=jb, indices=indices, etat=etat)
    return {
        "conditions": dict(genere_le=genere, prochaine_maj=prochaine_maj(meteo.maintenant), jours=meteo.jours, heures=list(HEURES_CRENEAUX), faces=conditions),
        "grille": grille,
        "meteo": previsions.json_meteo(meteo, jb, ecarts),
        "bulletin": previsions.json_bulletin(e.bera, jb, etat),
    } if nj else {}


def grille_danger(g, forme, jb, incert, sans_bulletin):
    """Danger [créneau][altitude][orientation][pente] : la station la plus défavorable, pente par pente."""
    k = g["accu"].shape[0]
    pire = lambda x: x.reshape((k, *forme)).max(1)                       # (K, A, 8)
    accu, hn72, hn5j, fonte, pluie, fragile = (pire(g[c]) for c in ("accu", "hn72p", "hn5jp", "fonte", "pluie", "fragile"))
    na, np_ = len(ALTITUDES), len(PENTES)
    out = np.empty((k, na, 8, np_))
    for c in range(k):
        j, matin = jb[c // NH], HEURES_CRENEAUX[c % NH] < 12
        niv = np.array([danger.niveau_bulletin(j, a, a, matin) for a in ALTITUDES])
        ecart = danger.ecart_versant(np.arange(8) * 45, j["orientations"])
        large = lambda x: np.broadcast_to(x[:, :, None], (na, 8, np_)).reshape(1, -1)
        d, *_ = danger.calculer(large(np.broadcast_to(niv[:, None], (na, 8))), np.tile(PENTES, na * 8), np.tile(np.repeat(ecart, np_), na),
                                large(accu[c]), large(hn72[c]), large(hn5j[c]), large(fonte[c]), large(pluie[c]), 0.0, 0.0,
                                incert[c:c + 1], sans_bulletin[c:c + 1], [j["officiel"]], large(fragile[c]))
        out[c] = d.reshape(na, 8, np_)
    return out


def sous_couche_fragile(bera: dict | None) -> bool:
    """Le bulletin cite-t-il une sous-couche fragile persistante (situation 3) ? Elle met des jours à se souder :
    on garde l'information pour toute la semaine, jusqu'au bulletin qui ne la cite plus."""
    return any(x.get("code") == 3 for x in (bera or {}).get("situations") or [])


def conditions_faces(e: Entrees, meteo: Meteo, hauteur, instants, jb, incert, sans_bulletin, ecarts, couche=False) -> dict:
    faces, nf, k = e.faces, len(e.faces), len(instants)
    cols = colonnes_faces(faces)
    trace = np.repeat([f["part_piste"] for f in faces], 3)
    v = evaluer(meteo, cols, hauteur, instants, trace)
    r = lambda x: x.reshape(k, nf, 3)
    t3, h3 = r(v["type"]), r(v["h"])
    qi, tf, ok = noter_faces(v, nf)

    # — danger —
    p90 = np.array([f["pente_p90"] for f in faces], float)
    ori = np.array([f["orientation_deg"] for f in faces], float)
    niv = np.array([[danger.niveau_bulletin(jb[c // NH], f["alt_min"], f["alt_max"], HEURES_CRENEAUX[c % NH] < 12) for f in faces] for c in range(k)])
    ecart = np.array([danger.ecart_versant(ori, jb[c // NH]["orientations"]) for c in range(k)])
    pire = lambda n: r(v[n]).max(2)
    accu, hn72p, hn5j, fonte, pluie = pire("accu"), pire("hn72p"), pire("hn5jp"), pire("fonte"), pire("pluie")
    piege, glacier = np.array([f["piege_terrain"] for f in faces]), np.array([f["glacier"] for f in faces], float)
    d, effets, reduction, niv, n_red = danger.calculer(niv, p90, ecart, accu, hn72p, hn5j, fonte, pluie, piege, glacier, incert, sans_bulletin,
                                                np.repeat([j["officiel"] for j in jb], NH), pire("fragile") * couche)
    di = np.rint(d).astype(int)
    di = np.where((d >= 60) & (di < 60), 60, di)

    f3, sim = v["f"], v["sim"]
    mi = np.arange(nf) * 3 + 1                       # colonne du milieu de chaque face
    comp = qualite.composantes({n: r(sim[n])[:, :, 1:].mean(2) for n in manteau.ETATS}, r(v["hn72"])[:, :, 1:].mean(2), h3[:, :, 1:].mean(2), r(v["vis"])[:, :, 1:].mean(2))
    neige_jour = {jour: f3.neige[meteo.date == jour].sum(0) for jour in sorted(set(meteo.date))}
    fonte_jour = {jour: sim["fonte_h"][meteo.date == jour].sum(0) for jour in sorted(set(meteo.date))}
    sortie = {}
    for x, face in enumerate(faces):
        m = mi[x]
        st = meteo.stations[face["station"]]
        jours = []
        for j, jour in enumerate(meteo.jours):
            s = slice(j * NH, (j + 1) * NH)
            q, dd, ty = qi[s, x], di[s, x], tf[s, x]
            # Aujourd'hui, seuls les créneaux à venir comptent pour choisir l'heure (dernier créneau sinon)
            possibles = [i for i, h in enumerate(HEURES_CRENEAUX) if j > 0 or h >= meteo.maintenant.hour] or [NH - 1]
            score_h = q * danger.facteur_score(dd)
            ib = max(possibles, key=lambda i: (score_h[i], q[i], -i))
            pc = j * NH + int(dd.argmax())           # le pire créneau décide du conseil et des explications
            fenetre = None
            if (ty == qualite.INSUFFISANTE).all():
                conseil = "non_skiable"
            elif dd.max() >= 60:
                conseil = "a_eviter"
                suivant = min(ib + 1, NH - 1)
                # Seule exception : la neige de printemps. Le danger y suit l'horloge (le soleil), pas le vent ni la
                # neige : on peut y aller tôt, si le créneau suivant reste sous 60 et si aucune règle de pente ne l'interdit.
                if ty[ib] == qualite.PRINTEMPS and ib <= 1 and dd[: suivant + 1].max() < 60 and not reduction[s, x].any() and not jb[j]["force"]:
                    conseil, fenetre = "prudence", HEURES_CRENEAUX[suivant]
            else:
                # « favorable » suppose un bulletin officiel : une estimation à cinq jours ne peut pas le dire.
                conseil = "favorable" if dd.max() < 40 and jb[j]["officiel"] else "prudence"
            exclue = conseil in ("a_eviter", "non_skiable")
            bj = jb[j]
            mj = meteo.masque_jour(j)
            ih = np.flatnonzero(mj)
            journee = ih[(meteo.heure[ih] >= 8) & (meteo.heure[ih] <= 17)]
            iv = journee[np.argmax(f3.vent[journee, m])]
            c = j * NH + ib
            niveau = int(niv[s, x].max())
            limites = [p["a"] for p in bj["paliers"] if p["a"] is not None]
            tranche = ""
            if limites and len({p["matin"] for p in bj["paliers"]} | {p["apres_midi"] for p in bj["paliers"]}) > 1:
                lim = limites[0]
                tranche = f" sous {textes.m(lim)}" if face["alt_max"] < lim - danger.MARGE_ALTITUDE else f" au-dessus de {textes.m(lim)}"
            vent_dir = float(st.direction[iv]) % 360
            facts = textes.facteurs({n: float(a[pc, x]) for n, a in effets.items()}, dict(
                niveau=int(niv[pc, x]), officiel=bj["officiel"], force=bj["force"], matin=HEURES_CRENEAUX[pc % NH] < 12, p90=p90[x],
                orient=face["orientation"], hn72=hn72p[pc, x], pluie=pluie[pc, x], vent_dir=vent_dir, face_vent=float(f3.face_vent[iv, m]),
                tranche=tranche, reduction=bool(reduction[pc, x])))
            jf = dict(
                date=jour, conseil=conseil,
                score=0 if exclue else int(round(float(score_h[ib]))),
                meilleure_heure=None if conseil == "non_skiable" else HEURES_CRENEAUX[ib],
                niveau_bera=niveau, bera_officiel=bj["officiel"], pente_limite=danger.pente_limite(n_red[s, x]),
                confiance=previsions.confiance_jour(meteo, j, ecarts[face["station"]][j], bj["officiel"]),
                fraiche_24h_cm=int(round(float(v["hn24"][s, m].max()))), fraiche_72h_cm=int(round(float(v["hn72"][s, m].max()))),
                epaisseur_cm=int(round(float((h3[c, x] * ok[c, x]).sum() / ok[c, x].sum() if ok[c, x].any() else h3[c, x].mean()))),
                t_min=int(round(float(f3.ta[ih, m].min()))), t_max=int(round(float(f3.ta[ih, m].max()))),
                vent_kmh=int(round(float(f3.vent[iv, m]))), rafales_kmh=int(round(float(st.rafales(cols.alt[m])[journee, 0].max()))),
                vent_dir=int(round(vent_dir)) % 360, soleil_h=int(f3.au_soleil[ih, m].sum()),
                composantes={n: int(round(float(a[c, x]))) for n, a in comp.items()}, facteurs=facts,
            )
            jf["resume"] = textes.resume(contexte(e, meteo, face, x, jour, j, jf, dict(
                v=v, f3=f3, sim=sim, h3=h3, t3=t3, tf=tf, c=c, ih=ih, iv=iv, cols=cols, neige_jour=neige_jour, fonte_jour=fonte_jour,
                fenetre=fenetre, reduction=bool(reduction[s, x].any()), p90=p90[x], niveau=niveau, force=bj["force"], s=s)))
            jours.append(jf)
        sortie[face["id"]] = dict(q=qi[:, x].tolist(), n=[qualite.TYPES[i] for i in tf[:, x]], d=di[:, x].tolist(), jours=jours)
    return sortie


def contexte(e, meteo: Meteo, face, x, jour, j, jf, z) -> dict:
    """Rassemble ce que la phrase peut dire de la face ce jour-là."""
    f3, cols, c, m, ih = z["f3"], z["cols"], z["c"], x * 3 + 1, z["ih"]
    e0 = meteo.index.get((jour, 8), ih[0])
    avant = [d for d in z["neige_jour"] if d <= jour]
    # la neige du jour même ne compte que si elle est tombée avant le créneau dont on parle
    ic = meteo.index[(jour, HEURES_CRENEAUX[c % NH])]
    tombe = {d: z["neige_jour"][d][m] for d in avant if d < jour} | {jour: f3.neige[ih[0]:ic + 1, m].sum()}
    derniere = next((d for d in sorted(tombe, reverse=True) if tombe[d] >= 4), None)
    fonte_date = next((d for d in reversed([d for d in avant if d < jour]) if z["fonte_jour"][d][m] >= 0.3), None)
    expo = ih[f3.expose[ih, m]]
    t3, h3 = [qualite.TYPES[t] for t in z["t3"][c, x]], z["h3"][c, x]
    alts = cols.alt[x * 3: x * 3 + 3]
    types_jour = z["tf"][z["s"], x]
    ty = qualite.TYPES[z["tf"][c, x]]
    humides = [h for h, t in zip(HEURES_CRENEAUX, types_jour) if t == qualite.HUMIDE]
    h_ok = h3 >= qualite.HAUTEUR_MIN
    bas_mince = None
    if not h_ok[0] and h_ok.any() and ty != "insuffisante":
        # altitude où l'on repasse 30 cm, par interpolation entre les trois points
        k = int(np.argmax(h_ok))
        a, b = h3[k - 1], h3[k]
        bas_mince = alts[k - 1] + (alts[k] - alts[k - 1]) * (30 - a) / max(b - a, 1)
    iv = z["iv"]
    sim = z["sim"]
    return dict(
        graine=f"{face['id']}{jour}", futur=j > 0, type=ty, orient=face["orientation"], alt_min=face["alt_min"], alt_max=face["alt_max"], p90=z["p90"],
        z_haut=alts[2], z_limite=(alts[0] + alts[1]) / 2 if t3[0] != t3[1] else (alts[1] + alts[2]) / 2,
        type_bas=t3[0], type_haut=t3[2], h_bas=h3[0], h_haut=h3[2], bas_mince=bas_mince, epaisseur=jf["epaisseur_cm"],
        hn_nuit=float(f3.neige[max(0, e0 - 13): e0 + 1, m].sum()), hn_jour=float(f3.neige[e0 + 1: e0 + 9, m].sum()), hn72=float(z["v"]["hn72"][c, m]),
        neuf=float(min(z["v"]["hn72"][c, m], sim["frais"][c, m] + sim["vieux"][c, m])),
        derniere=derniere, fonte_date=fonte_date, croute=float(sim["croute"][c, m]), vente=float(sim["vente"][c, m + 1]),
        vent=float(f3.vent[iv, m + 1]), vent_dir=jf["vent_dir"], face_vent=float(f3.face_vent[iv, m]),
        ancien=(dt.date.fromisoformat(jour) - dt.date.fromisoformat(derniere)).days if derniere else 30,
        nuages=float(meteo.stations[face["station"]].nebulosite[ih[9:17]].mean()),
        soleil_h=float(f3.au_soleil[ih, m].sum()), expo_h=len(expo), premier=int(meteo.heure[expo[0]]) if len(expo) else 0,
        t=float(f3.ta[meteo.index[(jour, 11)], m]), pluie=float(f3.pluie[ih, m].sum()) if f3.pluie[ih, m].sum() >= 2 else 0,
        heure=HEURES_CRENEAUX[c % NH], soupe=humides[0] if humides else None, visibilite=float(z["v"]["vis"][c, m]),
        conseil=jf["conseil"], niveau=z["niveau"], officiel=jf["bera_officiel"], facteurs=jf["facteurs"], fenetre=z["fenetre"],
        reduction=z["reduction"], sans_bulletin=z["force"],
    )


def prochaine_maj(maintenant: dt.datetime) -> str:
    for jours in (0, 1):
        d = maintenant.date() + dt.timedelta(jours)
        for h in HEURES_MAJ:
            t = dt.datetime.combine(d, dt.time.fromisoformat(h), PARIS)
            if t > maintenant:
                return t.isoformat()
    return maintenant.isoformat()


def ecrire(dossier: Path, nom: str, obj: dict) -> None:
    """Fichier temporaire puis renommage : le site ne lit jamais un fichier à moitié écrit."""
    dossier.mkdir(parents=True, exist_ok=True)
    tmp = dossier / f".{nom}.tmp"
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    os.replace(tmp, dossier / nom)
    (dossier / f".maquette-{nom}").unlink(missing_ok=True)


def calculer(verbeux: bool = False, maintenant: dt.datetime | None = None, dossier: Path = DIRECT) -> dict[str, dict]:
    t0 = time.monotonic()
    e = lire(maintenant)
    sorties = calculer_tout(e)
    # Les quatre fichiers sont tous prêts avant d'en écrire un seul.
    for nom in ("bulletin", "meteo", "grille", "conditions"):
        ecrire(dossier, f"{nom}.json", sorties[nom])
    # Les annexes complètent le site : une panne chez elles ne doit jamais retenir le danger du jour.
    from . import frise, tendance
    for nom, construire in (("frise", lambda: frise.construire(e, sorties)), ("tendance", lambda: tendance.construire(e))):
        try:
            ecrire(dossier, f"{nom}.json", construire())
        except Exception as x:  # noqa: BLE001
            traceback.print_exc()
            e.alertes.append(f"{nom}.json non calculé ({type(x).__name__} : {x})")
    if verbeux:
        print(f"{len(sorties['conditions']['faces'])} faces, bulletin {sorties['bulletin']['etat']}, {time.monotonic() - t0:.1f} s" + "".join(f"\n  attention : {a}" for a in e.alertes))
    return sorties
