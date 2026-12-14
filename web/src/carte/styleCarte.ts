import type { ExpressionSpecification, StyleSpecification } from 'maplibre-gl';

/** Style de la carte : fond d'hiver maison, fonds IGN, données du site. Aucune clé. */
const ign = (couche: string, format: 'png' | 'jpeg') =>
  `https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=${couche}&STYLE=normal&FORMAT=image/${format}&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}`;
const IGN = '© <a href="https://geoservices.ign.fr" target="_blank" rel="noopener">IGN</a>';
const OSM = '© <a href="https://openskimap.org" target="_blank" rel="noopener">OpenSkiMap</a> / <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
export const DEM_TUILES = 'https://tiles.mapterhorn.com/{z}/{x}/{y}.webp';
export const ORTHO_TUILES = ign('ORTHOIMAGERY.ORTHOPHOTOS', 'jpeg');
/** Protocole du fond « Hiver simulé », calculé dans le navigateur (hiverSimule.ts). */
export const HIVER_SIMULE = 'hiver-simule';
const DEM_JSON = 'https://tiles.mapterhorn.com/tilejson.json';
const ECRAN_FIN = typeof devicePixelRatio === 'number' && devicePixelRatio >= 1.5;

/** MapLibre dessine sans serveur de polices : il prend celles de la page (le premier nom donne la graisse). */
export const POLICE = ['Barlow SemiBold', 'Barlow'];
const POLICE_M = ['Barlow Medium', 'Barlow'];

const etat = (nom: string): ExpressionSpecification => ['boolean', ['feature-state', nom], false];
const vide = { type: 'FeatureCollection' as const, features: [] };
const cache = { visibility: 'none' as const };
/** Teinte des bâtiments selon le fond : neige sur les toits en hiver, crépi et tuiles sur la photo d'été. */
export const COULEUR_BATIMENTS = {
  hiver: { bois: '#9c7f5f', crepi: '#d8cdbd', toits: '#ffffff' },
  photo: { bois: '#a08566', crepi: '#cfc6b8', toits: '#a99f94' },
  plan: { bois: '#d8d4ce', crepi: '#d8d4ce', toits: '#e6e3df' },
} as const;
/** Chalets bas en bois, immeubles en crépi : la hauteur de l'IGN suffit à les distinguer. */
export const mursBatiments = (t: { bois: string; crepi: string }): ExpressionSpecification =>
  ['step', ['get', 'h'], t.bois, 11, t.crepi];
const TOIT = 0.6;   // épaisseur du toit, m

/** Opacité du remplissage des faces. `plein` baisse quand une surcouche colore déjà tout. */
export const opaciteFaces = (plein: number): ExpressionSpecification => ['case',
  etat('choisie'), Math.min(plein, 0.66),
  etat('survol'), Math.min(1, plein + 0.15),
  etat('hors'), plein * 0.22,
  plein];
const opaciteBord: ExpressionSpecification = ['case', etat('choisie'), 1, etat('survol'), 1, etat('hors'), 0.25, 1];
/** Bordure des faces, couleur du danger : [zoom, trait, liseré de chaque côté], en pixels. */
const BORD: [number, number, number][] = [[10, 1.2, 0.4], [12, 2.1, 0.6], [14, 3.4, 0.9], [16, 5, 1.2]];
const bord = (f: (trait: number, lisere: number) => number): ExpressionSpecification => ['interpolate', ['linear'], ['zoom'],
  ...BORD.flatMap(([z, trait, lisere]) => [z, ['case', etat('choisie'), f(trait * 1.6, lisere * 3), etat('survol'), f(trait * 1.6, lisere), f(trait, lisere)]]),
] as unknown as ExpressionSpecification;
/** La bordure est dessinée à l'intérieur : deux faces voisines montrent chacune la leur. */
const retrait = bord((trait, lisere) => trait / 2 + lisere);

export function style(emprise: [number, number, number, number]): StyleSpecification {
  const couleurPiste: ExpressionSpecification = ['match', ['get', 'difficulte'],
    'verte', '#1f9d4d', 'bleue', '#1a6fd4', 'rouge', '#d92b2b', 'noire', '#16202b', 'freeride', '#c77700', '#6f8499'];
  return {
    version: 8,
    // Soleil d'hiver au sud-sud-est, comme dans le fond « Hiver simulé » : murs sud clairs, murs nord dans l'ombre.
    light: { anchor: 'map', position: [1.15, 160, 35], color: '#ffffff', intensity: 0.35 },
    sky: { 'sky-color': '#7fabe0', 'horizon-color': '#dce8f4', 'fog-color': '#e6eef6', 'sky-horizon-blend': 0.6, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.85 },
    sources: {
      // Maillage du relief 3D à environ 10 m : des crêtes nettes, pas des bosses arrondies.
      relief: { type: 'raster-dem', url: DEM_JSON, encoding: 'terrarium', tileSize: 512, maxzoom: 14 },
      ombrage: { type: 'raster-dem', url: DEM_JSON, encoding: 'terrarium', tileSize: 512, maxzoom: 14 },
      photo: { type: 'raster', tiles: [ORTHO_TUILES], tileSize: 256, maxzoom: 19, attribution: IGN },
      // Sur un écran fin (Retina), des dalles de 128 px : la carte en demande un niveau plus détaillé, un pixel de dalle
      // par pixel d'écran. Au-delà du niveau 18, la photo et le relief ne diraient rien de plus fin.
      [HIVER_SIMULE]: {
        type: 'raster', tiles: [`${HIVER_SIMULE}://{z}/{x}/{y}`], tileSize: ECRAN_FIN ? 128 : 256, minzoom: 9, maxzoom: ECRAN_FIN ? 18 : 17,
        bounds: emprise, attribution: `${IGN}, hiver simulé`,
      },
      plan: { type: 'raster', tiles: [ign('GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2', 'png')], tileSize: 256, maxzoom: 18, attribution: IGN },
      pentes: { type: 'raster', tiles: [ign('GEOGRAPHICALGRIDSYSTEMS.SLOPES.MOUNTAIN', 'png')], tileSize: 256, maxzoom: 17, bounds: emprise, attribution: IGN },
      rando: { type: 'raster', tiles: [ign('TRACES.RANDO.HIVERNALE', 'png')], tileSize: 256, maxzoom: 16, minzoom: 10, bounds: emprise, attribution: IGN },
      faces: { type: 'geojson', data: vide, promoteId: 'id' },
      zones: { type: 'geojson', data: vide },
      pastilles: { type: 'geojson', data: vide },
      pistes: { type: 'geojson', data: vide, attribution: OSM },
      remontees: { type: 'geojson', data: vide },
      reperes: { type: 'geojson', data: vide },
      trace: { type: 'geojson', data: vide },
      'trace-points': { type: 'geojson', data: vide },
      curseur: { type: 'geojson', data: vide },
      batiments: { type: 'geojson', data: vide, attribution: IGN },
    },
    layers: [
      { id: 'fond', type: 'background', paint: { 'background-color': '#eef3f8' } },
      {
        id: 'teinte', type: 'color-relief', source: 'ombrage',
        paint: { 'color-relief-color': ['interpolate', ['linear'], ['elevation'], 700, '#d3dfdc', 1400, '#dde6e6', 1900, '#e9eff3', 2500, '#f5f8fb', 3200, '#ffffff'] },
      },
      { id: 'photo', type: 'raster', source: 'photo', layout: cache, paint: { 'raster-saturation': -0.25 } },
      { id: HIVER_SIMULE, type: 'raster', source: HIVER_SIMULE, layout: cache, paint: { 'raster-fade-duration': 150 } },
      { id: 'plan', type: 'raster', source: 'plan', layout: cache, paint: { 'raster-saturation': -0.3, 'raster-opacity': 0.9 } },
      {
        id: 'ombres', type: 'hillshade', source: 'ombrage',
        paint: {
          'hillshade-method': 'standard', 'hillshade-exaggeration': 0.42, 'hillshade-illumination-direction': 320, 'hillshade-illumination-anchor': 'map',
          'hillshade-shadow-color': '#4a6788', 'hillshade-highlight-color': '#ffffff', 'hillshade-accent-color': '#8aa3bc',
        },
      },
      { id: 'pentes', type: 'raster', source: 'pentes', layout: cache, paint: { 'raster-opacity': 0.55 } },
      {
        id: 'faces-fond', type: 'fill', source: 'faces',
        paint: { 'fill-color': ['to-color', ['feature-state', 'couleur'], '#cfd8e1'], 'fill-opacity': opaciteFaces(0.82), 'fill-antialias': false },
      },
      {
        id: 'zones', type: 'line', source: 'zones', filter: ['!=', ['geometry-type'], 'Point'], layout: { 'line-join': 'round' },
        paint: { 'line-color': '#0b5d3b', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 1.2, 14, 2.6], 'line-dasharray': [3, 1.6] },
      },
      {
        id: 'pistes', type: 'line', source: 'pistes', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': couleurPiste, 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.6, 13, 1.3, 16, 3], 'line-opacity': ['case', ['==', ['get', 'fermee'], true], 0.3, 0.75] },
      },
      {
        id: 'remontees', type: 'line', source: 'remontees', filter: ['!=', ['get', 'fermee'], true],
        paint: { 'line-color': '#10263b', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.8, 13, 1.6, 16, 3] },
      },
      {
        id: 'remontees-fermees', type: 'line', source: 'remontees', filter: ['==', ['get', 'fermee'], true],
        paint: { 'line-color': '#6f8499', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.7, 13, 1.4, 16, 2.4], 'line-dasharray': [2, 2.5] },
      },
      { id: 'rando', type: 'raster', source: 'rando', layout: cache, paint: { 'raster-opacity': 0.85 } },
      {
        // Liseré sombre autour du vert et du jaune, blanc autour du reste : la bordure se détache de toutes les neiges.
        id: 'faces-lisere', type: 'line', source: 'faces', layout: { 'line-join': 'round' },
        paint: { 'line-color': ['to-color', ['feature-state', 'lisere'], '#ffffff'], 'line-width': bord((trait, lisere) => trait + 2 * lisere), 'line-offset': retrait, 'line-opacity': opaciteBord },
      },
      {
        id: 'faces-contour', type: 'line', source: 'faces', layout: { 'line-join': 'round' },
        paint: { 'line-color': ['to-color', ['feature-state', 'contour'], '#8aa3bc'], 'line-width': bord((trait) => trait), 'line-offset': retrait, 'line-opacity': opaciteBord },
      },
      {
        id: 'trace-lisere', type: 'line', source: 'trace', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#ffffff', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 5, 14, 9] },
      },
      {
        id: 'trace', type: 'line', source: 'trace', filter: ['!=', ['get', 'type'], 'remontee'], layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': ['get', 'couleur'], 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 2.6, 14, 5] },
      },
      {
        id: 'trace-remontee', type: 'line', source: 'trace', filter: ['==', ['get', 'type'], 'remontee'],
        paint: { 'line-color': ['get', 'couleur'], 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 2.6, 14, 5], 'line-dasharray': [1.6, 1] },
      },
      {
        // Bâtiments de l'IGN à leur hauteur mesurée : toits enneigés sur les fonds d'hiver (couleur réglée par fond()).
        id: 'batiments', type: 'fill-extrusion', source: 'batiments', minzoom: 13,
        paint: {
          'fill-extrusion-color': mursBatiments(COULEUR_BATIMENTS.hiver), 'fill-extrusion-height': ['-', ['get', 'h'], TOIT], 'fill-extrusion-base': 0,
          'fill-extrusion-opacity': ['interpolate', ['linear'], ['zoom'], 13, 0, 13.8, 1], 'fill-extrusion-vertical-gradient': true,
        },
      },
      {
        id: 'batiments-toits', type: 'fill-extrusion', source: 'batiments', minzoom: 13,
        paint: {
          'fill-extrusion-color': COULEUR_BATIMENTS.hiver.toits, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': ['-', ['get', 'h'], TOIT],
          'fill-extrusion-opacity': ['interpolate', ['linear'], ['zoom'], 13, 0, 13.8, 1], 'fill-extrusion-vertical-gradient': false,
        },
      },
      {
        id: 'noms-remontees', type: 'symbol', source: 'remontees', minzoom: 13.2,
        layout: { 'symbol-placement': 'line-center', 'text-field': ['get', 'nom'], 'text-font': POLICE_M, 'text-size': 12, 'text-offset': [0, -0.9] },
        paint: { 'text-color': '#2b435a', 'text-halo-color': 'rgba(255,255,255,0.85)', 'text-halo-width': 1.4 },
      },
      {
        id: 'sommets', type: 'symbol', source: 'reperes', filter: ['all', ['!=', ['get', 'type'], 'station'], etage()],
        layout: {
          'icon-image': ['case', ['==', ['get', 'type'], 'sommet'], 'sommet', ''],
          'text-field': ['case', ['all', ['in', ['get', 'type'], ['literal', ['sommet', 'col']]], ['!=', ['get', 'alt'], null]],
            ['concat', ['get', 'nom'], '\n', ['to-string', ['get', 'alt']], ' m'], ['get', 'nom']],
          'text-font': POLICE_M, 'text-size': ['match', ['get', 'rang'], 1, 13, 12], 'text-anchor': 'top', 'text-offset': [0, 0.45], 'text-line-height': 1.1, 'text-max-width': 9, 'text-optional': false,
          'symbol-sort-key': ['get', 'rang'],
        },
        paint: {
          'text-color': ['match', ['get', 'type'], ['lac', 'glacier'], '#1f5f9c', '#10263b'],
          'text-halo-color': 'rgba(255,255,255,0.85)', 'text-halo-width': 1.4,
        },
      },
      {
        // De loin, elles ne tiennent pas toutes : la meilleure neige passe d'abord.
        id: 'pastilles', type: 'symbol', source: 'pastilles',
        layout: {
          'icon-image': ['get', 'image'], 'icon-size': ['interpolate', ['linear'], ['zoom'], 10, 0.66, 12.5, 0.9, 14, 1],
          'symbol-sort-key': ['get', 'ordre'], 'icon-padding': 0, 'symbol-z-order': 'auto',
        },
      },
      {
        // Au-dessus des pastilles : la carte place d'abord les étiquettes du dessus, celle-ci doit rester lisible.
        id: 'zones-noms', type: 'symbol', source: 'zones', minzoom: 11.2, filter: ['==', ['geometry-type'], 'Point'],
        layout: { 'text-field': ['concat', ['get', 'nom'], ' :\n', ['get', 'regle']], 'text-font': POLICE, 'text-size': 12, 'text-max-width': 14, 'text-line-height': 1.15 },
        paint: { 'text-color': '#0b5d3b', 'text-halo-color': 'rgba(255,255,255,0.9)', 'text-halo-width': 1.6 },
      },
      {
        id: 'stations', type: 'symbol', source: 'reperes', filter: ['==', ['get', 'type'], 'station'],
        layout: { 'text-field': ['get', 'nom'], 'text-font': ['Barlow Bold', 'Barlow'], 'text-size': ['interpolate', ['linear'], ['zoom'], 10, 13, 14, 17], 'symbol-sort-key': ['get', 'rang'], 'text-padding': 4 },
        paint: { 'text-color': '#10263b', 'text-halo-color': 'rgba(255,255,255,0.9)', 'text-halo-width': 1.8 },
      },
      { id: 'trace-points', type: 'symbol', source: 'trace-points', layout: { 'icon-image': ['get', 'image'], 'icon-allow-overlap': true, 'icon-ignore-placement': true } },
      {
        id: 'curseur', type: 'circle', source: 'curseur',
        paint: { 'circle-radius': 8, 'circle-color': '#ffffff', 'circle-stroke-color': '#e0005c', 'circle-stroke-width': 4, 'circle-pitch-alignment': 'viewport' },
      },
    ],
  };
}

/** Plus on s'approche, plus on nomme de sommets. */
function etage(): ExpressionSpecification {
  return ['<=', ['get', 'rang'], ['step', ['zoom'], 1, 11.4, 2, 13, 3]] as unknown as ExpressionSpecification;
}
