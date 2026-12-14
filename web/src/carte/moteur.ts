import {
  AttributionControl, GeolocateControl, Map as CarteMapLibre, NavigationControl, ScaleControl, addProtocol, setWorkerUrl,
  type GeoJSONSource, type ImageSource, type MapLayerMouseEvent, type PaddingOptions,
} from 'maplibre-gl';
import adresseOuvrier from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import 'maplibre-gl/dist/maplibre-gl.css';
import courbes from 'maplibre-contour';
import type { Feature, FeatureCollection } from 'geojson';
import { lireStatique, type Donnees } from '../donnees/chargement';
import { categorieDanger, couleurQualite } from '../donnees/format';
import type { Batiments, EtatOuverture, OptionAcces, Terrain } from '../types/contrats';
import { TYPE_SEGMENT, emprise, estFermee, type Emprise, type VueFace } from './donneesCarte';
import { RATIO, dessinerPastille } from './imagesCarte';
import { installerHiverSimule } from './hiverSimule';
import { COULEUR_BATIMENTS, DEM_TUILES, mursBatiments, HIVER_SIMULE, POLICE, opaciteFaces, style } from './styleCarte';

/** Pilote de la carte. Seul fichier qui importe MapLibre : il est chargé en différé. */
setWorkerUrl(adresseOuvrier);

export type Fond = 'hiver' | 'hiver-simule' | 'photo' | 'plan';
export interface Couches { faces: boolean; neige: boolean; danger: boolean; pentes: boolean; rando: boolean; pistes: boolean }
export interface Rappels {
  choisir: (id: string | null) => void;
  survoler: (id: string | null, point: { x: number; y: number } | null) => void;
  survolerTrace: (position: [number, number] | null) => void;
  /** Une tuile du fond « Hiver simulé » n'a pas pu être calculée : photo IGN, relief ou forêts absents. */
  fondEnPanne: () => void;
}

const DOMAINE: Emprise = [6.42, 45.18, 6.75, 45.5];
/** Vue inclinée, la vallée paraît plus courte : on peut s'approcher. */
const GAIN_INCLINAISON = 0.45;
/** Vue du domaine en relief : on regarde vers le sud-sud-est, Méribel devant, Courchevel à gauche, Les Menuires à droite. */
const CAP_DOMAINE = 160, AVANT_DOMAINE = 0.15;
const VIDE: FeatureCollection = { type: 'FeatureCollection', features: [] };
let protocoleCourbes: InstanceType<typeof courbes.DemSource> | null = null;

function sourceCourbes() {
  if (!protocoleCourbes) {
    protocoleCourbes = new courbes.DemSource({ url: DEM_TUILES, encoding: 'terrarium', maxzoom: 12, worker: true });
    protocoleCourbes.setupMaplibre({ addProtocol } as unknown as Parameters<typeof protocoleCourbes.setupMaplibre>[0]);
  }
  return protocoleCourbes;
}

export class Moteur {
  readonly carte: CarteMapLibre;
  private rappels: Rappels;
  private emprises = new Map<string, { b: Emprise; orientation: number }>();
  private choisie: string | null = null;
  private survolee: string | null = null;
  private relief = true;
  private marges: PaddingOptions;
  private zone: Emprise;
  private fondActuel: Fond = 'hiver';
  private couchesActuelles: Couches | null = null;

  private constructor(carte: CarteMapLibre, marges: PaddingOptions, zone: Emprise, rappels: Rappels) {
    this.carte = carte;
    this.marges = marges;
    this.zone = zone;
    this.rappels = rappels;
  }

  static async creer(conteneur: HTMLElement, donnees: Donnees, marges: PaddingOptions, rappels: Rappels): Promise<Moteur> {
    const zone = emprise((donnees.faces?.features ?? []).map((f) => f.geometry)) ?? DOMAINE;
    const large: Emprise = [zone[0] - 0.12, zone[1] - 0.1, zone[2] + 0.12, zone[3] + 0.1];
    installerHiverSimule();
    const carte = new CarteMapLibre({
      container: conteneur,
      style: style(large),
      bounds: zone,
      pitch: 45,
      maxPitch: 74,
      minZoom: 9.5,
      maxZoom: 17,
      maxBounds: [zone[0] - 0.4, zone[1] - 0.3, zone[2] + 0.4, zone[3] + 0.3],
      attributionControl: false,
      canvasContextAttributes: { antialias: true },
      locale: {
        'NavigationControl.ZoomIn': 'Zoomer', 'NavigationControl.ZoomOut': 'Dézoomer', 'NavigationControl.ResetBearing': 'Remettre le nord en haut',
        'GeolocateControl.FindMyLocation': 'Me situer sur la carte', 'GeolocateControl.LocationNotAvailable': 'Position indisponible',
        'AttributionControl.ToggleAttribution': 'Sources de la carte', 'Map.Title': 'Carte des 3 Vallées',
      },
    });
    const moteur = new Moteur(carte, marges, zone, rappels);
    moteur.voler(zone, CAP_DOMAINE, 45, (z) => z + GAIN_INCLINAISON, 0, AVANT_DOMAINE);
    // Une tuile manquante ne doit pas remplir la console ni gêner l'utilisateur.
    carte.on('error', (e) => {
      console.debug('[carte]', e.error?.message);
      // Ce fond-là se calcule ici : sans photo, relief ou forêts, il ne montrerait rien de juste. Il faut le dire.
      if ((e as { sourceId?: string }).sourceId === HIVER_SIMULE) rappels.fondEnPanne();
    });
    carte.addControl(new NavigationControl({ visualizePitch: true, showCompass: true }), 'top-right');
    carte.addControl(new GeolocateControl({ trackUserLocation: true, positionOptions: { enableHighAccuracy: true } }), 'top-right');
    const petit = matchMedia('(max-width: 820px)').matches;
    carte.addControl(new AttributionControl({ compact: petit }), 'bottom-right');
    // Sur téléphone, les sources se replient d'elles-mêmes sous le bouton « i ».
    if (petit) setTimeout(() => conteneur.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show'), 6000);
    carte.addControl(new ScaleControl({ maxWidth: 110 }), 'bottom-right');
    carte.setMissingStyleImageResolver(async (id) => {
      const img = id ? dessinerPastille(id) : null;
      if (img && !carte.hasImage(id)) carte.addImage(id, img, { pixelRatio: RATIO });
    });
    await Promise.all([
      document.fonts?.load('700 16px "Barlow Condensed"').catch(() => null),
      document.fonts?.load('600 16px Barlow').catch(() => null),
      new Promise<void>((fini) => { carte.once('style.load', () => fini()); }),
    ]);
    carte.setTerrain({ source: 'relief', exaggeration: 1 });
    moteur.ajouterCourbes();
    moteur.donneesStatiques(donnees);
    moteur.ecouter();
    void moteur.chargerBatiments();
    return moteur;
  }

  /** Les bâtiments ne servent qu'au décor : sans eux, la carte reste entière. */
  private async chargerBatiments() {
    const b = await lireStatique<Batiments>('batiments.json', async (r) => {
      const x = (await r.json()) as Batiments;
      return Array.isArray(x?.hauteurs) && Array.isArray(x?.contours) && x.hauteurs.length === x.contours.length ? x : null;
    }).catch(() => null);
    if (!b) { console.debug('[carte] bâtiments indisponibles'); return; }
    const [ox, oy] = b.origine;
    const features: Feature[] = b.contours.map((anneaux, i) => ({
      type: 'Feature', properties: { h: b.hauteurs[i] },
      geometry: {
        type: 'Polygon',
        coordinates: anneaux.map((v) => {
          const pts: [number, number][] = [];
          let u = 0, w = 0;
          for (let k = 0; k < v.length; k += 2) { u += v[k]; w += v[k + 1]; pts.push([ox + u * b.pas, oy + w * b.pas]); }
          pts.push(pts[0]);   // le point de fermeture n'est pas dans le fichier
          return pts;
        }),
      },
    }));
    this.source('batiments').setData({ type: 'FeatureCollection', features });
  }

  detruire(): void {
    this.carte.remove();
  }

  private ajouterCourbes() {
    try {
      this.carte.addSource('courbes', {
        type: 'vector', maxzoom: 14, minzoom: 11,
        tiles: [sourceCourbes().contourProtocolUrl({ thresholds: { 11: [200, 1000], 12: [100, 500], 13: [50, 250], 14: [20, 100] }, elevationKey: 'alt', levelKey: 'niveau', contourLayer: 'courbes' })],
      });
      this.carte.addLayer({
        id: 'courbes', type: 'line', source: 'courbes', 'source-layer': 'courbes', minzoom: 11,
        paint: { 'line-color': 'rgba(70,96,122,0.5)', 'line-width': ['match', ['get', 'niveau'], 1, 0.9, 0.4], 'line-opacity': ['interpolate', ['linear'], ['zoom'], 11, 0.35, 13, 0.8] },
      }, 'pentes');
      this.carte.addLayer({
        id: 'courbes-cotes', type: 'symbol', source: 'courbes', 'source-layer': 'courbes', minzoom: 13, filter: ['>', ['get', 'niveau'], 0],
        layout: { 'symbol-placement': 'line', 'text-field': ['to-string', ['get', 'alt']], 'text-font': POLICE, 'text-size': 10, 'symbol-spacing': 420 },
        paint: { 'text-color': '#5a7389', 'text-halo-color': 'rgba(245,248,251,0.9)', 'text-halo-width': 1.2 },
      }, 'noms-remontees');
    } catch (e) {
      console.debug('[carte] courbes de niveau indisponibles', e);
    }
  }

  private source(id: string): GeoJSONSource {
    return this.carte.getSource(id) as GeoJSONSource;
  }
  private voir(id: string, oui: boolean) {
    if (this.carte.getLayer(id)) this.carte.setLayoutProperty(id, 'visibility', oui ? 'visible' : 'none');
  }

  donneesStatiques(d: Donnees): void {
    const faces = d.faces?.features ?? [];
    this.emprises = new Map(faces.map((f) => [f.properties.id, { b: emprise([f.geometry]) ?? this.zone, orientation: f.properties.orientation_deg ?? 0 }]));
    this.source('faces').setData({
      type: 'FeatureCollection',
      features: faces.map((f) => ({ type: 'Feature', geometry: f.geometry, properties: { id: f.properties.id } })),
    });
    this.source('reperes').setData(d.reperes ?? VIDE);
    // Le nom se pose une seule fois, au milieu : sur le contour, la carte le répéterait à chaque tuile.
    const zones = d.zones?.features ?? [];
    this.source('zones').setData({
      type: 'FeatureCollection',
      features: zones.flatMap((z): Feature[] => {
        const b = emprise([z.geometry]);
        return [{ ...z, properties: { ...z.properties } }, ...(b ? [{ type: 'Feature' as const, properties: { ...z.properties }, geometry: { type: 'Point' as const, coordinates: [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] } }] : [])];
      }),
    });
  }

  /** Remontées et pistes, avec leur état d'ouverture du moment. */
  domaine(d: Donnees): void {
    const etatR: Record<string, EtatOuverture> = d.domaine?.remontees ?? {};
    const etatP = d.domaine?.pistes ?? {};
    const marquer = (fc: FeatureCollection | null, fermee: (id: string) => boolean): FeatureCollection => ({
      type: 'FeatureCollection',
      features: (fc?.features ?? []).map((f) => ({ ...f, properties: { ...f.properties, fermee: fermee(String(f.properties?.id)) } })),
    });
    this.source('remontees').setData(marquer(d.remontees, (id) => estFermee(etatR[id] ?? 'inconnu')));
    this.source('pistes').setData(marquer(d.pistes, (id) => estFermee(etatP[id]?.etat ?? 'inconnu')));
  }

  /** Recolore les faces : changement d'heure, de station ou de données. */
  faces(vues: VueFace[], station: string): void {
    const points: Feature[] = [];
    for (const v of vues) {
      const hors = station !== 'toutes' && v.face.station !== station;
      const danger = v.d === null || v.statut === 'interdite' ? null : categorieDanger(v.d);
      this.carte.setFeatureState({ source: 'faces', id: v.face.id }, {
        couleur: v.statut === 'interdite' || v.q === null ? '#b9c4cf' : couleurQualite(v.q),
        contour: danger?.couleur ?? '#8aa3bc',
        lisere: danger && danger.rang <= 2 ? '#10263b' : '#ffffff',
        hors,
      });
      if (hors) continue;
      const image = v.statut === 'interdite' ? 'interdit' : v.q === null || v.d === null ? 'vide' : `face|${Math.round(v.q)}|${Math.round(v.d)}`;
      const ordre = v.face.id === this.choisie ? -1000 : image.startsWith('face') ? -(v.q ?? 0) : 500;
      points.push({ type: 'Feature', geometry: { type: 'Point', coordinates: v.face.centre }, properties: { id: v.face.id, image, ordre } });
    }
    this.source('pastilles').setData({ type: 'FeatureCollection', features: points });
  }

  choisir(id: string | null): void {
    if (this.choisie) this.carte.setFeatureState({ source: 'faces', id: this.choisie }, { choisie: false });
    this.choisie = id;
    if (id) this.carte.setFeatureState({ source: 'faces', id }, { choisie: true });
  }

  survoler(id: string | null): void {
    if (this.survolee === id) return;
    if (this.survolee) this.carte.setFeatureState({ source: 'faces', id: this.survolee }, { survol: false });
    this.survolee = id;
    if (id) this.carte.setFeatureState({ source: 'faces', id }, { survol: true });
  }

  fond(f: Fond): void {
    this.fondActuel = f;
    if (this.couchesActuelles) this.couches(this.couchesActuelles);
    const photo = f === 'photo';
    this.voir('photo', photo);
    this.voir(HIVER_SIMULE, f === 'hiver-simule');
    this.voir('plan', f === 'plan');
    // Sous l'hiver simulé, la teinte maison couvre les bords du domaine et l'attente des tuiles.
    this.voir('teinte', f === 'hiver' || f === 'hiver-simule');
    // L'hiver simulé porte déjà son ombrage : un second l'assombrirait.
    this.voir('ombres', !photo && f !== 'hiver-simule');
    this.voir('courbes', f === 'hiver');
    this.voir('courbes-cotes', f === 'hiver');
    this.voir('sommets', f !== 'plan');
    this.carte.setPaintProperty('ombres', 'hillshade-exaggeration', f === 'plan' ? 0.2 : 0.42);
    // Sur photo, texte blanc et halo sombre : le seul couple lisible partout.
    this.carte.setPaintProperty('zones', 'line-color', photo ? '#7df0b5' : '#0b5d3b');
    this.carte.setPaintProperty('zones-noms', 'text-color', photo ? '#ffffff' : '#0b5d3b');
    this.carte.setPaintProperty('zones-noms', 'text-halo-color', photo ? 'rgba(8,20,34,0.8)' : 'rgba(255,255,255,0.9)');
    for (const id of ['sommets', 'stations', 'noms-remontees']) {
      this.carte.setPaintProperty(id, 'text-color', photo ? '#ffffff' : id === 'sommets' ? ['match', ['get', 'type'], ['lac', 'glacier'], '#1f5f9c', '#10263b'] : '#10263b');
      this.carte.setPaintProperty(id, 'text-halo-color', photo ? 'rgba(8,20,34,0.8)' : 'rgba(255,255,255,0.88)');
    }
    const teinte = COULEUR_BATIMENTS[photo ? 'photo' : f === 'plan' ? 'plan' : 'hiver'];
    this.carte.setPaintProperty('batiments', 'fill-extrusion-color', mursBatiments(teinte));
    this.carte.setPaintProperty('batiments-toits', 'fill-extrusion-color', teinte.toits);
    this.carte.setPaintProperty('remontees', 'line-color', photo ? '#ffffff' : '#10263b');
    this.carte.setPaintProperty('remontees-fermees', 'line-color', photo ? '#c3ced9' : '#6f8499');
  }

  couches(c: Couches): void {
    for (const id of ['faces-fond', 'faces-lisere', 'faces-contour', 'pastilles']) this.voir(id, c.faces);
    for (const id of ['pistes', 'remontees', 'remontees-fermees', 'noms-remontees']) this.voir(id, c.pistes);
    this.voir('pentes', c.pentes);
    this.voir('rando', c.rando);
    this.voir('surcouche', c.neige || c.danger);
    this.couchesActuelles = c;
    // Sur l'hiver simulé, on veut voir les rochers sous les faces : remplissage plus léger, bordure de danger entière.
    const plein = c.neige || c.danger ? 0 : c.pentes ? 0.3 : this.fondActuel === 'hiver-simule' ? 0.55 : 0.82;
    this.carte.setPaintProperty('faces-fond', 'fill-opacity', opaciteFaces(plein));
  }

  surcouche(image: ImageData | null, terrain: Terrain | null): void {
    if (!image || !terrain) {
      this.voir('surcouche', false);
      return;
    }
    if (!this.carte.getSource('surcouche')) {
      this.carte.addSource('surcouche', { type: 'image', coordinates: terrain.coins });
      this.carte.addLayer({ id: 'surcouche', type: 'raster', source: 'surcouche', paint: { 'raster-opacity': 0.62, 'raster-fade-duration': 0 } }, 'pentes');
    }
    (this.carte.getSource('surcouche') as ImageSource).updateImage({ image, coordinates: terrain.coins });
    this.voir('surcouche', true);
    // Valeur à peine différente : oblige le relief à redessiner ses tuiles avec la nouvelle image.
    this.carte.setPaintProperty('surcouche', 'raster-opacity', this.carte.getPaintProperty('surcouche', 'raster-opacity') === 0.62 ? 0.621 : 0.62);
  }

  trace(o: OptionAcces | null): void {
    const segments = (o?.segments ?? []).filter((s) => s.coords?.length > 1);
    this.source('trace').setData({
      type: 'FeatureCollection',
      features: segments.map((s) => ({
        type: 'Feature', properties: { type: s.type, couleur: TYPE_SEGMENT[s.type]?.couleur ?? '#10263b' },
        geometry: { type: 'LineString', coordinates: s.coords.map((c) => [c[0], c[1]]) },
      })),
    });
    const points: Feature[] = [];
    const ajouter = (c: [number, number, number] | undefined, image: string) => {
      if (c) points.push({ type: 'Feature', properties: { image }, geometry: { type: 'Point', coordinates: [c[0], c[1]] } });
    };
    ajouter(segments[0]?.coords[0], 'depart');
    ajouter(segments.find((s) => s.type === 'descente')?.coords[0], 'arrivee');
    this.source('trace-points').setData({ type: 'FeatureCollection', features: points });
  }

  curseur(p: [number, number] | null): void {
    this.source('curseur').setData(p ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: p } } : VIDE);
  }

  relief3d(oui: boolean): void {
    if (this.relief === oui) return;
    this.relief = oui;
    this.carte.setTerrain(oui ? { source: 'relief', exaggeration: 1 } : null);
    this.carte.easeTo(oui ? { pitch: 55, duration: 700 } : { pitch: 0, bearing: 0, duration: 700 });
  }

  changerMarges(m: PaddingOptions): void {
    this.marges = m;
  }

  /**
   * Vole vers une zone. cameraForBounds ajoute les marges déjà posées sur la carte : on ne lui donne
   * que la différence, et on vise le milieu de la zone, que les marges recentrent dans la partie visible.
   */
  private voler(b: Emprise, bearing: number, pitch: number, zoom: (z: number) => number, duration: number, avant = 0) {
    const deja = this.carte.getPadding();
    const reste = (c: keyof PaddingOptions) => Math.max(0, (this.marges[c] ?? 0) - (deja[c] ?? 0));
    const cam = this.carte.cameraForBounds(b, { bearing, padding: { top: reste('top'), right: reste('right'), bottom: reste('bottom'), left: reste('left') } });
    // En perspective, le premier plan grossit : `avant` (part de la hauteur de la zone) recule la visée vers lui.
    const cap = ((bearing + 180) * Math.PI) / 180, d = avant * (b[3] - b[1]), lat = (b[1] + b[3]) / 2;
    const centre: [number, number] = [(b[0] + b[2]) / 2 + (d * Math.sin(cap)) / Math.cos((lat * Math.PI) / 180), lat + d * Math.cos(cap)];
    this.carte.flyTo({ center: centre, zoom: zoom(cam?.zoom ?? 12.5), bearing, pitch, padding: this.marges, duration });
  }

  /** Se place en face de la pente : on regarde une face nord depuis le nord. */
  viserFace(id: string): void {
    const f = this.emprises.get(id);
    if (!f) return;
    this.voler(f.b, this.relief ? (f.orientation + 180) % 360 : 0, this.relief ? 60 : 0, (z) => Math.min(14.6, Math.max(12, z - (this.relief ? 0.35 : 0.1))), 1800);
  }

  viserEmprise(b: Emprise | null): void {
    const domaine = !b && this.relief;
    this.voler(b ?? this.zone, domaine ? CAP_DOMAINE : 0, this.relief ? 45 : 0, (z) => z + (this.relief ? GAIN_INCLINAISON : 0), 1200, domaine ? AVANT_DOMAINE : 0);
  }

  viserTrace(o: OptionAcces): void {
    const b = emprise(o.segments.map((s) => ({ coordinates: s.coords })));
    if (b) this.voler(b, this.carte.getBearing(), this.relief ? 50 : 0, (z) => Math.min(15, z - 0.2), 1200);
  }

  private ecouter() {
    const { carte } = this;
    const tactile = matchMedia('(hover: none)').matches;
    const trouver = (point: MapLayerMouseEvent['point']): string | null => {
      const r = tactile ? 8 : 2;
      const couches = ['pastilles', 'faces-fond'].filter((l) => carte.getLayoutProperty(l, 'visibility') !== 'none');
      if (!couches.length) return null;
      const f = carte.queryRenderedFeatures([[point.x - r, point.y - r], [point.x + r, point.y + r]], { layers: couches })[0];
      return f ? String(f.properties?.id) : null;
    };
    carte.on('click', (e) => this.rappels.choisir(trouver(e.point)));
    if (tactile) return;
    carte.on('mousemove', (e) => {
      if (carte.isMoving()) return;
      const surTrace = carte.queryRenderedFeatures([[e.point.x - 5, e.point.y - 5], [e.point.x + 5, e.point.y + 5]], { layers: ['trace-lisere'] }).length > 0;
      this.rappels.survolerTrace(surTrace ? [e.lngLat.lng, e.lngLat.lat] : null);
      const id = surTrace ? null : trouver(e.point);
      carte.getCanvas().style.cursor = id ? 'pointer' : '';
      this.rappels.survoler(id, id ? { x: e.point.x, y: e.point.y } : null);
    });
    carte.getCanvas().addEventListener('mouseleave', () => {
      this.rappels.survoler(null, null);
      this.rappels.survolerTrace(null);
    });
  }
}
