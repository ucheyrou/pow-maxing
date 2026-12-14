import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent } from 'react';
import type { Donnees } from '../donnees/chargement';
import { NEIGE, categorieDanger, nomStation } from '../donnees/format';
import { changer, lireEtat, useEtat } from '../etat';
import type { IdStation } from '../types/contrats';
import { BarreTemps, type ResumeJour } from './BarreTemps';
import { Commandes, Legende } from './Commandes';
import { bulletinFiable, calendrier, classer, distanceSurTrace, emprise, instant, meteoDuJour, obstacleAcces, optionsAcces, positionSurTrace, vuesFaces, type VueFace } from './donneesCarte';
import { Fiche } from './Fiche';
import { Liste } from './Liste';
import type { Couches, Fond, Moteur, Rappels } from './moteur';
import { creneauGrille } from './Rose';
import { calculerSurcouche } from './surcouche';
import './carte.css';

const MOBILE = matchMedia('(max-width: 820px)');
function useMobile(): boolean {
  const [m, setM] = useState(MOBILE.matches);
  useEffect(() => {
    const f = () => setM(MOBILE.matches);
    MOBILE.addEventListener('change', f);
    return () => MOBILE.removeEventListener('change', f);
  }, []);
  return m;
}
const noteDuJour = (vues: VueFace[], station: IdStation | 'toutes') => classer(vues, station).meilleures[0]?.q ?? null;
/** Hauteurs de la feuille du téléphone, en part de la zone de carte. */
const CRANS = [0.2, 0.56, 0.92];

export function CarteOnglet({ donnees }: { donnees: Donnees }) {
  const etat = useEtat();
  const mobile = useMobile();
  const [moteur, setMoteur] = useState<Moteur | null>(null);
  const [panne, setPanne] = useState(false);
  const [fond, setFond] = useState<Fond>('hiver');
  const [panneFond, setPanneFond] = useState(false);
  const [couches, setCouches] = useState<Couches>({ faces: true, neige: false, danger: false, pentes: false, rando: false, pistes: true });
  const [relief, setRelief] = useState(true);
  const [panneauCouches, setPanneauCouches] = useState(false);
  const [surcoucheAbsente, setSurcoucheAbsente] = useState(false);
  const [survolee, setSurvolee] = useState<string | null>(null);
  const [bulle, setBulle] = useState<{ id: string; x: number; y: number } | null>(null);
  const [indiceOption, setIndiceOption] = useState(0);
  const [dist, setDist] = useState<number | null>(null);
  const [cran, setCran] = useState(1);
  const refCarte = useRef<HTMLDivElement>(null);
  const refZone = useRef<HTMLDivElement>(null);
  const refDefile = useRef<HTMLDivElement>(null);

  // ── Données au créneau choisi ──
  const cal = useMemo(() => calendrier(donnees), [donnees]);
  const t = useMemo(() => instant(cal, etat.jour, etat.heure), [cal, etat.jour, etat.heure]);
  const vues = useMemo(() => vuesFaces(donnees, t, cal.heures.length), [donnees, t, cal]);
  const classement = useMemo(() => classer(vues, etat.station), [vues, etat.station]);
  const choisie = useMemo(() => vues.find((v) => v.face.id === etat.face) ?? null, [vues, etat.face]);
  const idChoisie = choisie?.face.id ?? null;
  const options = useMemo(() => (idChoisie ? optionsAcces(donnees, idChoisie, vues) : null), [donnees, idChoisie, vues]);
  const option = choisie && choisie.statut !== 'interdite' ? (options?.[indiceOption] ?? options?.[0])?.option ?? null : null;
  const resumes = useMemo<ResumeJour[]>(() => cal.jours.map((date, j) => ({
    date,
    ciel: meteoDuJour(donnees, etat.station, date)?.ciel ?? null,
    note: noteDuJour(vuesFaces(donnees, instant(cal, j, etat.heure), cal.heures.length), etat.station),
  })), [donnees, cal, etat.station, etat.heure]);

  // ── Actions ──
  const choisirFace = useCallback((id: string | null) => {
    const station = lireEtat().station;
    const laStation = donnees.faces?.features.find((f) => f.properties.id === id)?.properties.station;
    changer({ face: id, ...(id && laStation && station !== 'toutes' && station !== laStation ? { station: laStation } : {}) });
    if (id) setCran(1);
  }, [donnees.faces]);
  // La face change aussi par un lien ou le bouton « retour » : ce qu'on avait ouvert pour l'autre se referme.
  useEffect(() => {
    setIndiceOption(0);
    setDist(null);
    setBulle(null);
    refDefile.current?.scrollTo({ top: 0 });
  }, [etat.face]);
  const choisirStation = useCallback((station: IdStation | 'toutes') => changer({ station, face: null }), []);
  const changerTemps = useCallback((jour: number, heure: number) => changer({ jour, heure }), []);
  const basculer = (c: keyof Couches) => setCouches((x) => ({
    ...x, [c]: !x[c],
    // Neige et danger colorent tout le terrain : l'une remplace l'autre.
    ...(c === 'neige' && !x.neige ? { danger: false } : c === 'danger' && !x.danger ? { neige: false } : {}),
  }));

  const marges = useCallback((c = cran) => {
    if (!mobile) return { top: 56, right: 72, bottom: 70, left: 48 };
    const h = refZone.current?.clientHeight ?? 700;
    return { top: 16, right: 20, bottom: Math.round(h * Math.min(CRANS[1], CRANS[c])) + 12, left: 20 };
  }, [mobile, cran]);

  // ── Carte ──
  const rappels = useRef<Rappels>(null!);
  rappels.current = {
    choisir: (id) => { if (id) choisirFace(id); },
    survoler: (id, point) => { setSurvolee(id); setBulle(id && point ? { id, ...point } : null); },
    survolerTrace: (pos) => { if (option) setDist(pos ? distanceSurTrace(option, pos) : null); },
    fondEnPanne: () => setPanneFond(true),
  };
  const prete = donnees.faces !== null;
  useEffect(() => {
    let annule = false;
    let m: Moteur | null = null;
    import('./moteur').then(async ({ Moteur }) => {
      if (annule || !refCarte.current) return;
      const h = refZone.current?.clientHeight ?? 700;
      m = await Moteur.creer(refCarte.current, donnees, MOBILE.matches ? { top: 16, right: 16, bottom: Math.round(h * CRANS[1]), left: 16 } : { top: 40, right: 60, bottom: 70, left: 30 }, {
        choisir: (id) => rappels.current.choisir(id),
        survoler: (id, p) => rappels.current.survoler(id, p),
        survolerTrace: (p) => rappels.current.survolerTrace(p),
        fondEnPanne: () => rappels.current.fondEnPanne(),
      });
      if (annule) m.detruire();
      else {
        if (import.meta.env.DEV) (window as unknown as { __carte: unknown }).__carte = m.carte;
        setMoteur(m);
      }
    }).catch((e) => { console.error(e); if (!annule) setPanne(true); });
    return () => { annule = true; m?.detruire(); setMoteur(null); };
    // La carte n'est créée qu'une fois ; les données y sont poussées par les effets suivants.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prete]);

  useEffect(() => { moteur?.domaine(donnees); }, [moteur, donnees]);
  useEffect(() => { moteur?.fond(fond); setPanneFond(false); }, [moteur, fond]);
  useEffect(() => { moteur?.couches(couches); }, [moteur, couches]);
  useEffect(() => { moteur?.relief3d(relief); }, [moteur, relief]);
  useEffect(() => { moteur?.choisir(idChoisie); }, [moteur, idChoisie]);
  useEffect(() => { moteur?.faces(vues, etat.station); }, [moteur, vues, etat.station, idChoisie]);
  useEffect(() => { moteur?.survoler(survolee); }, [moteur, survolee]);
  useEffect(() => { moteur?.trace(option); }, [moteur, option]);
  useEffect(() => { moteur?.curseur(option && dist !== null ? positionSurTrace(option, dist) : null); }, [moteur, option, dist]);
  useEffect(() => { moteur?.changerMarges(marges()); }, [moteur, marges]);

  // Cadrage : la face choisie, sinon la station.
  const dernierCadre = useRef('toutes|');
  useEffect(() => {
    if (!moteur) return;
    const cle = `${etat.station}|${idChoisie ?? ''}`;
    if (cle === dernierCadre.current) return;
    const memeStation = dernierCadre.current.split('|')[0] === etat.station;
    dernierCadre.current = cle;
    moteur.changerMarges(marges());
    if (idChoisie) moteur.viserFace(idChoisie);
    else if (!memeStation || etat.station !== 'toutes') {
      const ici = donnees.faces?.features.filter((f) => etat.station === 'toutes' || f.properties.station === etat.station) ?? [];
      moteur.viserEmprise(emprise(ici.map((f) => f.geometry)));
    } else moteur.viserEmprise(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moteur, etat.station, idChoisie]);

  // Surcouche « neige partout » ou « danger partout »
  const mode = couches.neige ? 'neige' : couches.danger ? 'danger' : null;
  const iGrille = creneauGrille(donnees.grille, t);
  const fiable = bulletinFiable(donnees);
  useEffect(() => {
    if (!moteur) return;
    if (!mode) { setSurcoucheAbsente(false); return; }
    let annule = false;
    const calcul = iGrille === null ? Promise.resolve(null) : calculerSurcouche(mode, donnees.grille, donnees.terrain, iGrille, fiable);
    void calcul.then((image) => {
      if (annule) return;
      moteur.surcouche(image, donnees.terrain);
      setSurcoucheAbsente(!image);
    });
    return () => { annule = true; };
  }, [moteur, mode, iGrille, fiable, donnees.grille, donnees.terrain]);

  // ── Feuille du téléphone ──
  const geste = useRef<{ y: number; h: number; t: number; bouge: boolean } | null>(null);
  const refFeuille = useRef<HTMLElement>(null);
  const saisir = (e: PointerEvent) => {
    if (!mobile || !refFeuille.current) return;
    geste.current = { y: e.clientY, h: refFeuille.current.clientHeight, t: e.timeStamp, bouge: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const tirer = (e: PointerEvent) => {
    const g = geste.current;
    if (!g || !refFeuille.current || !refZone.current) return;
    if (Math.abs(e.clientY - g.y) > 6) g.bouge = true;
    if (!g.bouge) return;
    refFeuille.current.style.transition = 'none';
    refFeuille.current.style.height = `${Math.min(refZone.current.clientHeight * 0.95, Math.max(90, g.h + g.y - e.clientY))}px`;
  };
  const lacher = (e: PointerEvent) => {
    const g = geste.current;
    geste.current = null;
    if (!g || !refFeuille.current || !refZone.current) return;
    refFeuille.current.style.transition = '';
    refFeuille.current.style.height = '';
    if (!g.bouge) { setCran((c) => (c === 2 ? 1 : c + 1)); return; }
    const vitesse = (g.y - e.clientY) / Math.max(1, e.timeStamp - g.t);
    const part = (g.h + g.y - e.clientY) / refZone.current.clientHeight;
    if (Math.abs(vitesse) > 0.6) setCran((c) => Math.min(2, Math.max(0, c + Math.sign(vitesse))));
    else setCran(CRANS.reduce((m, x, i) => (Math.abs(x - part) < Math.abs(CRANS[m] - part) ? i : m), 0));
  };

  const vueBulle = bulle ? vues.find((v) => v.face.id === bulle.id) : null;

  return (
    <div className="cx" ref={refZone} data-cran={cran} style={{ '--feuille': `${CRANS[cran] * 100}%` } as CSSProperties}>
      <div className="cx-carte">
        <div className="cx-toile">
          <div className="cx-mapl" ref={refCarte} />
          {!moteur && !panne && <p className="cx-attente">Chargement de la carte…</p>}
          {panne && <p className="cx-attente cx-attente--panne">La carte ne peut pas s'afficher sur cet appareil. La liste des faces reste disponible.</p>}
          <Commandes ouvert={panneauCouches} ouvrir={setPanneauCouches} fond={fond} changerFond={setFond} couches={couches} basculer={basculer} relief={relief} changerRelief={setRelief} surcoucheAbsente={surcoucheAbsente} />
          <div className="cx-legende"><Legende /></div>
          {fond === 'hiver-simule' && (
            <p className={`cx-avis${panneFond ? ' cx-avis--panne' : ''}`} role="status">
              {panneFond ? (
                <>Hiver simulé incomplet : la photo de l'IGN, le relief ou le contour des forêts ne répond pas.{' '}
                  <button className="cx-lien-bouton" onClick={() => setFond('hiver')}>Revenir au fond Hiver</button></>
              ) : (
                <><b>Image simulée</b> à partir de photos d'été de l'IGN : un lendemain de chute de neige par beau temps, pas la neige d'aujourd'hui.</>
              )}
            </p>
          )}
          {vueBulle && bulle && (
            <div className="bulle" style={{ left: bulle.x, top: bulle.y }} role="presentation">
              <b>{vueBulle.face.nom}</b>
              <span>{nomStation(vueBulle.face.station)}</span>
              {vueBulle.statut === 'interdite' ? <strong>Ski hors piste interdit</strong> : (
                <>
                  <span>{vueBulle.n ? NEIGE[vueBulle.n].nom : 'Neige inconnue'}{vueBulle.q !== null && `, ${Math.round(vueBulle.q)} sur 100`}</span>
                  <span>{vueBulle.d !== null ? `Danger ${categorieDanger(vueBulle.d).nom.toLowerCase()}` : 'Danger inconnu'}</span>
                  {obstacleAcces(vueBulle) && <span>{obstacleAcces(vueBulle)}</span>}
                </>
              )}
            </div>
          )}
        </div>
        <BarreTemps cal={cal} t={t} resumes={resumes} changer={changerTemps} />
      </div>
      <aside className="cx-panneau" ref={refFeuille} aria-label={choisie ? 'Fiche de la face' : 'Meilleures faces'}>
        <button className="cx-poignee" aria-label={cran === 2 ? 'Réduire le panneau' : 'Agrandir le panneau'} onPointerDown={saisir} onPointerMove={tirer} onPointerUp={lacher} onPointerCancel={lacher}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setCran((c) => (c === 2 ? 0 : c + 1)); } }}><i /></button>
        <div className="cx-defile" ref={refDefile}>
          {choisie ? (
            <Fiche donnees={donnees} v={choisie} t={t} cal={cal} options={options} indiceOption={indiceOption} choisirOption={setIndiceOption}
              dist={dist} survolerDist={setDist} changerTemps={changerTemps} voirTrace={(o) => { if (mobile) setCran(0); moteur?.changerMarges(marges(0)); moteur?.viserTrace(o); }} fermer={() => choisirFace(null)} />
          ) : (
            <>
              {etat.face && donnees.faces && <p className="cx-alerte">Cette face n'existe plus dans nos données.</p>}
              <Liste donnees={donnees} station={etat.station} t={t} vues={vues} classement={classement} survolee={survolee} choisirStation={choisirStation} choisirFace={choisirFace} survoler={setSurvolee} />
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
