import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, KeyboardEvent, PointerEvent } from 'react';
import { DEGRADE_QUALITE, NEIGE, couleurQualite, encreQualite, jourLong, jourParis, metres, motQualite, temperature } from '../donnees/format';
import type { EnTombant, Frise, GenreChute, IdNiveau, IdStation, JourFrise, SemaineFrise, Tiers } from '../types/contrats';
import { cap, jourComplet, jourParties, liste } from './calculs';
import { ORDRE_NIVEAUX } from './couleurs';
import { Manque } from './Section';

/** Passé, prévision détaillée, ou simple tendance : chacun a son dessin, pour qu'on ne les prenne pas l'un pour l'autre. */
type Temps = 'passe' | 'prevu' | 'tendance';
const LIB_NIVEAU: Record<IdNiveau, string> = { haut: 'Haut', milieu: 'Milieu', bas: 'Bas' };
const LIB_TEMPS: Record<Temps, string> = { passe: 'Passé', prevu: 'Prévision', tendance: 'Tendance' };
/** Centimètres par jour à partir desquels on parle d'une vraie chute (comme frise.py), et en dessous desquels ce n'est presque rien. */
const VRAIE_CHUTE = 10;
const PRESQUE_RIEN = 5;
/** Jours lointains : part des scénarios (%) à partir de laquelle une vraie chute vaut d'être annoncée. */
const POSSIBLE = 30;
const PROBABLE = 60;
/** La neige qui tombe : un mot sous la note dans la frise, une phrase dans le détail du jour. */
const CHUTE: Record<GenreChute, { mot: string; nom: string }> = {
  legere: { mot: 'légère', nom: 'légère' },
  dense: { mot: 'dense', nom: 'un peu dense' },
  lourde: { mot: 'lourde', nom: 'lourde' },
  ventee: { mot: 'ventée', nom: 'ventée' },
  mouillee: { mot: '+ pluie', nom: 'mêlée de pluie' },
};
/** Pour une ancienne frise gardée en mémoire, qui n'a pas encore cette ligne. */
const enTombant = (j: JourFrise, niveau: IdNiveau): EnTombant | null => j.en_tombant?.[niveau] ?? null;
/** La neige du jour en trois tiers de huit heures ; null pour une ancienne frise ou un jour que le modèle ne sait pas répartir. */
const TIERS = ['0–8 h', '8–16 h', '16–24 h'] as const;
const tiersDe = (j: JourFrise, niveau: IdNiveau): Tiers[] | null => {
  const t = j.tiers_cm?.[niveau];
  // une frise d'avant les fourchettes (gardée en mémoire) n'avait que trois nombres
  return t ? t.map((x) => (typeof x === 'number' ? { min: x, med: x, max: x } : x)) : null;
};
const texteTiers = (t: Tiers[]): string =>
  t.map((x, k) => `${x.med} cm de ${TIERS[k].replace('–', ' à ')}${x.max > x.med ? ` (jusqu'à ${x.max})` : ''}`).join(', ');

const JOUR_MOIS = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', timeZone: 'Europe/Paris' });
const midi = (date: string) => new Date(`${date}T12:00:00Z`);
const jourMois = (date: string): string => JOUR_MOIS.format(midi(date));
/** « du 14 au 20 déc. », « du 30 nov. au 6 déc. » */
const etendue = (du: string, au: string): string =>
  du === au ? `le ${jourMois(du)}` : `du ${du.slice(0, 7) === au.slice(0, 7) ? Number(du.slice(8)) : jourMois(du)} au ${jourMois(au)}`;
const entre = (a: number, b: number): string => `de ${a} à ${b}`;
const ecartJours = (a: string, b: string): number => Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000);
/** 34 % : « 3 chances sur 10 ». Jamais « aucune », jamais « toutes » : des scénarios n'épuisent pas ce qui peut arriver. */
function chances(pct: number): string {
  if (pct < 5) return "moins d'1 chance sur 10";
  if (pct >= 95) return 'plus de 9 chances sur 10';
  const n = Math.round(pct / 10);
  return `${n} chance${n > 1 ? 's' : ''} sur 10`;
}

/** Ce que dit la frise, en une phrase. */
function phrase(jours: JourFrise[], k0: number, niveau: IdNiveau): string {
  const cm = (j: JourFrise) => j.neige_cm[niveau].med;
  const chance = (j: JourFrise) => j.chute?.[niveau] ?? 0;
  const auj = cm(jours[k0]);
  const debut = auj >= 1 ? `${auj} cm aujourd'hui` : "Pas de neige aujourd'hui";
  const suite = jours.slice(k0 + 1);
  if (!suite.length) return `${debut}.`;
  const chute = suite.findIndex((j) => (j.chute ? chance(j) >= POSSIBLE : cm(j) >= VRAIE_CHUTE));
  if (chute === 0) return `${debut}, puis ${cm(suite[0])} cm demain.`;
  const avant = chute < 0 ? suite : suite.slice(0, chute);
  const total = avant.reduce((t, j) => t + cm(j), 0);
  const attente = `${debut}, puis ${total < PRESQUE_RIEN ? 'presque rien' : `${total} cm`} d'ici ${jourComplet(avant[avant.length - 1].date)}`;
  // beaucoup de petites chances ne font pas une annonce, mais les additionner pour dire « rien » serait faux
  if (chute < 0) return total >= 2 * VRAIE_CHUTE ? `${attente}, sans qu'un jour ressorte.` : `${attente} : pas de vraie chute en vue.`;
  const j = suite[chute];
  if (!j.chute) return `${attente}. Prochaine vraie chute : ${cm(j)} cm ${jourComplet(j.date)}.`;
  const mieux = suite.slice(chute).reduce((a, b) => (chance(b) > chance(a) ? b : a));
  return `${attente}. Une vraie chute est ${chance(j) >= PROBABLE ? 'probable' : 'possible'} à partir de ${jourComplet(j.date)}${mieux === j ? '' : `, surtout ${jourComplet(mieux.date)}`} (${chances(chance(mieux))}).`;
}

function Detail({ j, temps, dans, niveaux, niveau }: { j: JourFrise; temps: Temps; dans: number; niveaux: { id: IdNiveau; alt: number }[]; niveau: IdNiveau }) {
  const n = j.neige_cm[niveau];
  const c = enTombant(j, niveau);
  const fourchette = (v: { min: number; max: number }) => (v.max > v.min ? ` (${entre(v.min, v.max)})` : '');
  const quand = dans === 0 ? "aujourd'hui" : dans === 1 ? 'demain' : dans === -1 ? 'hier' : dans > 0 ? `dans ${dans} jours` : `il y a ${-dans} jours`;
  return (
    <div className="prev-frise__detail" aria-live="polite">
      <p className="prev-frise__quand">
        <strong>{cap(jourLong(j.date))}</strong> <span className="prev-petit">{quand}</span>
        <span className={`prev-frise__temps prev-frise__temps--${temps}`}>{LIB_TEMPS[temps]}</span>
      </p>
      <dl className="prev-faits">
        <div>
          <dt>{temps === 'passe' ? 'Neige tombée' : 'Neige attendue'}</dt>
          <dd>{n.med} cm{fourchette(n)}</dd>
          <dd className="prev-petit">
            {niveaux.filter((x) => x.id !== niveau).map((x) => `${j.neige_cm[x.id].med} cm à ${metres(x.alt)}`).join(', ')}
          </dd>
          {(() => { const t = tiersDe(j, niveau); return t && n.med > 0 && <dd className="prev-petit">{cap(texteTiers(t))}</dd>; })()}
          {j.chute && <dd className="prev-petit">10 cm ou plus : {chances(j.chute[niveau])}</dd>}
        </div>
        <div>
          <dt>Cumul sur 7 jours</dt>
          <dd>{j.cumul7_cm[niveau]} cm</dd>
          {j.mesure && <dd className="prev-petit">Mesuré le matin par la station : {j.mesure.cm} cm à {metres(j.mesure.alt)}</dd>}
        </div>
        <div>
          <dt>{temps === 'passe' ? 'Neige quand elle est tombée' : 'Neige quand elle tombera'}</dt>
          {c ? (
            <>
              <dd>{c.q} sur 100, {CHUTE[c.genre].nom}{fourchette({ min: c.q_min, max: c.q_max })}</dd>
              <dd className="prev-petit">{temperature(c.t)} et vent de {c.vent} km/h pendant la chute{c.pluie > 0 ? `, ${c.pluie} % de l'eau en pluie` : ''}</dd>
            </>
          ) : <dd>{n.med >= 1 ? 'non calculée' : temps === 'passe' ? "rien n'est tombé" : 'rien ne tombe'}</dd>}
        </div>
        <div>
          <dt>Qualité de la poudreuse</dt>
          <dd>{j.q === null ? 'non calculée' : <>{j.q} sur 100, {motQualite(j.q).toLowerCase()}{j.q_min !== null && j.q_max !== null ? fourchette({ min: j.q_min, max: j.q_max }) : ''}</>}</dd>
          {j.mieux !== null && <dd className="prev-petit">{j.mieux} sur les meilleures faces</dd>}
        </div>
        <div>
          <dt>Neige dominante</dt>
          <dd>{j.type ? NEIGE[j.type].nom : 'inconnue'}</dd>
          {j.poudre !== null && <dd className="prev-petit">{j.poudre > 0 ? `poudreuse ou fraîche sur ${j.poudre} % du terrain` : 'plus de poudreuse ni de neige fraîche'}</dd>}
        </div>
      </dl>
    </div>
  );
}

function Semaine7({ s, niveau, debut, largeur, courante }: { s: SemaineFrise; niveau: IdNiveau; debut: number; largeur: number; courante: boolean }) {
  const n = s.neige_cm[niveau];
  return (
    <div className={`prev-frise__total ${courante ? 'prev-frise__total--courante' : ''}`} style={{ gridColumn: `${debut} / span ${largeur}` }}>
      <span className="prev-frise__colle">
        <strong className="chiffre">{n.med} cm</strong>
        {largeur >= 3 && <span className="prev-frise__fin">{n.max > n.min && ` (${n.min}–${n.max})`}{largeur >= 5 && <span className="prev-frise__etendue"> {etendue(s.du, s.au)}</span>}</span>}
      </span>
    </div>
  );
}

/** La neige et sa qualité, jour par jour, de quinze jours en arrière à quinze jours en avant. */
export function FriseNeige({ frise, station }: { frise: Frise | null; station: IdStation }) {
  const [niveau, setNiveau] = useState<IdNiveau>('haut');
  const [choisi, setChoisi] = useState<string | null>(null);
  const [survol, setSurvol] = useState<string | null>(null);
  const [bords, setBords] = useState({ gauche: false, droite: false });
  const defile = useRef<HTMLDivElement | null>(null);

  const s = frise?.stations?.[station];
  const jours = useMemo(() => s?.jours ?? [], [s]);
  const n = jours.length;
  const aujourdhui = jourParis();
  const k0 = Math.max(0, jours.findIndex((j) => j.date === aujourdhui));
  const fin = frise?.detail_jusqu_au ?? '';
  const temps = (date: string): Temps => (date < aujourdhui ? 'passe' : date > fin ? 'tendance' : 'prevu');

  // l'échelle des petites barres : le plus gros tiers de la frise (ou le jour entier, faute de tiers)
  const sommet = Math.max(5, ...jours.map((j) => { const t = tiersDe(j, niveau); return t ? Math.max(...t.map((x) => x.max)) : j.neige_cm[niveau].max; }));

  const pas = () => (defile.current ? defile.current.scrollWidth / Math.max(1, n) : 0);
  const regarderBords = useCallback(() => {
    const el = defile.current;
    if (el) setBords({ gauche: el.scrollLeft > 4, droite: el.scrollLeft < el.scrollWidth - el.clientWidth - 4 });
  }, []);
  /** Aujourd'hui un peu après le bord gauche : on voit d'où l'on vient et surtout ce qui arrive. */
  const versAujourdhui = useCallback((doux: boolean) => {
    const el = defile.current;
    if (!el || !n) return;
    const col = el.scrollWidth / n;
    const avant = Math.min(5, Math.floor(el.clientWidth / col / 4));
    el.scrollTo({ left: (k0 - avant) * col, behavior: doux ? 'smooth' : 'auto' });
  }, [n, k0]);
  useEffect(() => {
    versAujourdhui(false);
    regarderBords();
    const el = defile.current;
    if (!el) return;
    const o = new ResizeObserver(regarderBords);
    o.observe(el);
    return () => o.disconnect();
  }, [versAujourdhui, regarderBords]);

  if (!frise || !s || !n) return <Manque>La frise de la neige est indisponible pour l'instant : elle revient avec la prochaine mise à jour.</Manque>;

  const actif = jours.find((j) => j.date === (survol ?? choisi)) ?? jours[k0];
  const iActif = jours.indexOf(actif);
  const alt = s.niveaux.find((x) => x.id === niveau)?.alt;
  const nPasse = jours.filter((j) => temps(j.date) === 'passe').length;
  const nPrevu = jours.filter((j) => temps(j.date) === 'prevu').length;
  const nTendance = n - nPasse - nPrevu;
  const zones: { temps: Temps; debut: number; largeur: number; titre: string }[] = [
    { temps: 'passe', debut: 1, largeur: nPasse, titre: 'Passé' },
    { temps: 'prevu', debut: nPasse + 1, largeur: nPrevu, titre: 'Prévision' },
    { temps: 'tendance', debut: nPasse + nPrevu + 1, largeur: nTendance, titre: 'Tendance, à confirmer' },
  ];
  const semaines = s.semaines.map((w) => {
    const debut = jours.findIndex((j) => j.date === w.du) + 1;
    return { w, debut, largeur: jours.findIndex((j) => j.date === w.au) + 2 - debut };
  }).filter((x) => x.debut > 0 && x.largeur > 0);

  const texteJour = (j: JourFrise): string => {
    const v = j.neige_cm[niveau];
    const t = temps(j.date);
    const th = j.t?.[niveau];
    const tiers = tiersDe(j, niveau);
    return `${jourLong(j.date)}${j.date === aujourdhui ? ", aujourd'hui" : ''}, ${LIB_TEMPS[t].toLowerCase()} : ${th ? `de ${temperature(th.min)} à ${temperature(th.max)}, ` : ''}${v.med} cm de neige${v.max > v.min ? `, ${entre(v.min, v.max)}` : ''}${tiers && v.med > 0 ? ` (${texteTiers(tiers)})` : ''}${(() => { const c = enTombant(j, niveau); return c ? `, neige ${CHUTE[c.genre].nom} en tombant, ${c.q} sur 100` : ''; })()}${j.q === null ? '' : `, qualité ${j.q} sur 100${j.q_max! > j.q_min! ? `, ${entre(j.q_min!, j.q_max!)}` : ''}`}`;
  };
  const choisir = (k: number) => {
    const c = Math.max(0, Math.min(n - 1, k));
    setChoisi(jours[c].date);
    const el = defile.current?.querySelector<HTMLButtonElement>(`[data-jour="${jours[c].date}"]`);
    el?.focus({ preventScroll: true });
    el?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };
  const clavier = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!(e.target as HTMLElement).dataset.jour) return;
    const k = { ArrowRight: iActif + 1, ArrowLeft: iActif - 1, PageDown: iActif + 7, PageUp: iActif - 7, Home: 0, End: n - 1 }[e.key];
    if (k === undefined) return;
    e.preventDefault();
    setSurvol(null);
    choisir(k);
  };
  const survoler = (date: string) => (e: PointerEvent) => { if (e.pointerType === 'mouse') setSurvol(date); };

  return (
    <div className="prev-frise" onPointerLeave={() => setSurvol(null)}>
      <p className="prev-accord">{phrase(jours, k0, niveau)}</p>
      <div className="prev-frise__barreoutils">
        <div className="prev-choix" role="group" aria-label="Altitude">
          {ORDRE_NIVEAUX.map((id) => {
            const x = s.niveaux.find((y) => y.id === id);
            return x && <button key={id} className="prev-chip" aria-pressed={id === niveau} onClick={() => setNiveau(id)}><span className="prev-frise__lib">{LIB_NIVEAU[id]} </span><span className="chiffre">{metres(x.alt)}</span></button>;
          })}
        </div>
        <div className="prev-choix" role="group" aria-label="Faire défiler">
          <button className="prev-chip prev-frise__fleche" aria-label="Une semaine plus tôt" disabled={!bords.gauche} onClick={() => defile.current?.scrollBy({ left: -7 * pas(), behavior: 'smooth' })}>‹</button>
          <button className="prev-chip" onClick={() => { setChoisi(null); versAujourdhui(true); }}>Aujourd'hui</button>
          <button className="prev-chip prev-frise__fleche" aria-label="Une semaine plus tard" disabled={!bords.droite} onClick={() => defile.current?.scrollBy({ left: 7 * pas(), behavior: 'smooth' })}>›</button>
        </div>
      </div>

      <div className={`prev-frise__cadre ${bords.gauche ? 'prev-frise__cadre--g' : ''} ${bords.droite ? 'prev-frise__cadre--d' : ''}`}>
        <div className="prev-frise__defile" ref={defile} onScroll={regarderBords}>
          <div className="prev-frise__grille" style={{ '--n': n } as CSSProperties} onKeyDown={clavier} role="group" aria-label={`Neige et qualité jour par jour${alt ? `, à ${metres(alt)}` : ''}. Flèches gauche et droite pour changer de jour.`}>
            {zones.filter((z) => z.largeur > 0).map((z) => (
              <div key={z.temps} className={`prev-frise__zone prev-frise__zone--${z.temps}`} style={{ gridColumn: `${z.debut} / span ${z.largeur}` }}>
                <span className="prev-frise__colle">{z.titre}</span>
              </div>
            ))}
            {jours.map((j, k) => (
              <button
                key={j.date}
                data-jour={j.date}
                className={`prev-frise__jour ${j.date === aujourdhui ? 'prev-frise__jour--auj' : ''}`}
                style={{ gridColumn: k + 1 }}
                tabIndex={k === iActif ? 0 : -1}
                aria-pressed={j === actif}
                aria-label={texteJour(j)}
                onClick={() => { setSurvol(null); choisir(k); }}
                onPointerEnter={survoler(j.date)}
              />
            ))}
            {jours.map((j, k) => {
              const p = jourParties(j.date);
              return (
                <div key={j.date} className={`prev-frise__date ${j.date === aujourdhui ? 'prev-frise__date--auj' : ''}`} style={{ gridColumn: k + 1 }} aria-hidden="true">
                  <span>{j.date === aujourdhui ? 'Auj.' : cap(p.semaine)}</span>
                  <span className="chiffre">{j.date.slice(8)}/{j.date.slice(5, 7)}</span>
                </div>
              );
            })}

            <h3 className="prev-frise__titre prev-frise__titre--temp"><span className="prev-frise__colle">Température{alt ? ` à ${metres(alt)}` : ''}, max. et min.</span></h3>
            {jours.map((j, k) => {
              const t = j.t?.[niveau];
              return (
                <div key={j.date} className={`prev-frise__temp chiffre prev-frise__temp--${temps(j.date)}`} style={{ gridColumn: k + 1 }} aria-hidden="true">
                  {t ? <><span className={`prev-frise__tmax ${t.max > 0 ? 'prev-frise__tmax--doux' : ''}`}>{temperature(t.max)}</span><span className="prev-frise__tmin">{temperature(t.min)}</span></> : '·'}
                </div>
              );
            })}

            <h3 className="prev-frise__titre prev-frise__titre--neige"><span className="prev-frise__colle">Neige{alt ? ` à ${metres(alt)}` : ''}, en cm, par tranches de 8 h</span></h3>
            {jours.map((j, k) => {
              const v = j.neige_cm[niveau];
              const t = temps(j.date);
              const tiers = tiersDe(j, niveau);
              const haut = (cm: number) => `calc(${cm / sommet} * (100% - 22px))`;
              const dessus = tiers ? Math.max(...tiers.map((x) => x.med)) : v.med;
              return (
                <div key={j.date} className={`prev-frise__barre prev-frise__barre--${t}`} style={{ gridColumn: k + 1 }} aria-hidden="true">
                  {tiers ? (
                    <span className="prev-frise__tiers">
                      {tiers.map((x, n) => (
                        <span key={n} className="prev-frise__tranche">
                          {x.max > x.med && <span className="prev-frise__peut-etre" style={{ height: haut(x.max) }} />}
                          <span className={`prev-frise__trait ${x.med === 0 ? 'prev-frise__trait--vide' : ''}`} style={{ height: haut(x.med) }} />
                        </span>
                      ))}
                    </span>
                  ) : (
                    <>
                      {v.max > v.med && <span className="prev-frise__peut-etre" style={{ height: haut(v.max) }} />}
                      <span className="prev-frise__trait" style={{ height: haut(v.med) }} />
                    </>
                  )}
                  <span className={`prev-frise__cm chiffre ${v.med === 0 ? 'prev-frise__cm--zero' : ''}`} style={{ bottom: `calc(${haut(dessus)} + 3px)` }}>{v.med}</span>
                </div>
              );
            })}
            {jours.map((j, k) => {
              const v = j.neige_cm[niveau];
              return v.max > v.min && <div key={j.date} className="prev-frise__fourchette chiffre" style={{ gridColumn: k + 1 }} aria-hidden="true">{v.min}–{v.max}</div>;
            })}
            <div className="prev-frise__titre prev-frise__titre--total"><span className="prev-frise__colle">Total de la semaine</span></div>
            {semaines.map((x) => <Semaine7 key={x.w.du} s={x.w} niveau={niveau} debut={x.debut} largeur={x.largeur} courante={x.w.du <= aujourdhui && aujourdhui <= x.w.au} />)}

            <h3 className="prev-frise__titre prev-frise__titre--tombe"><span className="prev-frise__colle">Qualité de la neige qui tombe, sur 100</span></h3>
            {jours.map((j, k) => {
              const c = enTombant(j, niveau);
              return (
                <div
                  key={j.date}
                  className={`prev-frise__q prev-frise__tombe prev-frise__q--${c ? temps(j.date) : 'rien'}`}
                  style={{ gridColumn: k + 1, ...(c ? { '--fond': couleurQualite(c.q), color: encreQualite(c.q) } : {}) } as CSSProperties}
                  aria-hidden="true"
                >
                  <span className="prev-frise__note chiffre">{c ? c.q : '·'}</span>
                  {c && <span className="prev-frise__genre">{CHUTE[c.genre].mot}</span>}
                </div>
              );
            })}

            <h3 className="prev-frise__titre prev-frise__titre--qualite"><span className="prev-frise__colle">Qualité de la poudreuse, sur 100</span></h3>
            {jours.map((j, k) => (
              <div
                key={j.date}
                className={`prev-frise__q prev-frise__q--${j.q === null ? 'vide' : temps(j.date)}`}
                style={{ gridColumn: k + 1, ...(j.q === null ? {} : { '--fond': couleurQualite(j.q), color: encreQualite(j.q) }) } as CSSProperties}
                aria-hidden="true"
              >
                <span className="prev-frise__note chiffre">{j.q ?? '–'}</span>
                {j.q !== null && j.q_max! > j.q_min! && <span className="prev-frise__note-min chiffre">{j.q_min}–{j.q_max}</span>}
              </div>
            ))}
            {semaines.map((x) => x.w.q !== null && (
              <div key={x.w.du} className={`prev-frise__moyenne ${x.w.du <= aujourdhui && aujourdhui <= x.w.au ? 'prev-frise__total--courante' : ''}`} style={{ gridColumn: `${x.debut} / span ${x.largeur}` }}>
                <span className="prev-frise__colle">{x.largeur >= 3 && 'Moyenne '}<strong className="chiffre">{x.w.q}</strong></span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <Detail j={actif} temps={temps(actif.date)} dans={ecartJours(aujourdhui, actif.date)} niveaux={s.niveaux} niveau={niveau} />

      <ul className="prev-legende">
        <li className="prev-legende__item"><span className="prev-frise__cle prev-frise__cle--passe" aria-hidden="true" />tombée</li>
        <li className="prev-legende__item"><span className="prev-frise__cle prev-frise__cle--prevu" aria-hidden="true" />prévue</li>
        {nTendance > 0 && <li className="prev-legende__item"><span className="prev-frise__cle prev-frise__cle--tendance" aria-hidden="true" />tendance</li>}
        <li className="prev-legende__item"><span className="prev-frise__cle prev-frise__cle--tiers" aria-hidden="true"><span /><span /><span /></span>chaque jour : 0–8 h, 8–16 h, 16–24 h ; le chiffre, le total du jour</li>
        <li className="prev-legende__item"><span className="prev-frise__cle prev-frise__cle--peut-etre" aria-hidden="true" />jusqu'où elle peut monter</li>
        <li className="prev-legende__item">Neige mauvaise <span className="prev-comp__degrade" style={{ background: DEGRADE_QUALITE }} aria-hidden="true" /> excellente</li>
      </ul>
      <p className="prev-pied">
        Estimé par notre modèle. La neige qui tombe est notée telle qu'elle arrive, d'après la température, le vent et la pluie du même jour ; la poudreuse, telle qu'on la skiera sur les faces, une fois le soleil et le vent passés dessus. Le passé est recalculé avec la météo qu'il a fait. Jusqu'à {jourComplet(fin)}, c'est la prévision du reste du site.
        {nTendance > 0
          ? ` Ensuite, la moyenne de ${frise.n_scenarios > frise.scenarios.length ? `${frise.n_scenarios} scénarios ${frise.scenarios.length > 1 ? 'des modèles' : 'du modèle'} ${liste(frise.scenarios)}` : `${frise.scenarios.length} modèles mondiaux (${liste(frise.scenarios)})`} ; entre parenthèses ou sous le chiffre, ce qu'en voient huit sur dix. Plus c'est loin, moins c'est fiable.`
          : ' Les modèles mondiaux, qui donnent la suite, sont indisponibles.'}
      </p>
      <details className="prev-tableau">
        <summary>Voir en tableau</summary>
        <div className="prev-tableau__defile">
          <table>
            <thead><tr><th scope="col">Jour</th><th scope="col">Température</th><th scope="col">Neige (cm)</th><th scope="col">0–8 h / 8–16 h / 16–24 h</th><th scope="col">Fourchette</th><th scope="col">Sur 7 jours</th><th scope="col">En tombant</th><th scope="col">Qualité</th><th scope="col">Fourchette</th></tr></thead>
            <tbody>
              {jours.map((j) => {
                const v = j.neige_cm[niveau];
                const c = enTombant(j, niveau);
                return (
                  <tr key={j.date}>
                    <th scope="row">{cap(jourLong(j.date))}</th>
                    <td>{j.t?.[niveau] ? `${temperature(j.t[niveau].min)} / ${temperature(j.t[niveau].max)}` : '—'}</td>
                    <td>{v.med}</td><td>{(() => { const t = tiersDe(j, niveau); return t ? t.map((x) => (x.max > x.min ? `${x.med} (${x.min}–${x.max})` : x.med)).join(' / ') : '—'; })()}</td><td>{v.max > v.min ? `${v.min}–${v.max}` : ''}</td><td>{j.cumul7_cm[niveau]}</td>
                    <td>{c ? `${c.q}${c.q_max > c.q_min ? ` (${c.q_min}–${c.q_max})` : ''}, ${CHUTE[c.genre].mot}` : '—'}</td>
                    <td>{j.q ?? '—'}</td><td>{j.q !== null && j.q_max! > j.q_min! ? `${j.q_min}–${j.q_max}` : ''}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
