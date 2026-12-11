import { Fragment, useCallback } from 'react';
import type { ReactNode } from 'react';
import { jourLong, metres } from '../donnees/format';
import type { Normale, PeriodeTendance, Tendance } from '../types/contrats';
import { cap, jourBref, liste, nombreFr } from './calculs';
import { AXE } from './couleurs';
import { Annonce, Infobulle, graduations, useCurseur, useLargeur } from './graphiques';
import { Manque } from './Section';

const MOIS = new Intl.DateTimeFormat('fr-FR', { month: 'long', timeZone: 'Europe/Paris' });
const JOUR_MOIS = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', timeZone: 'Europe/Paris' });
const midi = (date: string) => new Date(`${date}T12:00:00Z`);
const jourMois = (date: string): string => JOUR_MOIS.format(midi(date)).replace(/^1 /, '1er ');
const lendemain = (date: string): string => new Date(midi(date).getTime() + 86_400_000).toISOString().slice(0, 10);

interface Intervalle { du: string; au: string }
const moisEntiers = (p: Intervalle): boolean => p.du.endsWith('-01') && lendemain(p.au).endsWith('-01');
const unMois = (p: Intervalle): boolean => moisEntiers(p) && p.du.slice(0, 7) === p.au.slice(0, 7);
/** « janvier », « de janvier à mars », « du 27 déc. au 9 janv. » */
function nomPeriode(p: Intervalle): string {
  if (!moisEntiers(p)) return `du ${jourMois(p.du)} au ${jourMois(p.au)}`;
  const [a, b] = [p.du, p.au].map((d) => MOIS.format(midi(d)));
  return unMois(p) ? a : `${/^[aeiou]/.test(a) ? "d'" : 'de '}${a} à ${b}`;
}
/** Quand, dans une phrase. Des périodes qui se touchent n'en font qu'une. */
function quand(ps: Intervalle[]): string {
  const blocs: Intervalle[] = [];
  for (const p of [...ps].sort((a, b) => a.du.localeCompare(b.du))) {
    const b = blocs[blocs.length - 1];
    if (b && p.du <= lendemain(b.au)) b.au = p.au > b.au ? p.au : b.au;
    else blocs.push({ du: p.du, au: p.au });
  }
  return liste(blocs.map((b) => `${unMois(b) ? 'en ' : ''}${nomPeriode(b)}`));
}
const signe = (x: number): string => `${x > 0 ? '+' : ''}${nombreFr(x, 1)}`;

const SAISONS: Record<string, string> = {
  DJF: 'de décembre à février', JFM: 'de janvier à mars', FMA: 'de février à avril', MAM: 'de mars à mai', AMJ: "d'avril à juin", MJJ: 'de mai à juillet',
  JJA: 'de juin à août', JAS: 'de juillet à septembre', ASO: "d'août à octobre", SON: 'de septembre à novembre', OND: "d'octobre à décembre", NDJ: 'de novembre à janvier',
};
const VERDICT = { plus: 'Plutôt plus', moins: 'Plutôt moins', partage: 'Rien de net' } as const;

/** Nom du phénomène, comment appeler les hivers qui lui ressemblent, et en bref. */
function nomEnso(e: NonNullable<Tendance['enso']>): { titre: string; hivers: string; court: string } {
  const force = Math.abs(e.ecart) >= 2 ? ' très fort' : ' fort';
  if (e.classe === 0) return { titre: 'Ni El Niño ni La Niña', hivers: 'sans El Niño ni La Niña', court: 'Sans El Niño' };
  if (e.classe > 0) return { titre: `El Niño${e.classe === 2 ? force : ''}`, hivers: `à ${e.classe === 2 ? 'fort ' : ''}El Niño`, court: 'El Niño' };
  return { titre: `La Niña${e.classe === -2 ? `${force}e` : ''}`, hivers: `à ${e.classe === -2 ? 'forte ' : ''}La Niña`, court: 'La Niña' };
}

const milieu = (v: number[]): number => {
  const t = [...v].sort((a, b) => a - b), m = t.length >> 1;
  return t.length % 2 ? t[m] : (t[m - 1] + t[m]) / 2;
};

/** Ce qui fonde le verdict : de quel côté de l'habitude tombent les scénarios, puis les hivers comparables. */
function preuves(p: PeriodeTendance, enso: string | null): string[] {
  const cote = (dessus: number, sur: number) => (dessus * 2 >= sur ? { n: dessus, mot: 'au-dessus' } : { n: sur - dessus, mot: 'en dessous' });
  const sortie: string[] = [];
  if (p.modele) {
    const c = cote(Math.round(p.modele.part / 10), 10);
    sortie.push(`${c.n} scénarios sur 10 ${c.mot}`);
  }
  const sur = p.hivers.length;
  if (enso && p.verdict_hivers) {
    const c = cote(p.au_dessus, sur);
    const dePeu = p.verdict_hivers === 'partage' && c.n >= 0.75 * sur && Math.abs(milieu(p.hivers.map((h) => h.cm)) - p.normale.p50) < 0.2 * p.normale.p50;
    sortie.push(`${enso} : ${c.n} hivers sur ${sur} ${c.mot}${dePeu ? ', de peu' : ''}`);
  }
  return sortie;
}

/** La tendance en une phrase, sans jamais dire plus que les chiffres. */
function phrase(t: Tendance): string {
  const de = (v: PeriodeTendance['verdict']) => t.periodes.filter((p) => p.verdict === v);
  const plus = de('plus'), moins = de('moins');
  const fini = (s: string) => `${s.replace(/\.$/, '')}.`;       // « au 31 janv. » finit déjà par un point
  if (t.periodes.every((p) => p.verdict === null)) return "Ni prévision saisonnière ni hivers comparables pour l'instant : voici seulement ce qui est habituel.";
  if (plus.length && moins.length) return fini(`Plutôt plus de neige que d'habitude ${quand(plus)}, plutôt moins ${quand(moins)}`);
  if (plus.length || moins.length) return `${fini(`Plutôt ${plus.length ? 'plus' : 'moins'} de neige que d'habitude ${quand(plus.length ? plus : moins)}`)}${plus.length + moins.length < t.periodes.length ? ' Pour le reste, rien de net.' : ''}`;
  return "Rien de net : la suite de l'hiver ne penche ni vers plus ni vers moins de neige que d'habitude.";
}

/** Les températures, si toutes les périodes vont dans le même sens. 0,65 °C par 100 m, comme dans le modèle de neige. */
function temperatures(t: Tendance): string | null {
  const e = t.periodes.flatMap((p) => p.modele?.ecart_t ?? []);
  const doux = e.every((x) => x >= 0.7);
  if (!e.length || !(doux || e.every((x) => x <= -0.7))) return null;
  const [a, b] = [Math.min(...e.map(Math.abs)), Math.max(...e.map(Math.abs))].map(Math.round);
  const metresEcart = Math.round(Math.abs(e.reduce((s, x) => s + x, 0) / e.length) / 0.65) * 100;
  return `Il ferait aussi plus ${doux ? 'doux' : 'froid'}, ${a === b ? `d'environ ${a}` : `de ${a} à ${b}`} °C : la limite pluie-neige ${doux ? 'monterait' : 'descendrait'} d'environ ${metresEcart} m.`;
}

/** D'où vient cet avis, pour qu'on ne le prenne pas pour une prévision. */
function origine(t: Tendance): string | null {
  const modele = t.periodes.find((p) => p.modele)?.modele;
  const hivers = t.periodes.find((p) => p.verdict_hivers)?.hivers.length;
  const de = [...(modele ? [`de ${modele.scenarios} scénarios du modèle européen`] : []), ...(hivers ? [`des ${hivers} hivers qui ressemblent au nôtre depuis ${t.depuis}`] : [])];
  return de.length ? `Un indice, pas une prévision. Il vient ${liste(de)} : à cette distance, on se trompe souvent.` : null;
}

/* ───────────── Les périodes à venir ───────────── */

function Periodes({ t }: { t: Tendance }) {
  const avecModele = t.periodes.some((p) => p.modele);       // sans prévision saisonnière, on montre les hivers comparables
  const max = Math.max(50, ...t.periodes.flatMap((p) => [p.normale.p90, ...(avecModele ? [p.modele?.p90 ?? 0] : p.hivers.map((h) => h.cm))]));
  const ticks = graduations(0, max, 4);
  const echelle = Math.max(max, ticks[ticks.length - 1]) * 1.03;
  const x = (cm: number) => `${(100 * cm) / echelle}%`;
  const enso = t.enso && nomEnso(t.enso);
  const hivers = t.periodes.find((p) => p.hivers.length > 0)?.hivers ?? [];
  const groupes = [
    { titre: 'Dans deux à six semaines', lignes: t.periodes.filter((p) => !unMois(p)) },
    { titre: 'Mois par mois', lignes: t.periodes.filter(unMois) },
  ].filter((g) => g.lignes.length > 0);
  const point = (cle: string, cm: number, texte: string) => (
    <span key={cle} className={`prev-tend__point${cm < 0.15 * echelle ? ' prev-tend__point--gauche' : cm > 0.85 * echelle ? ' prev-tend__point--droite' : ''}`} style={{ left: x(cm) }} data-texte={texte} aria-hidden="true" />
  );
  return (
    <div className="prev-tend">
      <h3 className="prev-h3">Neige qui tombe à {metres(t.altitude)}</h3>
      <ul className="prev-legende">
        {avecModele && <li className="prev-legende__item"><span className="prev-tend__cle--modele" aria-hidden="true" />cet hiver d'après le modèle européen, 8 fois sur 10</li>}
        {!avecModele && enso && hivers.length > 0 && <li className="prev-legende__item"><span className="prev-tend__cle--point" aria-hidden="true" />hivers {enso.hivers} depuis {t.depuis}</li>}
        <li className="prev-legende__item"><span className="prev-tend__cle--plage" aria-hidden="true" />d'habitude, 8 hivers sur 10 des {t.hivers_normale} derniers</li>
        <li className="prev-legende__item"><span className="prev-tend__cle--mediane" aria-hidden="true" />hiver habituel</li>
      </ul>
      <div className="prev-tend__lignes">
        {groupes.map((g) => (
          <Fragment key={g.titre}>
            <h4 className="prev-tend__groupe">{g.titre}</h4>
            {g.lignes.map((p) => (
              <div className="prev-tend__ligne" key={`${p.du}${p.au}`}>
                <div className="prev-tend__nom">
                  <strong>{cap(nomPeriode(p))}</strong>
                  {p.modele && <span><b className="chiffre">{p.modele.p50} cm</b>, entre {p.modele.p10} et {p.modele.p90}</span>}
                  <span className="prev-petit">d'habitude {p.normale.p50} cm, entre {p.normale.p10} et {p.normale.p90}</span>
                </div>
                <div className="prev-tend__piste">
                  {ticks.map((v) => <span key={v} className="prev-tend__tick" style={{ left: x(v) }} aria-hidden="true" />)}
                  <span className="prev-tend__plage" style={{ left: x(p.normale.p10), width: x(p.normale.p90 - p.normale.p10) }} aria-hidden="true" />
                  <span className="prev-tend__mediane" style={{ left: x(p.normale.p50) }} aria-hidden="true" />
                  {p.modele && <span className="prev-tend__modele" style={{ left: x(p.modele.p10), width: x(p.modele.p90 - p.modele.p10) }} aria-hidden="true" />}
                  {p.modele && point('modele', p.modele.p50, `cet hiver : ${p.modele.p50} cm, entre ${p.modele.p10} et ${p.modele.p90}`)}
                  {!avecModele && p.hivers.map((h) => point(h.hiver, h.cm, `${h.hiver} : ${h.cm} cm`))}
                </div>
                <div className="prev-tend__verdict">
                  {p.verdict && <strong className={`prev-tend__mot--${p.verdict}`}>{VERDICT[p.verdict]}</strong>}
                  {preuves(p, enso && enso.court).map((texte) => <span key={texte} className="prev-petit">{texte}</span>)}
                </div>
              </div>
            ))}
          </Fragment>
        ))}
        <div className="prev-tend__ligne prev-tend__axe" aria-hidden="true">
          <div />
          <div className="prev-tend__echelle">{ticks.map((v, k) => <span key={v} style={{ left: x(v) }}>{v}{k === ticks.length - 1 ? ' cm' : ''}</span>)}</div>
          <div />
        </div>
      </div>
      <details className="prev-tableau">
        <summary>Voir en tableau</summary>
        <div className="prev-tableau__defile">
          <table>
            <thead>
              <tr>
                <th scope="col">Période</th><th scope="col">D'habitude (cm)</th><th scope="col">8 hivers sur 10</th>
                {avecModele && <><th scope="col">Cet hiver (cm)</th><th scope="col">8 fois sur 10</th><th scope="col">Scénarios au-dessus</th><th scope="col">Température</th></>}
                {hivers.map((h) => <th scope="col" key={h.hiver}>{h.hiver}</th>)}
              </tr>
            </thead>
            <tbody>
              {t.periodes.map((p) => (
                <tr key={`${p.du}${p.au}`}>
                  <th scope="row">{cap(nomPeriode(p))}</th><td>{p.normale.p50}</td><td>{p.normale.p10}–{p.normale.p90}</td>
                  {avecModele && (p.modele
                    ? <><td>{p.modele.p50}</td><td>{p.modele.p10}–{p.modele.p90}</td><td>{p.modele.part} %</td><td>{p.modele.ecart_t === null ? '' : `${signe(p.modele.ecart_t)} °C`}</td></>
                    : <><td /><td /><td /><td /></>)}
                  {hivers.map((h) => <td key={h.hiver}>{p.hivers.find((y) => y.hiver === h.hiver)?.cm ?? ''}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

/* ───────────── Les grands phénomènes ───────────── */

function Carte({ nom, titre, children, pied }: { nom: string; titre: string; children: ReactNode; pied: ReactNode }) {
  return (
    <article className="prev-phen">
      <p className="prev-petit">{nom}</p>
      <h3 className="prev-h3">{titre}</h3>
      {children}
      <p className="prev-phen__pied">{pied}</p>
    </article>
  );
}

function CarteEnso({ t }: { t: Tendance }) {
  const e = t.enso;
  if (!e) return <Carte nom="Le Pacifique" titre="El Niño : inconnu" pied="La mesure de la NOAA manque ou date trop."><span /></Carte>;
  const { titre, hivers } = nomEnso(e);
  const nets = t.periodes.filter((p) => p.verdict_hivers === 'plus' || p.verdict_hivers === 'moins');
  return (
    <Carte
      nom="Le Pacifique, qui joue sur tout l'hiver"
      titre={titre}
      pied={nets.length
        ? <>Les hivers {hivers} ont souvent été {liste(nets.map((p) => `${p.verdict_hivers === 'plus' ? 'plus' : 'moins'} neigeux ici ${quand([p])} (${p.verdict_hivers === 'plus' ? p.au_dessus : p.hivers.length - p.au_dessus} sur ${p.hivers.length})`))}.</>
        : t.periodes.every((p) => !p.verdict_hivers)
          ? <>Il n'apprend encore rien sur les mois à venir.</>
          : <>Les {e.hivers.length} hivers {hivers} n'ont montré aucun effet net ici.</>}
    >
      <p className="prev-phen__chiffre"><strong className="chiffre">{signe(e.ecart)} °C</strong> <span className="prev-petit">par rapport à la normale dans le Pacifique, {SAISONS[e.saison] ?? 'ces trois derniers mois'}.{e.record ? ` Du jamais-vu à cette saison depuis ${e.depuis}.` : ''}</span></p>
    </Carte>
  );
}

/** Éventail des scénarios : la médiane et huit scénarios sur dix. */
function Eventail({ ao }: { ao: NonNullable<Tendance['ao']> }) {
  const [ref, largeur] = useLargeur();
  const n = ao.jours.length;
  const g = { gauche: 26, droite: 34, haut: 6, bas: 18 };
  const hauteur = 118;
  const bas = Math.min(-2, ...ao.bas), haut = Math.max(2, ...ao.haut);
  const pas = n > 1 ? (largeur - g.gauche - g.droite) / (n - 1) : 0;
  const x = (i: number) => g.gauche + i * pas;
  const y = (v: number) => g.haut + ((haut - v) / (haut - bas)) * (hauteur - g.haut - g.bas);
  const indexDepuisX = useCallback((px: number) => (pas > 0 ? Math.max(0, Math.min(n - 1, Math.round((px - g.gauche) / pas))) : null), [pas, n, g.gauche]);
  const { i, props } = useCurseur(n, indexDepuisX);
  const points = (v: number[]) => v.map((a, k) => `${x(k).toFixed(1)},${y(a).toFixed(1)}`);
  const texte = i === null ? '' : `${jourBref(ao.jours[i])} : ${signe(ao.median[i])}, de ${signe(ao.bas[i])} à ${signe(ao.haut[i])}`;
  return (
    <div className="prev-graphe" ref={ref}>
      {largeur > 0 && (
        <svg width={largeur} height={hauteur} role="group" aria-label={`Oscillation arctique, ${ao.scenarios} scénarios jusqu'au ${jourLong(ao.jours[n - 1])}`} {...props} className="prev-svg">
          {[-2, 0, 2].map((v) => (
            <g key={v}>
              <line x1={g.gauche} x2={largeur - g.droite} y1={y(v)} y2={y(v)} stroke={v === 0 ? '#6f8499' : AXE} strokeWidth="1" strokeDasharray={v === 0 ? undefined : '3 3'} />
              <text x={g.gauche - 6} y={y(v) + 4} textAnchor="end" className="prev-svg__tick">{v > 0 ? `+${v}` : nombreFr(v)}</text>
            </g>
          ))}
          <path d={`M${points(ao.haut).join('L')}L${points(ao.bas).reverse().join('L')}Z`} fill="#cfe1f7" opacity="0.8" />
          <path d={`M${points(ao.median).join('L')}`} fill="none" stroke="#2370cd" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
          <text x={x(n - 1) + 5} y={y(ao.median[n - 1]) + 4} className="prev-svg__val">{signe(ao.median[n - 1])}</text>
          <text x={g.gauche} y={hauteur - 3} className="prev-svg__tick">{jourBref(ao.jours[0])}</text>
          <text x={x(n - 1)} y={hauteur - 3} textAnchor="end" className="prev-svg__tick">{jourBref(ao.jours[n - 1])}</text>
          {i !== null && <line x1={x(i)} x2={x(i)} y1={g.haut} y2={hauteur - g.bas} stroke="#46607a" strokeWidth="1" />}
          {i !== null && <circle cx={x(i)} cy={y(ao.median[i])} r="4" fill="#2370cd" stroke="#fff" strokeWidth="2" />}
        </svg>
      )}
      {i !== null && <Infobulle x={x(i)} largeur={largeur} titre={cap(jourBref(ao.jours[i]))} lignes={[{ couleur: '#2370cd', valeur: signe(ao.median[i]), etiquette: 'valeur médiane' }, { couleur: '#9cc1ee', valeur: `${signe(ao.bas[i])} à ${signe(ao.haut[i])}`, etiquette: '8 scénarios sur 10' }]} />}
      <Annonce texte={texte} />
    </div>
  );
}

function CarteArctique({ t }: { t: Tendance }) {
  const a = t.ao;
  if (!a) return <Carte nom="L'air du pôle Nord" titre="Oscillation arctique : inconnue" pied="Les scénarios de la NOAA manquent ou datent trop."><span /></Carte>;
  const m = a.fin.p50;
  const titre = m <= -1 ? 'Le froid descend' : m <= -0.5 ? 'Le froid pourrait descendre' : m < 0.5 ? 'Rien de net' : m < 1 ? 'Le froid resterait au nord' : 'Le froid reste au nord';
  const e = a.effet;
  const signe10 = m < 0.5 ? 'Rien qui freine la neige' : m < 1 ? 'Un frein possible' : 'Plutôt mauvais signe';
  return (
    <Carte
      nom="L'air du pôle Nord, qui joue sur deux ou trois semaines"
      titre={titre}
      pied={e && <>{signe10} : en dix jours, il tombe ici {e.basse.cm} cm quand cette courbe est très basse, {e.moyenne.cm} quand elle est moyenne, {e.haute.cm} quand elle est très haute.</>}
    >
      <Eventail ao={a} />
      <p className="prev-petit">Oscillation arctique, {a.scenarios} scénarios. Sous zéro, l'air froid du pôle descend plus facilement sur l'Europe.</p>
    </Carte>
  );
}

function CarteManteau({ t }: { t: Tendance }) {
  const m = t.manteau;
  if (!m) return <Carte nom="La neige déjà là" titre="Épaisseur inconnue" pied="La simulation de Météo-France manque."><span /></Carte>;
  const part = m.rang / m.sur;
  const titre = part >= 0.85 ? 'Bien plus que d\'habitude' : part >= 0.6 ? 'Un peu plus que d\'habitude' : part > 0.4 ? 'Comme d\'habitude' : part > 0.15 ? 'Un peu moins que d\'habitude' : 'Bien moins que d\'habitude';
  return (
    <Carte
      nom="La neige déjà là, sur laquelle tout se pose"
      titre={titre}
      pied={<>À cette date, {m.rang} des {m.sur} derniers hivers en avaient moins.</>}
    >
      <p className="prev-phen__chiffre"><strong className="chiffre">{m.cm} cm</strong> <span className="prev-petit">à {metres(t.altitude)}, d'après la simulation de Météo-France</span></p>
      <Jauge cm={m.cm} n={m.normale} />
    </Carte>
  );
}

/** Où se place la valeur du jour dans la fourchette habituelle. */
function Jauge({ cm, n }: { cm: number; n: Normale }) {
  const max = Math.max(cm, n.p90) * 1.15;
  const x = (v: number) => `${(100 * v) / max}%`;
  return (
    <div className="prev-jauge">
      <div className="prev-tend__piste" aria-hidden="true">
        <span className="prev-jauge__mot" style={{ left: x(cm) }}>cette année</span>
        <span className="prev-tend__plage" style={{ left: x(n.p10), width: x(n.p90 - n.p10) }} />
        <span className="prev-tend__mediane" style={{ left: x(n.p50) }} />
        <span className="prev-tend__point" style={{ left: x(cm) }} />
      </div>
      <p className="prev-petit">D'habitude {n.p50} cm, entre {n.p10} et {n.p90} huit hivers sur dix.</p>
    </div>
  );
}

/** Au-delà de quinze jours : un regard large, avec son intervalle, jamais une prévision de jour. */
export function TendanceHiver({ tendance: t }: { tendance: Tendance | null }) {
  if (!t || !t.periodes.length) return <Manque>La tendance de l'hiver est indisponible pour l'instant.</Manque>;
  const chaud = temperatures(t), source = origine(t);
  return (
    <>
      <div>
        <p className="prev-accord">{phrase(t)}{chaud && ` ${chaud}`}</p>
        {source && <p className="prev-petit">{source}</p>}
      </div>
      <Periodes t={t} />
      <div className="prev-phens">
        <CarteEnso t={t} />
        <CarteArctique t={t} />
        <CarteManteau t={t} />
      </div>
      <p className="prev-pied">
        Neige simulée par Météo-France depuis {t.depuis}, prévision saisonnière du <a href="https://open-meteo.com/en/docs/seasonal-forecast-api" target="_blank" rel="noreferrer">centre européen</a>, indices de la <a href="https://www.cpc.ncep.noaa.gov/products/precip/CWlink/daily_ao_index/teleconnections.shtml" target="_blank" rel="noreferrer">NOAA</a>.
        Nous avons aussi testé l'oscillation nord-atlantique et le vortex polaire, dont on parle souvent : depuis {t.depuis}, ils n'ont pas d'effet visible sur la neige d'ici.
      </p>
    </>
  );
}
