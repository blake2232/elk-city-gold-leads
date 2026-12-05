/* Elk City Gold Leads — static MapLibre app (no build step). UI structure follows the newer Oregon Gold app
   (bottom sheet, tabs, layer toggles); data bundle approach follows the older Oregon Gold Leads app (data/*.js, img/, build.py). */
(function () {
'use strict';
const ELK = window.ELK, C = ELK.core;
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const wide = () => matchMedia('(min-width:900px)').matches;
const fmt = (n, d = 0) => (n == null ? '' : Number(n).toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d }));
const CITE = { PP610: 'PP 610', MII9: 'Idaho Mining Hist. 9', NPS: 'Nezperce Story', C9: 'USGS Circ. 9', IC7023: 'USBM IC-7023', B19: 'IGS Bull. 19', DWM206: 'IGS DWM-206', SUM: 'summary.md', SF: 'south_fork.md', RPT: 'prospect study', MRDS: 'MRDS' };
const citeHTML = (keys) => String(keys || '').split(',').filter(Boolean).map((k) => `<span class="cite" title="${esc((C.src[k] || [k])[0])}">${esc(CITE[k] || k)}</span>`).join('');
const gmDir = (it) => `https://www.google.com/maps/dir/?api=1&destination=${it.lat},${it.lon}&travelmode=driving`;
const gmView = (it) => `https://www.google.com/maps/search/?api=1&query=${it.lat},${it.lon}`;
const miles = (a, b, c, d) => { const R = 3958.8, r = Math.PI / 180, dl = (c - a) * r, dn = (d - b) * r; const x = Math.sin(dl / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(dn / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(x)); };
let me = null;
const distTxt = (it) => (me && it.lat != null ? `${fmt(miles(me.lat, me.lon, it.lat, it.lon))} mi` : '');
function landCls(x) { x = String(x || ''); return /USFS/i.test(x) ? 'USFS' : /BLM/i.test(x) ? 'BLM' : /State/i.test(x) ? 'State' : /Private/i.test(x) ? 'Private' : 'Other'; }
const LAND_COLOR = { USFS: '#3fb950', BLM: '#e3a008', State: '#4da3ff', Private: '#f26d6d', Other: '#8b96a3' };
const LAND_TXT = { USFS: 'USFS', BLM: 'BLM', State: 'State', Private: 'Private / unknown', Other: 'Not covered' };
const landBadge = (x) => { const c = landCls(x); return `<span class="badge b-${c}">${LAND_TXT[c]}</span>`; };

/* ---------- basemaps ---------- */
/* Satellite = Esri World Imagery. Native tiles around Elk City go to z19; z20 is a
   "Map data not yet available" placeholder, so source maxzoom is 19 and the map
   may overzoom one step to 20. Clarity is the older Esri snapshot, native to z18.
   Hybrid is Esri imagery plus place and road labels. */
const ESRI_WORLD = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
const BASES = {
  dark: { name: 'Dark', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}'], max: 16, attr: 'Esri, HERE, Garmin, © OpenStreetMap contributors' },
  topo: { name: 'Topo', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}'], max: 17, attr: 'Esri, USGS, NOAA, HERE, Garmin' },
  sat: { name: 'Satellite', tiles: [ESRI_WORLD], max: 19, attr: 'Esri, Vantor, Earthstar Geographics, and the GIS User Community' },
  clarity: { name: 'Clarity', tiles: ['https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'], max: 18, attr: 'Esri World Imagery (Clarity)' },
  hybrid: { name: 'Hybrid', tiles: [ESRI_WORLD], max: 19, labels: true, attr: 'Esri, Vantor, Earthstar Geographics, and the GIS User Community' },
};
const params0 = new URLSearchParams(location.search);
let base = params0.get('base') || localStorage.getItem('ecg-base') || 'dark';
if (!BASES[base]) base = 'dark';
const baseUrl = location.href.replace(/[#?].*$/, '').replace(/[^/]*$/, '');
const style = {
  version: 8,
  glyphs: baseUrl + 'fonts/{fontstack}/{range}.pbf',
  sources: Object.fromEntries(Object.entries(BASES).map(([k, b]) => [k, { type: 'raster', tiles: b.tiles, tileSize: 256, maxzoom: b.max, attribution: b.attr }])),
  layers: [],
};
style.sources.darkref = { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 16 };
style.sources.places = { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 16, attribution: 'Esri' };
style.sources.roads = { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 19, attribution: 'Esri' };
const labOn = !!(BASES[base] && BASES[base].labels);
style.layers = [...Object.keys(BASES).map((k) => ({ id: 'base-' + k, type: 'raster', source: k, layout: { visibility: k === base ? 'visible' : 'none' } })),
  { id: 'base-darkref', type: 'raster', source: 'darkref', layout: { visibility: base === 'dark' ? 'visible' : 'none' } },
  { id: 'base-places', type: 'raster', source: 'places', layout: { visibility: labOn ? 'visible' : 'none' } },
  { id: 'base-roads', type: 'raster', source: 'roads', layout: { visibility: labOn ? 'visible' : 'none' } }];
const map = new maplibregl.Map({ container: 'map', style, bounds: [[-115.80, 45.62], [-115.22, 45.98]], fitBoundsOptions: { padding: { top: 70, bottom: 90, left: 10, right: 10 } }, minZoom: 6, maxZoom: 20, attributionControl: { compact: true }, hash: false });
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right');
map.touchZoomRotate.disableRotation(); map.dragRotate.disable();
function setBase(k) {
  if (!BASES[k]) return;
  base = k; localStorage.setItem('ecg-base', k);
  for (const id of Object.keys(BASES)) map.setLayoutProperty('base-' + id, 'visibility', id === k ? 'visible' : 'none');
  map.setLayoutProperty('base-darkref', 'visibility', k === 'dark' ? 'visible' : 'none');
  const showLab = !!BASES[k].labels;
  map.setLayoutProperty('base-places', 'visibility', showLab ? 'visible' : 'none');
  map.setLayoutProperty('base-roads', 'visibility', showLab ? 'visible' : 'none');
  $('#base-name').textContent = BASES[k].name;
}

/* ---------- layer registry ---------- */
const CNT = C.counts, SH = C.stream_share;
const LAYERS = [
  { grp: 'Placer prospectivity study (desk screening)' },
  { id: 'targets', label: 'Ranked placer target reaches', note: '15 reaches: ranks 1–10 full model, 11–15 frontier analogues', color: '#f2b84b', on: true, dom: true },
  { id: 'tpoly', label: 'Target reach polygons', note: 'scoring polygons behind each target (8–66 ha)', color: '#f2b84b', on: true, ids: ['tpoly-fill', 'tpoly-line'] },
  { id: 'score', label: 'Prospectivity score heat-map', note: '0–1, valley-floor candidate domain only (full model)', color: '#f58a3a', on: true, ids: ['score'] },
  { id: 'frontier', label: 'Frontier score heat-map', note: 'model without the known-placer term (F5)', color: '#c0285a', on: false, ids: ['frontier'] },
  { id: 'terr', label: 'Terrace / bench patches ≥ 1 ha', note: `${CNT.terraces} flat valley surfaces by height above drainage`, color: '#6fdc8c', on: true, lazy: 'terraces', ids: ['terr-fill', 'terr-line'] },
  { id: 'streams', label: 'Streams ≥ 0.5 km²', note: 'coloured by 300 m channel gradient (1–3 %, ≥ 3 %)', color: '#3b82c4', on: true, lazy: 'streams', ids: ['streams'] },
  { id: 'lowgrad', label: 'Low-gradient reaches (< 1 %)', note: `${SH[0]} % of mapped stream length (placer-trap geometry)`, color: '#2fe0ff', on: true, lazy: 'streams', ids: ['lowgrad'] },
  { grp: 'Known gold sites & leads' },
  { id: 'sites', label: 'USGS MRDS gold sites', note: `${C.sites.length} records, clustered · blue placer, gold lode`, color: '#f2b84b', on: true, ids: ['sites-cl', 'sites-cn', 'sites-pt'] },
  { id: 'others', label: 'Other MRDS records (non-gold)', note: `${C.others.length} records: tungsten, antimony, REE, gravel…`, color: '#ff7eb6', on: false, ids: ['others-pt'] },
  { id: 'leads', label: 'Overlooked leads in the old reports', note: `${C.leads.length} approximate points from USGS/USBM/IGS text`, color: '#ff8a3d', on: true, dom: true },
  { id: 'districts', label: 'Mining districts (history)', note: '8 centre markers — tap for sourced history', color: '#b57edc', on: true, dom: true },
  { grp: 'South Fork Clearwater (Hwy 14) — dredging & claims' },
  { id: 'sfreach', label: 'Dredge-eligible / closed reaches', note: 'green: above Harpster Br. (Jul 15–Aug 15); grey dashed: closed', color: '#00c36b', on: true, ids: ['sf-open', 'sf-closed'] },
  { id: 'stretch', label: 'Ranked small-dredge stretches', note: '5 approximate stretches (write-up judgement)', color: '#ff7f00', on: true, ids: ['stretch'] },
  { id: 'mouths', label: 'Tributary mouths (closed to dredging)', note: `${C.sf.mouths.length} NHD mouths, approximate`, color: '#ffe14d', on: true, ids: ['mouths'] },
  { id: 'delin', label: '2024 USFS-delineated dredge reaches', note: `${C.sf.delin.length} points, operators omitted`, color: '#1a8f3c', on: false, ids: ['delin'] },
  { id: 'sfclaims', label: 'BLM claims touching the river', note: `${CNT.sf_claims} PLSS-approximate polygons`, color: '#4da3ff', on: false, lazy: 'claims', ids: ['sfclaims-fill', 'sfclaims-line'] },
  { grp: 'Land status & claims (verify — generalized data)' },
  { id: 'sma', label: 'Land status: BLM Surface Management Agency', note: 'USFS / BLM / State / Private-or-unknown (limited scale)', color: '#3fb950', on: false, lazy: 'land', ids: ['sma-fill'] },
  { id: 'forest', label: 'Nez Perce–Clearwater NF boundary', note: 'USFS boundary line', color: '#2ea043', on: false, lazy: 'land', ids: ['forest-line'] },
  { id: 'wild', label: 'Designated wilderness', note: 'Frank Church–RONR, Gospel-Hump, Selway-Bitterroot', color: '#7ee787', on: false, lazy: 'land', ids: ['wild-fill', 'wild-line'] },
  { id: 'mlrs', label: 'BLM MLRS active/filed claims (study area)', note: `${CNT.mlrs} PLSS-derived polygons — overstate claim counts`, color: '#f26d6d', on: false, lazy: 'claims', ids: ['mlrs-fill', 'mlrs-line'] },
  { grp: 'Geology & structure' },
  { id: 'faults', label: 'Bedrock faults (IGS)', note: `${CNT.faults} mapped faults / shear zones`, color: '#ff6b6b', on: false, lazy: 'structure', ids: ['faults'] },
  { id: 'lineaments', label: 'DEM lineaments', note: `${CNT.lineaments} segments (mapped, not scored)`, color: '#ffd166', on: false, lazy: 'structure', ids: ['lineaments'] },
  { id: 'alt', label: 'Sentinel-2 iron/clay anomalies', note: `${CNT.alteration} polygons — sparse, forest-masked`, color: '#e056fd', on: false, lazy: 'alteration', ids: ['alt'] },
  { id: 'relief', label: 'Shaded relief (online)', note: 'Esri World Hillshade tiles, needs network', color: '#aab4c0', on: false, ids: ['relief'] },
];
const BYID = Object.fromEntries(LAYERS.filter((l) => l.id).map((l) => [l.id, l]));
const vis = Object.fromEntries(LAYERS.filter((l) => l.id).map((l) => [l.id, !!l.on]));
const added = {}, loading = {};
const items = [];
const markers = { targets: [], leads: [], districts: [] };
const NIL = { type: 'FeatureCollection', features: [] };
function loadScript(name) {
  if (ELK[name]) return Promise.resolve();
  if (loading[name]) return loading[name];
  return (loading[name] = new Promise((res, rej) => { const s = document.createElement('script'); s.src = `data/${name}.js`; s.onload = res; s.onerror = () => rej(new Error('failed to load data/' + name + '.js')); document.head.appendChild(s); }));
}
const B = { land: 'a-land', ras: 'a-ras', poly: 'a-poly', line: 'a-line', pt: 'a-pt' };
const vis0 = (id) => ({ visibility: vis[id] ? 'visible' : 'none' });
function bbox4([w, s, e, n]) { return [[w, n], [e, n], [e, s], [w, s]]; }
const ADDERS = {
  tpoly() {
    map.addSource('tpoly', { type: 'geojson', data: C.tpolys });
    map.addLayer({ id: 'tpoly-fill', type: 'fill', source: 'tpoly', layout: vis0('tpoly'), paint: { 'fill-color': ['case', ['get', 'frontier'], '#4fd1c5', '#f2b84b'], 'fill-opacity': 0.28 } }, B.poly);
    map.addLayer({ id: 'tpoly-line', type: 'line', source: 'tpoly', layout: vis0('tpoly'), paint: { 'line-color': ['case', ['get', 'frontier'], '#4fd1c5', '#f2b84b'], 'line-width': 1.6 } }, B.poly);
  },
  score() { map.addSource('score', { type: 'image', url: C.rasters.full.img, coordinates: bbox4(C.rasters.full.bounds) }); map.addLayer({ id: 'score', type: 'raster', source: 'score', layout: vis0('score'), paint: { 'raster-opacity': 0.85, 'raster-fade-duration': 0 } }, B.ras); },
  frontier() { map.addSource('frontier', { type: 'image', url: C.rasters.frontier.img, coordinates: bbox4(C.rasters.frontier.bounds) }); map.addLayer({ id: 'frontier', type: 'raster', source: 'frontier', layout: vis0('frontier'), paint: { 'raster-opacity': 0.85, 'raster-fade-duration': 0 } }, B.ras); },
  terr() {
    map.addSource('terr', { type: 'geojson', data: ELK.terraces });
    const col = ['match', ['get', 'cl'], 'floodplain (HAND<3 m)', '#5aa9ff', 'low terrace/bench (3-15 m)', '#6fdc8c', '#d6a84e'];
    map.addLayer({ id: 'terr-fill', type: 'fill', source: 'terr', layout: vis0('terr'), paint: { 'fill-color': col, 'fill-opacity': 0.42 } }, B.poly);
    map.addLayer({ id: 'terr-line', type: 'line', source: 'terr', layout: vis0('terr'), paint: { 'line-color': col, 'line-width': 0.8, 'line-opacity': 0.9 } }, B.poly);
  },
  streams() {
    if (!map.getSource('streams')) map.addSource('streams', { type: 'geojson', data: ELK.streams });
    if (!map.getLayer('streams')) map.addLayer({ id: 'streams', type: 'line', source: 'streams', filter: ['!=', ['get', 'c'], 0], layout: vis0('streams'), paint: { 'line-color': ['match', ['get', 'c'], 1, '#4d8fd0', 2, '#2f5b8c', '#667'], 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 0.8, 14, 2] } }, B.line);
    if (!map.getLayer('lowgrad')) map.addLayer({ id: 'lowgrad', type: 'line', source: 'streams', filter: ['==', ['get', 'c'], 0], layout: vis0('lowgrad'), paint: { 'line-color': '#2fe0ff', 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 1.4, 14, 3.4] } }, B.line);
  },
  lowgrad() { ADDERS.streams(); },
  sites() {
    const feats = C.sites.filter((s) => !s.dist).map((s) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [s.lon, s.lat] }, properties: { id: s.id, n: s.name, t: s.t, r: s.st === 'Producer' ? 8 : s.st === 'Past Producer' ? 6 : s.st === 'Prospect' ? 4.5 : 3.8 } }));
    map.addSource('sites', { type: 'geojson', data: { type: 'FeatureCollection', features: feats }, cluster: true, clusterRadius: 40, clusterMaxZoom: 11 });
    map.addLayer({ id: 'sites-cl', type: 'circle', source: 'sites', filter: ['has', 'point_count'], layout: vis0('sites'), paint: { 'circle-color': ['step', ['get', 'point_count'], '#6b5a2a', 15, '#9a7a2a', 50, '#d29b2c'], 'circle-radius': ['step', ['get', 'point_count'], 14, 15, 19, 50, 25], 'circle-opacity': 0.88, 'circle-stroke-width': 2, 'circle-stroke-color': 'rgba(242,184,75,.35)' } }, B.pt);
    map.addLayer({ id: 'sites-cn', type: 'symbol', source: 'sites', filter: ['has', 'point_count'], layout: { ...vis0('sites'), 'text-field': ['get', 'point_count_abbreviated'], 'text-font': ['Open Sans Semibold'], 'text-size': 12, 'text-allow-overlap': true }, paint: { 'text-color': '#fff' } }, B.pt);
    map.addLayer({ id: 'sites-pt', type: 'circle', source: 'sites', filter: ['!', ['has', 'point_count']], layout: vis0('sites'), paint: { 'circle-color': ['match', ['get', 't'], 'Placer', '#4da3ff', 'Lode', '#f2b84b', 'Unspecified', '#d0d7de', '#8b96a3'], 'circle-radius': ['interpolate', ['linear'], ['zoom'], 8, ['*', ['get', 'r'], 0.8], 13, ['*', ['get', 'r'], 1.3]], 'circle-opacity': 0.92, 'circle-stroke-width': 1, 'circle-stroke-color': '#0d1117' } }, B.pt);
  },
  others() {
    const feats = C.others.filter((s) => !s.dist).map((s) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [s.lon, s.lat] }, properties: { id: s.id, n: s.name } }));
    map.addSource('others', { type: 'geojson', data: { type: 'FeatureCollection', features: feats } });
    map.addLayer({ id: 'others-pt', type: 'circle', source: 'others', layout: vis0('others'), paint: { 'circle-color': '#ff7eb6', 'circle-radius': 5, 'circle-stroke-width': 1, 'circle-stroke-color': '#0d1117' } }, B.pt);
  },
  sfreach() {
    map.addSource('sfopen', { type: 'geojson', data: C.sf.open }); map.addSource('sfclosed', { type: 'geojson', data: C.sf.closed });
    map.addLayer({ id: 'sf-closed', type: 'line', source: 'sfclosed', layout: vis0('sfreach'), paint: { 'line-color': '#9aa4b0', 'line-width': 3, 'line-dasharray': [2, 1.5] } }, B.line);
    map.addLayer({ id: 'sf-open', type: 'line', source: 'sfopen', layout: vis0('sfreach'), paint: { 'line-color': '#00c36b', 'line-width': 4 } }, B.line);
  },
  stretch() {
    map.addSource('stretch', { type: 'geojson', data: C.sf.stretches });
    map.addLayer({ id: 'stretch', type: 'line', source: 'stretch', layout: { ...vis0('stretch'), 'line-cap': 'round' }, paint: { 'line-color': ['match', ['get', 'rank'], 1, '#ff7f00', 2, '#c77dff', 3, '#d98b4a', 4, '#f781bf', '#bbbbbb'], 'line-width': 8, 'line-opacity': 0.7 } }, B.line);
  },
  mouths() {
    map.addSource('mouths', { type: 'geojson', data: { type: 'FeatureCollection', features: C.sf.mouths.map((m) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [m.lon, m.lat] }, properties: { n: m.name } })) } });
    map.addLayer({ id: 'mouths', type: 'circle', source: 'mouths', layout: vis0('mouths'), paint: { 'circle-radius': 5, 'circle-color': '#ffe14d', 'circle-stroke-width': 1.5, 'circle-stroke-color': '#000' } }, B.pt);
  },
  delin() {
    map.addSource('delin', { type: 'geojson', data: { type: 'FeatureCollection', features: C.sf.delin.map((m) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [m.lon, m.lat] }, properties: { n: m.n } })) } });
    map.addLayer({ id: 'delin', type: 'circle', source: 'delin', layout: vis0('delin'), paint: { 'circle-radius': 4.5, 'circle-color': '#1a8f3c', 'circle-stroke-width': 1.5, 'circle-stroke-color': '#fff' } }, B.pt);
  },
  sfclaims() {
    map.addSource('sfclaims', { type: 'geojson', data: ELK.claims.sf });
    const col = ['case', ['in', 'laccer', ['downcase', ['get', 'type']]], '#4da3ff', '#f26d6d'];
    map.addLayer({ id: 'sfclaims-fill', type: 'fill', source: 'sfclaims', layout: vis0('sfclaims'), paint: { 'fill-color': col, 'fill-opacity': 0.14 } }, B.poly);
    map.addLayer({ id: 'sfclaims-line', type: 'line', source: 'sfclaims', layout: vis0('sfclaims'), paint: { 'line-color': col, 'line-width': 1 } }, B.poly);
  },
  mlrs() {
    map.addSource('mlrs', { type: 'geojson', data: ELK.claims.mlrs });
    const col = ['case', ['in', 'laccer', ['downcase', ['get', 'type']]], '#4da3ff', '#f26d6d'];
    map.addLayer({ id: 'mlrs-fill', type: 'fill', source: 'mlrs', layout: vis0('mlrs'), paint: { 'fill-color': col, 'fill-opacity': 0.1 } }, B.poly);
    map.addLayer({ id: 'mlrs-line', type: 'line', source: 'mlrs', layout: vis0('mlrs'), paint: { 'line-color': col, 'line-width': 0.7, 'line-opacity': 0.8 } }, B.poly);
  },
  faults() { if (!map.getSource('faults')) map.addSource('faults', { type: 'geojson', data: ELK.structure.faults }); map.addLayer({ id: 'faults', type: 'line', source: 'faults', layout: vis0('faults'), paint: { 'line-color': '#ff6b6b', 'line-width': 1.1, 'line-dasharray': [3, 2] } }, B.line); },
  lineaments() { if (!map.getSource('lineaments')) map.addSource('lineaments', { type: 'geojson', data: ELK.structure.lineaments }); map.addLayer({ id: 'lineaments', type: 'line', source: 'lineaments', layout: vis0('lineaments'), paint: { 'line-color': '#ffd166', 'line-width': 1.6, 'line-dasharray': [1, 2] } }, B.line); },
  alt() { map.addSource('alt', { type: 'geojson', data: ELK.alteration }); map.addLayer({ id: 'alt', type: 'fill', source: 'alt', layout: vis0('alt'), paint: { 'fill-color': '#e056fd', 'fill-opacity': 0.5 } }, B.poly); },
  sma() {
    map.addSource('sma', { type: 'geojson', data: ELK.land.sma });
    map.addLayer({ id: 'sma-fill', type: 'fill', source: 'sma', layout: vis0('sma'), paint: { 'fill-color': ['match', ['get', 'code'], 'USFS', '#2ea043', 'BLM', '#d29922', 'ST', '#388bfd', '#8b96a3'], 'fill-opacity': ['match', ['get', 'code'], 'PVT', 0.16, 0.26], 'fill-outline-color': 'rgba(255,255,255,.25)' } }, B.land);
  },
  forest() { map.addSource('forest', { type: 'geojson', data: ELK.land.forest }); map.addLayer({ id: 'forest-line', type: 'line', source: 'forest', layout: vis0('forest'), paint: { 'line-color': '#2ea043', 'line-width': 2.2, 'line-dasharray': [4, 2] } }, B.land); },
  wild() {
    map.addSource('wild', { type: 'geojson', data: ELK.land.wilderness });
    map.addLayer({ id: 'wild-fill', type: 'fill', source: 'wild', layout: vis0('wild'), paint: { 'fill-color': '#7ee787', 'fill-opacity': 0.14 } }, B.land);
    map.addLayer({ id: 'wild-line', type: 'line', source: 'wild', layout: vis0('wild'), paint: { 'line-color': '#7ee787', 'line-width': 1.6 } }, B.land);
  },
  relief() {
    map.addSource('relief', { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 16, attribution: 'Esri, USGS, NOAA' });
    map.addLayer({ id: 'relief', type: 'raster', source: 'relief', layout: vis0('relief'), paint: { 'raster-opacity': 0.5 } }, B.ras);
  },
};
// layers that share one ADDER (data source) are tracked by adder name
const ADD_OF = { lowgrad: 'streams' };
async function ensure(id) {
  const L = BYID[id]; if (!L || L.dom) return;
  const key = ADD_OF[id] || id;
  if (added[key]) return;
  added[key] = true;
  try { if (L.lazy) await loadScript(L.lazy); ADDERS[key](); }
  catch (e) { added[key] = false; toast('Could not load layer: ' + e.message); console.error(e); }
}
async function toggleLayer(id, on) {
  vis[id] = on; const L = BYID[id];
  if (L.dom) { (markers[id] || []).forEach((m) => (m.getElement().style.display = on ? '' : 'none')); if (id === 'leads' && map.getLayer('lead-reach')) map.setLayoutProperty('lead-reach', 'visibility', on ? 'visible' : 'none'); return; }
  if (on) await ensure(id);
  for (const lid of L.ids) if (map.getLayer(lid)) map.setLayoutProperty(lid, 'visibility', on ? 'visible' : 'none');
}

/* ---------- markers & items ---------- */
function mkEl(cls, html, bg) { const el = document.createElement('div'); el.className = 'mk ' + cls; if (bg) el.style.background = bg; el.innerHTML = html; return el; }
function addMarker(it, group, el) {
  el.addEventListener('click', (e) => { e.stopPropagation(); select(it); });
  const m = new maplibregl.Marker({ element: el, anchor: 'center' }).setLngLat([it.lon, it.lat]).addTo(map);
  markers[group].push(m); it.marker = m; if (!vis[group]) el.style.display = 'none';
}
function stretchFeat(p) { return { title: `Small-dredge stretch #${p.rank} (approximate)`, sub: p.title, pills: ['<span class="badge b-INFO">South Fork</span>', '<span class="badge b-Other">Judgement</span>'], facts: [['Why this stretch', p.body]], warn: ['Ranking is a judgement in the project write-up, not a guarantee of gold. All five stretches are on the open reach: July 15 to August 15, permits and a Plan of Operations required. Lines are approximate.'], src: 'Source: south_fork.md §4 (IC-7023 for grades; 2024 USFS postseason report; BLM claim service).' }; }
function buildItems() {
  for (const t of C.targets) {
    const it = { kind: 'target', key: 't' + t.rank, t, lat: t.lat, lon: t.lon, name: `#${t.rank} ${t.drainage}`, sub: `${t.landform} · ${fmt(t.ha, 1)} ha · score ${t.score.toFixed(2)}`, tag: 'Target' };
    items.push(it);
    const lc = landCls(t.sma), fr = t.sel !== 'full-model';
    addMarker(it, 'targets', mkEl('tgt' + (t.rank === 1 ? ' top' : '') + (fr ? ' fr' : ''), String(t.rank), LAND_COLOR[lc]));
  }
  const reaches = C.leads.filter((l) => l.line).map((l) => ({ type: 'Feature', geometry: l.line, properties: { id: l.id } }));
  if (reaches.length && !map.getSource('lead-reach')) {
    map.addSource('lead-reach', { type: 'geojson', data: { type: 'FeatureCollection', features: reaches } });
    map.addLayer({ id: 'lead-reach', type: 'line', source: 'lead-reach', layout: { visibility: vis.leads ? 'visible' : 'none', 'line-cap': 'round' }, paint: { 'line-color': '#ff8a3d', 'line-width': 4, 'line-dasharray': [1.5, 1.2], 'line-opacity': 0.95 } }, B.pt);
  }
  for (const l of C.leads) { const it = { kind: 'lead', key: l.id, l, lat: l.lat, lon: l.lon, name: l.name, sub: l.src, tag: 'Lead' }; items.push(it); addMarker(it, 'leads', mkEl('lead', '★')); }
  for (const d of C.districts) { const it = { kind: 'district', key: d.id, d, lat: d.lat, lon: d.lon, name: d.name + (['american-river', 'red-river', 'crooked-orogrande'].includes(d.id) ? '' : ' district'), sub: d.anchor, tag: 'History' }; items.push(it); d.item = it; addMarker(it, 'districts', mkEl('dist', 'H')); }
  for (const s of C.sites) items.push({ kind: 'site', key: 's' + s.id, s, lat: s.lat, lon: s.lon, name: s.name, sub: s.dist ? 'District-level MRDS record (shown on the district marker)' : `${s.t === 'Not typed' ? '' : s.t + ' · '}${s.st}${s.di ? ' · ' + s.di : ''}`, tag: 'MRDS' });
  for (const s of C.others) items.push({ kind: 'other', key: 'o' + s.id, s, lat: s.lat, lon: s.lon, name: s.name, sub: `non-gold MRDS · ${s.cm} · ${s.st}`, tag: 'MRDS' });
  for (const f of C.sf.stretches.features) {
    const p = f.properties, cs = f.geometry.coordinates.flat(), lons = cs.map((c) => c[0]), lats = cs.map((c) => c[1]);
    items.push({ kind: 'feat', key: 'st' + p.rank, lat: p.mid ? p.mid[1] : (Math.min(...lats) + Math.max(...lats)) / 2, lon: p.mid ? p.mid[0] : (Math.min(...lons) + Math.max(...lons)) / 2, bounds: [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], name: `Dredge stretch rank ${p.rank}`, sub: p.title, tag: 'South Fork', f: stretchFeat(p) });
  }
}

/* ---------- sheet ---------- */
const sheet = $('#sheet'), body = $('#sheet-body');
let view = { name: 'none' }, lastList = { name: 'leads' };
function openSheet(state = 'half') { sheet.classList.remove('hide', 'full', 'peek'); if (state !== 'half') sheet.classList.add(state); }
function closeSheet() { sheet.classList.add('hide'); setTab('map'); }
function setTab(t) { document.querySelectorAll('#nav button').forEach((b) => b.classList.toggle('on', b.dataset.tab === t)); }
function go(v, state) { view = v; render(); body.scrollTop = 0; if (state || sheet.classList.contains('hide')) openSheet(state || 'half'); }
document.querySelectorAll('#nav button').forEach((b) => b.addEventListener('click', () => {
  const t = b.dataset.tab; setTab(t);
  if (t === 'map') { clearSel(); closeSheet(); return; }
  $('#q').value = ''; $('#qclear').hidden = true;
  go({ name: t });
}));
(() => {
  const g = $('#grab'); let y0 = null;
  g.addEventListener('pointerdown', (e) => { y0 = e.clientY; g.setPointerCapture(e.pointerId); });
  g.addEventListener('pointerup', (e) => {
    if (y0 == null) return; const dy = e.clientY - y0; y0 = null; const full = sheet.classList.contains('full');
    if (Math.abs(dy) < 6) { sheet.classList.toggle('full'); sheet.classList.remove('peek'); return; }
    if (dy < -30) { sheet.classList.remove('peek'); sheet.classList.add('full'); }
    else if (dy > 30) { if (full) sheet.classList.remove('full'); else if (sheet.classList.contains('peek')) closeSheet(); else sheet.classList.add('peek'); }
  });
})();
const lb = $('#lb');
lb.addEventListener('click', () => (lb.hidden = true));
function zoomImg(src) { $('img', lb).src = src; lb.hidden = false; }

/* ---------- renderers ---------- */
const FNAMES = [['F1 Source influence', 0.30], ['F2 Channel gradient', 0.15], ['F3 Contributing area', 0.10], ['F4 Terrace/bench', 0.10], ['F5 Known placer', 0.15], ['F6 Favourable geology', 0.15], ['F7 Structure', 0.05]];
const btn = (cls, href, txt) => `<a class="btn ${cls}" href="${href}" target="_blank" rel="noopener">${txt}</a>`;
const head = (title, sub, pills, backTo) => `<div class="hd">${backTo ? `<button class="back" data-back aria-label="Back">←</button>` : ''}<div class="t"><h2>${title}</h2>${sub ? `<div class="sub">${sub}</div>` : ''}</div><button class="close" data-close aria-label="Close">✕</button></div>${pills ? `<div class="pills">${pills.join(' ')}</div>` : ''}`;
function wireHead() {
  body.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => { clearSel(); closeSheet(); }));
  body.querySelectorAll('[data-back]').forEach((b) => b.addEventListener('click', () => { clearSel(); go(lastList.name === 'rules' ? { name: 'leads' } : { name: lastList.name }); setTab(lastList.name); }));
  body.querySelectorAll('[data-zoom]').forEach((i) => i.addEventListener('click', () => zoomImg(i.dataset.zoom)));
  body.querySelectorAll('[data-sel]').forEach((b) => b.addEventListener('click', () => { const it = items.find((x) => x.key === b.dataset.sel); if (it) select(it); }));
  body.querySelectorAll('[data-doc]').forEach((b) => b.addEventListener('click', () => go({ name: 'doc', key: b.dataset.doc, from: view })));
  body.querySelectorAll('[data-tab-go]').forEach((b) => b.addEventListener('click', () => { setTab(b.dataset.tabGo); go({ name: b.dataset.tabGo }); }));
}
const shares = (o) => Object.entries(o || {}).map(([k, v]) => `${esc(k)} ${Math.round(v * 100)}%`).join(', ');
function renderTarget(it) {
  const t = it.t, fr = t.sel !== 'full-model', lc = landCls(t.sma);
  const pills = [landBadge(t.sma), fr ? '<span class="badge b-FRONT">Frontier analogue</span>' : '<span class="badge best">Full-model rank</span>', t.wild ? '<span class="badge b-Other">Wilderness</span>' : '', /historic|tailings|dredge/i.test(t.lidar) ? '<span class="badge b-CLAIMED">Historic workings</span>' : ''];
  const facs = t.F.map((v, i) => `<div class="fbar"><span>${FNAMES[i][0]} <small class="mini">×${FNAMES[i][1]}</small></span><div class="tr"><i style="width:${Math.round(v * 100)}%"></i></div><span>${v.toFixed(2)}</span></div>`).join('');
  return head(`#${t.rank} ${esc(t.drainage)}`, `${esc(t.landform)} · ${fmt(t.ha, 1)} ha · elev ${fmt(t.elev)} m · score <b>${t.score.toFixed(2)}</b>${fr ? ` (frontier ${t.frontier.toFixed(2)})` : ''}`, pills, true) +
    `<img class="chipimg" src="${t.img}" alt="1 m lidar hillshade chip, target ${t.rank}" data-zoom="${t.img}" loading="lazy"><p class="figcap">1 m bare-earth lidar hillshade chip (tap to enlarge). Source: elk-city-prospect maps/target_${String(t.rank).padStart(2, '0')}_lidar_chip.png.</p>` +
    `<div class="btns">${btn('pri', gmDir(t), 'Directions')}${btn('', gmView(t), 'View in Maps')}</div>` +
    `<div class="fact"><b>Why it scores high ${citeHTML('RPT')}</b>${esc(t.why)}</div>` +
    `<div class="sec">Score factors (weighted linear model)</div>${facs}<p class="mini">Weights are expert judgement, set before validation (report §6). Overall score ${t.score.toFixed(2)}; frontier variant (no F5) ${t.frontier.toFixed(2)}.</p>` +
    `<div class="sec">Terrain &amp; context</div><ul class="facts2"><li>Channel gradient ${fmt(t.grad, 2)} % · upstream area ${fmt(t.up, 1)} km² · median HAND ${fmt(t.hand, 1)} m</li><li>Nearest MRDS placer: <b>${esc(t.placer || '—')}</b>${t.placer_m != null ? ` (${fmt(t.placer_m)} m)` : ''} · nearest lode: <b>${esc(t.lode || '—')}</b>${t.lode_m != null ? ` (${fmt(t.lode_m)} m)` : ''}</li><li>Nearest mapped fault ${t.fault_m != null ? fmt(t.fault_m) + ' m' : 'n/a'} · iron z ${fmt(t.iron_z, 1)} · clay z ${fmt(t.clay_z, 1)}</li></ul>` +
    `<div class="sec">What the lidar shows ${citeHTML('RPT')}</div><div class="fact q"><span>${esc(t.lidar)}</span></div>` +
    `<div class="sec">Land &amp; claims (verify)</div><div class="fact"><b>Surface management at point</b>${esc(t.land)}${t.sma_share ? `<br><span class="mini">Share of reach polygon: ${shares(t.sma_share)}</span>` : ''}${t.claim_names ? `<br><span class="mini">Example claim names within 250 m: ${esc(t.claim_names)}…</span>` : ''}</div>` +
    `<div class="warn"><b>Caveat.</b> ${esc(t.caveat)} ${fr ? 'Frontier targets are analogue reaches with no MRDS placer within 1 km and are the least validated. ' : ''}Most high scores are historic workings: the realistic play is brownfield benches and paleochannels, not virgin ground. Suction dredging is closed on all tributaries and on the South Fork below Harpster Bridge.</div>` +
    `<p class="src">Source: elk-city-prospect report.md §7–8 · targets_points.geojson · BLM SMA/MLRS overlay. Coordinates ${t.lat.toFixed(5)}, ${t.lon.toFixed(5)}.</p>`;
}
function locHTML(s) {
  const km = (m) => (m >= 1000 ? (m / 1000).toFixed(1) + ' km' : Math.round(m) + ' m');
  let h = '';
  if (s.dist) h += `<div class="fact"><b>District record</b>This MRDS record describes a whole mining district, not a mine, so it is shown on the district marker instead of as a mine pin. ${s.moved_m ? `The USGS point for it was ${km(s.moved_m)} away (a nominal district centre).` : ''}</div>`;
  else if (s.loc) h += `<div class="fact"><b>${s.approx ? 'Location not resolved' : 'Located by'}</b>${esc(s.loc)}</div>` + (s.locwhy ? `<div class="fact"><b>Why here</b>${esc(s.locwhy)}${s.locelev ? ' Elevation check: ' + esc(s.locelev) + '.' : ''}</div>` : '');
  if (s.lowprec) h += `<div class="warn"><b>Low-precision record.</b> ${esc(s.lowprec)}</div>`;
  if (s.orig && s.moved_m >= 30 && !s.dist) h += `<p class="mini">Moved ${km(s.moved_m)} from the USGS MRDS coordinates (${s.orig[1].toFixed(5)}, ${s.orig[0].toFixed(5)}).${s.conf && s.conf.length ? ' What was wrong: ' + esc(s.conf.join(' ')) : ''}</p>`;
  else if (s.conf && s.conf.length && !s.dist) h += `<p class="mini">Checked: ${esc(s.conf.join(' '))}</p>`;
  return h;
}
function renderSite(it) {
  const s = it.s, lc = landCls(s.land);
  const rows = [['Commodities', s.cm], ['Deposit type', s.t], ['Model', s.mt], ['Status', s.st], ['Size', s.size], ['District', s.di], ['Host rock', s.host], ['Relative location', s.rel], ['Production (MRDS)', s.prod], ['Land (BLM SMA at point)', `${LAND_TXT[lc]}${s.wild ? ' · inside ' + s.wild : ''}`], ['Mapped claim polygons within 250 m', s.claims250 != null ? s.claims250 : '']].filter((r) => r[1] !== '' && r[1] != null);
  return head(esc(s.name), `USGS MRDS record ${esc(s.id)}${s.st ? ' · ' + esc(s.st) : ''}`, [s.t === 'Placer' ? '<span class="badge b-PLACER">Placer</span>' : s.t === 'Lode' ? '<span class="badge b-LODE">Lode</span>' : '<span class="badge b-Other">' + esc(s.t) + '</span>', landBadge(s.land), s.dist ? '<span class="badge b-INFO">District record</span>' : '', s.approx ? '<span class="badge b-Other">Approx. location</span>' : '', s.lowprec ? '<span class="badge b-Other">Low precision</span>' : '', s.wild ? '<span class="badge b-Other">Wilderness</span>' : ''], true) +
    `<div class="btns">${btn('pri', gmDir(it), 'Directions')}${btn('', s.url, 'MRDS record')}${s.locurl ? btn('', s.locurl, 'DEQ report') : ''}</div>` +
    `<div class="facts">${rows.map(([k, v]) => `<div class="fact"><b>${k}</b>${esc(v)}</div>`).join('')}</div>` +
    (s.note ? `<div class="fact q"><b>Historical note ${citeHTML(s.nsrc)}</b><span>${esc(s.note)}</span></div>` : '') +
    locHTML(s) +
    (s.same ? `<p class="mini">Other MRDS records plotted at exactly this point: ${esc(s.same.join(', '))}.</p>` : '') +
    `<div class="warn">MRDS point locations are approximate and often only to the nearest section or creek. ${s.t === 'Not typed' || s.t === 'Unspecified' ? 'This record has no deposit type in the source CSV. ' : ''}Land status is generalized and "Private / unknown" is not confirmed private ownership — check title and claims before going.</div>` +
    `<p class="src">Source: USGS MRDS via elk-city-geology/gold_occurrences.csv${s.inaoi ? '' : ' (outside the placer-study AOI)'}${s.imp ? ' · import id ' + esc(s.imp) : ''}.</p>`;
}
function renderOther(it) {
  const s = it.s;
  return head(esc(s.name), 'Non-gold MRDS record', ['<span class="badge b-Other">Non-gold</span>', landBadge(s.land), s.approx ? '<span class="badge b-Other">Approx. location</span>' : '', s.lowprec ? '<span class="badge b-Other">Low precision</span>' : ''], true) + `<div class="facts"><div class="fact"><b>Commodity code</b>${esc(s.cm)}</div><div class="fact"><b>Status</b>${esc(s.st)}</div></div><div class="btns">${btn('pri', gmDir(it), 'Directions')}${btn('', s.url, 'MRDS record')}</div>${locHTML(s)}<p class="src">Source: elk-city-geology/mineral_deposits.csv (MRDS records without gold as a listed commodity).</p>`;
}
function renderLead(it) {
  const l = it.l;
  return head(esc(l.name), `${esc(l.src)}`, ['<span class="badge b-CLAIMED">Lead, unverified</span>', landBadge(l.land), l.approx ? '<span class="badge b-Other">Approx. location</span>' : '', l.wild ? '<span class="badge b-Other">Wilderness</span>' : ''], true) +
    `<div class="fact q"><b>What the old report says ${citeHTML(l.cite)}</b><span>${esc(l.body)}</span></div><div class="btns">${btn('pri', gmDir(it), 'Directions')}${btn('', gmView(it), 'View in Maps')}</div>` +
    (l.anchor ? `<div class="fact"><b>Where the marker is${l.line ? ' (dashed line = the reach)' : ''}</b>${esc(l.anchor)}</div>` : '') +
    `<div class="warn">A lead is a pointer from a historical text, not a verified occurrence. ${l.approx ? 'The point is approximate (placed from the text description). ' : ''}Check land status, claims and access.</div>`;
}
function renderDistrict(it) {
  const d = it.d;
  const rel = C.targets.filter((t) => d.id === 'elk-city' ? t.lon > -115.50 && t.lat > 45.78 : d.id === 'crooked-orogrande' ? t.lon < -115.50 && t.lat > 45.69 : d.id === 'american-river' ? t.lon > -115.50 && t.lat < 45.82 && t.lat > 45.74 : d.id === 'red-river' ? t.lon > -115.40 && t.lat < 45.78 : false);
  return head(esc(d.name), `Approximate marker: ${esc(d.anchor)}`, ['<span class="badge b-INFO">District history</span>'], true) +
    `<ul class="facts2">${d.facts.map(([t, c]) => `<li>${esc(t)}${citeHTML(c)}</li>`).join('')}</ul>` +
    (d.mrds && d.mrds.length ? `<div class="sec">District-level USGS MRDS records</div><div class="chips">${d.mrds.map((m) => `<button class="chip" data-sel="${C.sites.some((x) => x.id === m.id) ? 's' : 'o'}${esc(m.id)}">${esc(m.name)} · ${esc(m.id)}${m.cm ? ' · ' + esc(m.cm) : ''}</button>`).join('')}</div>` : '') +
    (rel.length ? `<div class="sec">Placer-study targets nearby (by position)</div><div class="chips">${rel.map((t) => `<button class="chip" data-sel="t${t.rank}">#${t.rank} ${esc(t.drainage.split(',')[0])}</button>`).join('')}</div>` : '') +
    `<div class="sec">Sources</div><div class="legend">${d.cites.map((k) => { const s = C.src[k] || [k, '']; return `<div>${citeHTML(k)} ${s[1] ? `<a href="${esc(s[1])}" target="_blank" rel="noopener">${esc(s[0])}</a>` : esc(s[0])}</div>`; }).join('')}</div>` +
    `<div class="warn">History is compiled only from the project's source files (Prof. Paper 610, Idaho Mining History 9, Circular 9, IC-7023, Bulletin 19, summary.md). Marker position is approximate; district boundaries are not mapped here.</div>`;
}
function renderFeat(it) {
  const f = it.f;
  return head(esc(f.title), esc(f.sub), f.pills, true) + `<div class="facts">${f.facts.map(([k, v]) => `<div class="fact"><b>${k}</b>${esc(v)}</div>`).join('')}</div>` + (f.warn || []).map((w) => `<div class="warn">${esc(w)}</div>`).join('') + `<p class="src">${esc(f.src)}</p>`;
}
function renderGeneric(g) {
  return head(esc(g.title), esc(g.sub || ''), g.pills || [], true) + `<div class="facts">${(g.rows || []).filter((r) => r[1] !== '' && r[1] != null).map(([k, v]) => `<div class="fact"><b>${k}</b>${esc(v)}</div>`).join('')}</div>` + (g.warn ? `<div class="warn">${esc(g.warn)}</div>` : '') + (g.src ? `<p class="src">${esc(g.src)}</p>` : '');
}

/* ---------- lists / tabs ---------- */
function rowHTML(it, extra) {
  const lc = it.kind === 'target' ? landCls(it.t.sma) : it.kind === 'site' ? landCls(it.s.land) : it.kind === 'lead' ? landCls(it.l.land) : 'Other';
  const num = it.kind === 'target' ? it.t.rank : it.kind === 'district' ? 'H' : it.kind === 'lead' ? '★' : it.kind === 'feat' ? 'S' : '•';
  return `<button class="row${it.kind === 'target' && it.t.rank === 1 ? ' hero' : ''}" data-sel="${esc(it.key)}"><span class="num n-${lc}" ${it.kind === 'district' ? 'style="background:var(--vio)"' : it.kind === 'lead' ? 'style="background:#ff8a3d"' : ''}>${num}</span><span class="m"><div class="nm">${esc(it.name)}</div><div class="d">${esc(it.sub || '')}</div></span><span class="r"><span class="badge b-INFO">${it.tag}</span><span class="dist">${distTxt(it)}</span></span></button>`;
}
function renderTargets() {
  const T = items.filter((i) => i.kind === 'target'), L = items.filter((i) => i.kind === 'lead'), S = items.filter((i) => i.kind === 'feat');
  return `<div class="hd"><div class="t"><h2>Ranked targets &amp; leads</h2><div class="sub">Desk screening — most high scores are historic workings</div></div><button class="close" data-close aria-label="Close">✕</button></div>` +
    `<div class="warn">Screening only. No grade or volume data exist for any target. Colour = surface manager at the point (green USFS, amber BLM, blue State, red private/unknown). Dashed ring = frontier analogue.</div>` +
    `<div class="sec">Full-model ranks 1–10</div>${T.slice(0, 10).map(rowHTML).join('')}<div class="sec">Frontier analogues 11–15 (no placer within 1 km; least validated)</div>${T.slice(10).map(rowHTML).join('')}` +
    `<div class="sec">Overlooked leads in the old reports (${L.length})</div>${L.map(rowHTML).join('')}<div class="sec">South Fork small-dredge stretches (judgement)</div>${S.map(rowHTML).join('')}` +
    `<div class="sec">Search for mines</div><p class="mini">Use the search bar above to find any of the ${C.sites.length} MRDS gold sites by name, district or creek.</p>`;
}
function renderLayers() {
  let h = `<div class="hd"><div class="t"><h2>Layers</h2><div class="sub">Heavy layers load on first use</div></div><button class="close" data-close aria-label="Close">✕</button></div>`;
  h += `<div class="seg" id="seg">${Object.entries(BASES).map(([k, b]) => `<button data-b="${k}" class="${k === base ? 'on' : ''}">${b.name}</button>`).join('')}</div>`;
  h += `<p class="mini">Satellite is current Esri imagery, sharp to zoom 19 (one more overzoom step to 20). Clarity is an older Esri snapshot that is often crisper and may still show late snow in the high country. Hybrid adds place and road names.</p>`;
  for (const L of LAYERS) {
    if (L.grp) { h += `<div class="lay grp"><b>${esc(L.grp)}</b></div>`; continue; }
    h += `<label class="lay"><span class="sw" style="background:${L.color}"></span><span class="lt">${esc(L.label)}<small>${esc(L.note)}</small></span><span class="tg"><input type="checkbox" data-l="${L.id}" ${vis[L.id] ? 'checked' : ''}><i></i></span></label>`;
  }
  h += `<div class="sec">Legend</div><div class="legend"><div><span class="lsw" style="background:#3fb950"></span>Target marker fill = USFS · <span class="lsw" style="background:#e3a008"></span>BLM · <span class="lsw" style="background:#4da3ff"></span>State · <span class="lsw" style="background:#f26d6d"></span>Private / unknown</div><div><span class="lsw" style="background:#5aa9ff"></span>Terrace patches: floodplain (&lt;3 m HAND) · <span class="lsw" style="background:#6fdc8c"></span>low terrace/bench (3–15 m) · <span class="lsw" style="background:#d6a84e"></span>high bench (15–60 m)</div><div><span class="lsw" style="background:#2fe0ff"></span>Streams &lt; 1 % gradient · <span class="lsw" style="background:#4d8fd0"></span>1–3 % · <span class="lsw" style="background:#2f5b8c"></span>≥ 3 %</div></div>`;
  h += `<div class="sec">Study figures &amp; documents</div>` + C.studymaps.map(([src, cap]) => `<img class="chipimg" src="${src}" alt="${esc(cap)}" data-zoom="${src}" loading="lazy"><p class="figcap">${esc(cap)} (elk-city-prospect/maps)</p>`).join('') + ELK.docs.map((d) => `<button class="btn docbtn" data-doc="${d.key}">📄 ${esc(d.title)}</button>`).join('');
  return h;
}
function renderHistory() {
  return `<div class="hd"><div class="t"><h2>Districts &amp; history</h2><div class="sub">Facts only from the project's source files, each cited</div></div><button class="close" data-close aria-label="Close">✕</button></div>` +
    `<div class="fact q"><b>Overview ${citeHTML('SUM')}</b><span>${esc(C.hist_note)}</span></div>` + `<div class="sec">Districts (tap for sourced history)</div>` + items.filter((i) => i.kind === 'district').map(rowHTML).join('') +
    `<div class="sec">Sources</div><div class="legend">${Object.entries(C.src).map(([k, [n, u]]) => `<div>${citeHTML(k)} ${u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(n)}</a>` : esc(n)}</div>`).join('')}</div><button class="btn docbtn" data-doc="history">📄 Read the historical research summary</button>`;
}
function renderDoc() {
  const d = ELK.docs.find((x) => x.key === view.key);
  return `<div class="hd"><button class="back" data-back-doc aria-label="Back">←</button><div class="t"><h2>${esc(d.title)}</h2></div><button class="close" data-close aria-label="Close">✕</button></div><div class="prose">${marked.parse(d.md)}</div>`;
}
function renderRules() {
  const S = (k) => citeHTML(k);
  return `<div class="hd"><div class="t"><h2>Rules, caveats &amp; terms</h2><div class="sub">Read before you go anywhere</div></div><button class="close" data-close aria-label="Close">✕</button></div>` +
    `<div class="warn"><b>Honest summary.</b> This is a desktop screening of public data. It is not evidence that gold is present, recoverable or legally available ${S('RPT')}. Almost every high-scoring reach already shows lidar texture of historic dredging/hydraulic work, so the realistic opportunity is <b>brownfield</b> — benches, valley margins, paleochannels/high-level gravels and un-worked pockets — not virgin ground ${S('RPT')}. No grade, tonnage or production data exist for any target.</div>` +
    `<details class="dd" open><summary>Model skill &amp; limits</summary><div class="in"><ul class="facts2"><li>AUC against known MRDS placers: 0.67–0.69 without or leave-one-out on the known-placer factor; 0.77 with it, which is partly circular. The model is "better than chance but far from a sharp predictor" ${S('RPT')}.</li><li>The terrace factor (F4) has no skill against known placers (AUC 0.51) because dredged ground has lost its flat surfaces ${S('RPT')}.</li><li>Ranks 11–15 are frontier analogues with no MRDS placer within 1 km and are the least validated ${S('RPT')}. Tenmile and Buffalo Hump are mostly outside the study area ${S('RPT')}.</li></ul></div></details>` +
    `<details class="dd" open><summary>Idaho salmon-stream &amp; suction-dredge rules (South Fork Clearwater)</summary><div class="in"><ul class="facts2">` +
    `<li><b>Tributaries are not open to suction dredging.</b> The 2018 EPA/IDG370000 table lists only "SF Clearwater from Harpster Bridge to Red River" as open and all other portions and tributaries as closed entire year (Newsome, Leggett, Crooked, Red, American…) ${S('SF')}.</li>` +
    `<li><b>Below Harpster Bridge no discharge is allowed at any time.</b> Above it, discharge is July 15 – August 15 only, with at most 15 authorizations a year (DEQ fact sheet 2024) ${S('SF')}.</li>` +
    `<li>Three authorizations are needed before dredging: IPDES approval (DEQ), IDWR small-scale mining approval, and USFS/BLM approval (Plan of Operations) ${S('SF')}.</li>` +
    `<li>Equipment: nozzle ≤ 5 in, ≤ 15 HP, 3/32-in intake screen; max two sites at a time, 300 ft combined; channels restored by August 15 ${S('SF')}.</li>` +
    `<li>The South Fork is a State Recreational River (2004), which generally prohibits dredge and placer mining outside limited permitted activity ${S('SF')}.</li>` +
    `<li>Pans, rockers and non-powered sluices generally need no IDWR permit; a permit is needed above ¼ yd³/hr, more than ⅓ of stream width, or more than 5 people. A permit does not give access to private land or another person's claim ${S('SF')}.</li>` +
    `<li>Enforcement is real: Idaho Conservation League v. Poe produced a $150,000 civil penalty (affirmed by the Ninth Circuit, Nov 20, 2023); IDWR fines for altering a channel without a permit are $150–$500 per day ${S('SF')}.</li>` +
    `<li>The biological opinion governing USFS/BLM management "expires in 2026 and must be reevaluated"; the project found no published outcome. <b>Check whether the rules changed for 2027</b> ${S('SF')}.</li>` +
    `</ul><button class="btn docbtn" data-doc="southfork">📄 Full South Fork write-up (with source links)</button></div></details>` +
    `<details class="dd"><summary>Land status, private land &amp; claims</summary><div class="in"><ul class="facts2"><li>Land status uses the BLM Surface Management Agency layer (USFS / BLM / State / Private-or-unknown). It is generalized: "Private / unknown" means not federal or state in that layer, <b>not</b> confirmed private ownership. Verify with county records and the managing agency.</li><li>Claim polygons are BLM MLRS records geocoded to PLSS sections or quarter-sections. They are approximations, not surveyed claim lines, and some claims are missing ${S('SF')}. A site inside a polygon may be claimed by someone else.</li><li>An IDWR permit does not allow access to private lands or another person's claim. Check the MLRS system and the county before staking or digging ${S('SF')}.</li><li>${C.sites.filter((s) => s.wild).length} MRDS gold sites fall inside wilderness polygons (Frank Church–River of No Return or Gospel-Hump) in this app's land layer — check status and access with the Forest Service.</li></ul></div></details>` +
    `<details class="dd"><summary>Known gaps in this app</summary><div class="in"><ul class="facts2"><li>District markers are approximate and district boundaries are not mapped. "American River" is not a formal district in the source files.</li><li>${C.sites.filter((s) => s.t === 'Not typed').length} of the ${C.sites.length} gold sites have no deposit type in the source CSV.</li><li>The 2026 biological-opinion outcome, the final 2024 IDG370000 permit PDF and an IDFG wildlife-area page were not found by the research.</li><li>Basemap and shaded-relief tiles need an internet connection; all project data is bundled in the app.</li></ul></div></details>` +
    `<details class="dd"><summary>Terms &amp; disclaimer</summary><div class="in"><p class="mini">Information only, compiled from public sources, provided as-is with no warranty. Not legal, survey or mining advice. Respect private property, claims, Forest Service rules, fish and wildlife regulations. You are responsible for verifying the status and legality of any activity. Basemaps © Esri and contributors (World Imagery, Clarity, topo, dark canvas, labels); hillshade © Esri. Source data: USGS MRDS, BLM SMA and MLRS, IGS, USFS, Idaho DEQ/IDWR documents as cited.</p></div></details>` +
    `<div class="btns"><button class="btn" data-tab-go="history">District history</button><button class="btn" data-tab-go="layers">Layers</button></div>`;
}
function render() {
  const v = view;
  if (v.name === 'leads') { lastList = v; body.innerHTML = renderTargets(); }
  else if (v.name === 'layers') { lastList = v; body.innerHTML = renderLayers(); }
  else if (v.name === 'history') { lastList = v; body.innerHTML = renderHistory(); }
  else if (v.name === 'rules') { lastList = v; body.innerHTML = renderRules(); }
  else if (v.name === 'doc') body.innerHTML = renderDoc();
  else if (v.name === 'item') body.innerHTML = { target: renderTarget, site: renderSite, other: renderOther, lead: renderLead, district: renderDistrict, feat: renderFeat }[v.it.kind](v.it);
  else if (v.name === 'generic') body.innerHTML = renderGeneric(v.g);
  wireHead();
  const bd = body.querySelector('[data-back-doc]'); if (bd) bd.addEventListener('click', () => { const f = v.from; if (f && f.name) go(f); else go({ name: 'rules' }); });
  body.querySelectorAll('#seg [data-b]').forEach((b) => b.addEventListener('click', () => { setBase(b.dataset.b); body.querySelectorAll('#seg button').forEach((x) => x.classList.toggle('on', x === b)); }));
  body.querySelectorAll('input[data-l]').forEach((inp) => inp.addEventListener('change', () => toggleLayer(inp.dataset.l, inp.checked)));
}

/* ---------- selection ---------- */
let selItem = null;
function toast(msg) { const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 3500); }
function clearSel() {
  if (selItem && selItem.marker) selItem.marker.getElement().classList.remove('sel');
  selItem = null; if (map.getSource('sel')) map.getSource('sel').setData(NIL);
}
function padFor() { return wide() ? { top: 80, bottom: 90, left: 440, right: 40 } : { top: 80, bottom: Math.round(innerHeight * 0.52) + 70, left: 30, right: 30 }; }
function select(it) {
  clearSel(); selItem = it;
  if (it.marker) it.marker.getElement().classList.add('sel');
  else if (map.getSource('sel')) map.getSource('sel').setData({ type: 'Feature', geometry: { type: 'Point', coordinates: [it.lon, it.lat] }, properties: {} });
  go({ name: 'item', it }, 'half');
  if (it.bounds) map.fitBounds(it.bounds, { padding: padFor(), maxZoom: 13.5, duration: 700 });
  else map.easeTo({ center: [it.lon, it.lat], zoom: Math.max(map.getZoom(), it.kind === 'target' ? 13 : 12.5), padding: padFor(), duration: 700 });
  document.querySelectorAll('#nav button').forEach((b) => b.classList.remove('on'));
}
function showGeneric(g) { clearSel(); go({ name: 'generic', g }, 'half'); document.querySelectorAll('#nav button').forEach((b) => b.classList.remove('on')); }
const propRows = (p, keys) => keys.map(([k, lbl, f]) => [lbl, p[k] != null && p[k] !== '' ? (f ? f(p[k]) : p[k]) : '']);

/* ---------- map clicks on vector layers ---------- */
function bindClicks() {
  const hit = (ids, cb) => ids.forEach((id) => {
    map.on('click', id, (e) => { if (e.defaultPrevented) return; if (e._done) return; e._done = true; const f = e.features[0]; if (f) cb(f, e); });
    map.on('mouseenter', id, () => (map.getCanvas().style.cursor = 'pointer'));
    map.on('mouseleave', id, () => (map.getCanvas().style.cursor = ''));
  });
  const byKey = (k) => items.find((i) => i.key === k);
  const claimHit = (f) => { const p = f.properties; showGeneric({ title: p.name || 'Mining claim', sub: `${p.type || ''} · ${p.status || ''}`, pills: ['<span class="badge b-PRIVATE">Claim polygon (approx.)</span>'], rows: [['Case serial', p.cse], ['Sections', p.trs], ['Acres', p.acres]], warn: 'BLM MLRS record geocoded to PLSS sections: an approximation, not a surveyed claim boundary. Verify in MLRS and with the claimant.', src: 'Source: BLM MLRS Active Mining Claims public service (as fetched by the project).' }); };
  hit(['sites-pt'], (f) => { const it = byKey('s' + f.properties.id); if (it) select(it); });
  hit(['others-pt'], (f) => { const it = byKey('o' + f.properties.id); if (it) select(it); });
  hit(['sites-cl'], (f) => { map.getSource('sites').getClusterExpansionZoom(f.properties.cluster_id).then((z) => map.easeTo({ center: f.geometry.coordinates, zoom: z + 0.5 })); });
  hit(['mouths'], (f) => showGeneric({ title: f.properties.n, sub: 'Tributary mouth (approximate, from NHD)', pills: ['<span class="badge b-PRIVATE">Closed to dredging</span>'], rows: [['Rule', 'Tributaries are closed to suction dredging (IDG370000 table and DEQ 2023 summary).']], warn: 'Position approximate. Dredging 300 ft downstream of any perennial tributary is also a permit condition on the open reach.', src: 'Source: south_fork.md §0, §1.3; mouth points from the project map script (NHD).' }));
  hit(['delin'], (f) => showGeneric({ title: `2024 USFS-delineated reach #${f.properties.n}`, sub: 'South Fork Clearwater dredge reach (operator omitted)', pills: ['<span class="badge b-OPEN">Delineated 2024</span>'], rows: [['What it is', '100–150 ft dredge reach delineated by the Forest Service with the miner and IDWR in mid-July 2024.']], warn: 'Historic delineation, not a current claim or entitlement. 2024 had 8 active operators out of 9 delineated reaches.', src: 'Source: south_fork.md §1.5 (FS 2024 report).' }));
  hit(['lead-reach'], (f) => { const it = byKey(f.properties.id); if (it) select(it); });
  hit(['stretch'], (f) => { const it = byKey('st' + f.properties.rank); if (it) select(it); });
  hit(['sf-open'], (f) => showGeneric({ title: f.properties.title, pills: ['<span class="badge b-OPEN">Open (permitted)</span>'], rows: [['Rule', f.properties.body]], warn: 'Check the current IDWR supplement and DEQ permit before relying on this.', src: 'Source: south_fork.md §1.' }));
  hit(['sf-closed'], (f) => showGeneric({ title: f.properties.title, pills: ['<span class="badge b-PRIVATE">Closed</span>'], rows: [['Rule', f.properties.body]], src: 'Source: south_fork.md §1.3.' }));
  hit(['faults'], (f) => { const p = f.properties; showGeneric({ title: p.name || 'Mapped fault', sub: p.ft, pills: ['<span class="badge b-INFO">Fault</span>'], rows: [['Confidence', p.conf], ['Length', fmt(p.km, 1) + ' km'], ['Source', p.src]], src: 'Source: Idaho Geological Survey map database as included in the elk-city-prospect layers.' }); });
  hit(['lineaments'], (f) => { const p = f.properties; showGeneric({ title: 'DEM lineament', pills: ['<span class="badge b-INFO">Not scored</span>'], rows: [['Kind', p.kind], ['Azimuth', p.az + '°'], ['Length', fmt(p.km, 1) + ' km']], warn: 'Lineaments did not discriminate gold sites from random points (AUC 0.42–0.54), so they are mapped but not scored.', src: 'Source: elk-city-prospect report.md §4.' }); });
  hit(['tpoly-fill'], (f) => { const it = byKey('t' + f.properties.rank); if (it) select(it); });
  hit(['terr-fill'], (f) => { const p = f.properties; showGeneric({ title: `Flat valley surface #${p.id}`, sub: p.cl, pills: ['<span class="badge b-INFO">Lidar terrace/bench</span>'], rows: [['Area', fmt(p.ha, 1) + ' ha'], ['Median height above drainage (HAND)', fmt(p.hand, 1) + ' m']], warn: 'Computed from 1 m lidar: slope < 8°, ≥ 30 m wide, ≥ 1 ha. Flat does not mean gold-bearing, and many floodplain surfaces are historic tailings.', src: 'Source: elk-city-prospect layers/terrace_bench_patches_ge1ha.geojson.' }); });
  hit(['mlrs-fill'], claimHit); hit(['sfclaims-fill'], claimHit);
  hit(['alt'], () => showGeneric({ title: 'Sentinel-2 iron/clay anomaly', pills: ['<span class="badge b-INFO">Remote sensing</span>'], rows: [['What it is', 'Pixels with high iron-oxide (B4/B2) or clay (B11/B12) ratio z-scores on exposed ground, Jul–Sep 2026 median composite.']], warn: 'Sparse and forest-masked. Colour anomalies also arise from bare soil, roads and old mine dumps.', src: 'Source: elk-city-prospect report.md §3.' }));
  hit(['sma-fill'], (f) => { const c = f.properties; showGeneric({ title: 'Surface management: ' + (c.label || c.code), pills: [landBadge(c.code === 'ST' ? 'State' : c.code === 'PVT' ? 'Private' : c.code)], rows: [['Layer', 'BLM Surface Management Agency (generalized)']], warn: '"Private / unknown" is not confirmed private ownership. Verify with county records and the managing agency.', src: 'Source: BLM SMA statewide Idaho layer, clipped to the study area.' }); });
  hit(['wild-fill'], (f) => showGeneric({ title: f.properties.name, pills: ['<span class="badge b-USFS">Wilderness</span>'], rows: [], warn: 'Check status and access rules with the Forest Service before planning any activity.', src: 'Source: USFS wilderness boundary polygons as bundled by the project.' }));
}

/* ---------- search ---------- */
const q = $('#q'), qclear = $('#qclear');
q.addEventListener('input', () => {
  const v = q.value.trim().toLowerCase(); qclear.hidden = !v;
  if (!v) { go({ name: 'leads' }); closeSheet(); return; }
  const hits = items.filter((i) => (i.name + ' ' + (i.sub || '') + ' ' + (i.s ? i.s.cm + ' ' + i.s.rel : '') + (i.t ? ' ' + i.t.drainage : '')).toLowerCase().includes(v)).slice(0, 60);
  body.innerHTML = `<div class="hd"><div class="t"><h2>${hits.length ? hits.length + ' match' + (hits.length > 1 ? 'es' : '') : 'No matches'}</h2><div class="sub">“${esc(v)}”</div></div><button class="close" data-close>✕</button></div>${hits.map(rowHTML).join('') || '<div class="empty">Nothing found. Try a creek, mine or district name.</div>'}`;
  wireHead(); view = { name: 'search' }; openSheet('half'); setTab('');
});
qclear.addEventListener('click', () => { q.value = ''; qclear.hidden = true; clearSel(); closeSheet(); });

/* ---------- locate / basemap fab ---------- */
let meMarker = null;
$('#btn-locate').addEventListener('click', () => {
  if (!navigator.geolocation) return toast('Location not available');
  navigator.geolocation.getCurrentPosition((p) => {
    me = { lat: p.coords.latitude, lon: p.coords.longitude };
    if (!meMarker) { const el = document.createElement('div'); el.className = 'me'; meMarker = new maplibregl.Marker({ element: el }).setLngLat([me.lon, me.lat]).addTo(map); } else meMarker.setLngLat([me.lon, me.lat]);
    $('#btn-locate').classList.add('on'); map.easeTo({ center: [me.lon, me.lat], zoom: Math.max(map.getZoom(), 11) });
    if (view.name === 'leads') render();
  }, () => toast('Could not get your location'), { enableHighAccuracy: true, timeout: 10000 });
});
$('#btn-base').addEventListener('click', () => { const ks = Object.keys(BASES); setBase(ks[(ks.indexOf(base) + 1) % ks.length]); if (view.name === 'layers') render(); });

/* ---------- init ---------- */
const P = new URLSearchParams(location.search);
function introGate() {
  const el = $('#intro');
  if (P.get('nointro') || P.get('shot') || localStorage.getItem('ecg-ack') === '1') return;
  el.hidden = false; $('#intro-ok').addEventListener('click', () => { localStorage.setItem('ecg-ack', '1'); el.hidden = true; });
}
map.on('error', (e) => { const m = (e && e.error && e.error.message) || ''; if (!/Failed to fetch|NetworkError|tile|AJAXError|Load failed|404|403|net::/i.test(m)) console.error('map error', m); else console.warn('map tile/network issue:', m); });
map.on('load', async () => {
  $('#base-name').textContent = BASES[base].name;
  for (const k of ['land', 'ras', 'poly', 'line', 'pt']) map.addLayer({ id: 'a-' + k, type: 'background', layout: { visibility: 'none' } });
  map.addSource('sel', { type: 'geojson', data: NIL });
  map.addLayer({ id: 'sel', type: 'circle', source: 'sel', paint: { 'circle-radius': 12, 'circle-color': 'rgba(255,255,255,0.05)', 'circle-stroke-width': 3, 'circle-stroke-color': '#fff' } });
  buildItems();
  // order: always add in registry order so z-order anchors apply
  for (const L of LAYERS) if (L.id && !L.dom && (vis[L.id] || P.get('on'))) { /* added below */ }
  const wantOn = (P.get('on') || '').split(',').filter(Boolean);
  const off = (P.get('off') || '').split(',').filter(Boolean);
  for (const id of wantOn) if (BYID[id]) vis[id] = true;
  for (const id of off) if (BYID[id]) vis[id] = false;
  for (const L of LAYERS) if (L.id && !L.dom) { if (vis[L.id] || L.eager) { await ensure(L.id); } }
  // non-default layers that have cheap local data are added lazily when toggled
  bindClicks();
  document.querySelectorAll('#nav button').forEach((b) => b.classList.toggle('on', b.dataset.tab === 'map'));
  introGate();
  applyShot();
  window.ECG_READY = true;
});
function applyShot() {
  const s = P.get('shot'), n = +P.get('n') || 1;
  if (!s) return;
  if (s === 'target') select(items.find((i) => i.key === 't' + n));
  else if (s === 'layers') { setTab('layers'); go({ name: 'layers' }); }
  else if (s === 'leads') { setTab('leads'); go({ name: 'leads' }); }
  else if (s === 'history') { setTab('history'); go({ name: 'history' }); }
  else if (s === 'district') select(items.find((i) => i.kind === 'district' && (i.key === P.get('id') || !P.get('id'))));
  else if (s === 'rules') { setTab('rules'); go({ name: 'rules' }); }
  if (P.get('full')) sheet.classList.add('full');
}
window.ECG = { map, LAYERS, vis, ensure, toggleLayer, items, select, ADDERS, added, setBase, BASES };
})();
