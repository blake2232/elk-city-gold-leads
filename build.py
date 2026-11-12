#!/usr/bin/env python3
"""Rebuild every bundled data file of Elk City Gold Leads from the real research folders on disk.

Run with a Python that has shapely, rasterio, pyproj, numpy, Pillow, e.g.
    /workspace/elk_city_app_build_venv/bin/python build.py
Inputs (read only):
    /workspace/elk-city-prospect   placer prospectivity study (report.md, targets.csv, layers/, maps/, raw/)
    /workspace/elk_city_gold       MRDS gold CSV, history texts, south_fork.md, summary.md, south_fork_src/
    /workspace/elk-city-geology    gold_occurrences.csv, mineral_deposits.csv, report.md
Nothing is invented: every number below is copied or computed from those files.
"""
import csv, json, os, re, math, html
import numpy as np
from PIL import Image
from shapely.geometry import shape, mapping, Point, box, LineString, MultiLineString
from shapely.ops import unary_union
from shapely.strtree import STRtree
import rasterio
from rasterio.warp import reproject, Resampling, calculate_default_transform
from pyproj import Transformer

P = '/workspace/elk-city-prospect'
G = '/workspace/elk_city_gold'
GEO = '/workspace/elk-city-geology'
A = os.path.dirname(os.path.abspath(__file__))
os.makedirs(A + '/data', exist_ok=True); os.makedirs(A + '/img', exist_ok=True)

# map extent kept in the bundle (AOI + South Fork corridor + Buffalo Hump/Dixie/Tenmile/Newsome)
EXT = box(-116.12, 45.45, -115.10, 46.10)
AOI = box(-115.575, 45.680, -115.233, 45.919)   # study area stated in report.md section 1

def rnd(o, n=5):
    if isinstance(o, float): return round(o, n)
    if isinstance(o, (list, tuple)): return [rnd(x, n) for x in o]
    if isinstance(o, dict): return {k: rnd(v, n) for k, v in o.items()}
    return o

def write_js(name, var, obj):
    s = 'window.ELK=window.ELK||{};ELK.%s=%s;' % (var, json.dumps(obj, separators=(',', ':'), ensure_ascii=False))
    open(f'{A}/data/{name}.js', 'w').write(s)
    print(f'{name}.js {len(s)/1024:.0f} KB')

def geom_out(g, tol=0, nd=5):
    if tol: g = g.simplify(tol, preserve_topology=True)
    m = mapping(g)
    m['coordinates'] = rnd(json.loads(json.dumps(m['coordinates'])), nd)
    return m

def fc(feats): return {'type': 'FeatureCollection', 'features': feats}
def feat(g, **p): return {'type': 'Feature', 'geometry': g, 'properties': p}

# ------------------------------------------------------------------ land status helpers (real data on disk)
print('loading SMA / wilderness / NF / claims ...')
sma = json.load(open(P + '/raw/sma.geojson'))
SMA_LABEL = {'BLM': 'BLM', 'USFS': 'USFS', 'ST': 'State (Idaho)', 'PVT': 'Private / unknown'}
sma_geoms, sma_codes = [], []
for f in sma['features']:
    g = shape(f['geometry']).intersection(EXT)
    if g.is_empty: continue
    sma_geoms.append(g); sma_codes.append(f['properties']['ADMIN_AGENCY_CODE'])
sma_tree = STRtree(sma_geoms)
def sma_at(lon, lat):
    p = Point(lon, lat)
    for i in sma_tree.query(p, predicate='intersects'):
        return sma_codes[int(i)]
    return None
wild = json.load(open(P + '/raw/usfs_wilderness.geojson'))
wild_g = [(f['properties']['wildernessname'], shape(f['geometry'])) for f in wild['features']]
def wilderness_at(lon, lat):
    p = Point(lon, lat)
    for n, g in wild_g:
        if g.contains(p): return n
    return None
claims = json.load(open(P + '/raw/mlrs_active_claims.geojson'))
claim_geoms = [shape(f['geometry']) for f in claims['features']]
claim_tree = STRtree(claim_geoms)
to_utm = Transformer.from_crs(4326, 26911, always_xy=True)
from_utm = Transformer.from_crs(26911, 4326, always_xy=True)
from shapely.ops import transform as shp_transform, linemerge, substring
def claims_near(lon, lat, r=250):
    # true r-metre circle: buffer in UTM 11N, then back to lon/lat (claims are lon/lat polygons)
    x, y = to_utm.transform(lon, lat)
    p = shp_transform(from_utm.transform, Point(x, y).buffer(r, 32))
    return sum(1 for i in claim_tree.query(p, predicate='intersects'))

# ------------------------------------------------------------------ location references (independent of the research folders)
# tools/fetch_refs.py caches USGS GNIS names and BLM PLSS sections; MRDS WGS84 coordinates come from mrds_bbox.xml.
# Every hand-placed marker (leads, districts) is now anchored to one of these by name/ID instead of typed coordinates.
import xml.etree.ElementTree as ET
GNIS = json.load(open(A + '/tools/ref/gnis_elk.json'))
def gnis(name, cls):
    hits = [g for g in GNIS if g['name'] == name and g['cls'] == cls and EXT.contains(Point(g['lon'], g['lat']))]
    assert len(hits) == 1, f'GNIS {name!r}/{cls}: {len(hits)} matches in extent'
    g = hits[0]
    return dict(lat=g['lat'], lon=g['lon'], ref=f"USGS GNIS {g['cls'].lower()} \"{g['name']}\" (feature {g['id']})")
MRDS_XML = {}
for rec in ET.parse(G + '/mrds_bbox.xml').getroot().iter('record'):
    gc = rec.find('.//geo_coordinates')
    MRDS_XML[rec.get('dep_id')] = dict(name=rec.get('site_name'), lon=float(rec.get('x')), lat=float(rec.get('y')),
                                       rel=(gc.get('rel_pos') if gc is not None else '') or '',
                                       prec=int(gc.get('loc_prec') or 0) if gc is not None else 0,
                                       elev=gc.get('elev') if gc is not None else None,
                                       imp=[re.sub(r'^([A-Z]+)_*(\d+)$', lambda m: m.group(1) + m.group(2).zfill(4), o.get('rec_id')) for o in rec.iter('other_dbs') if o.get('code') == 'IMP'],
                                       plss=[dict(e.attrib) for e in rec.iter('plss_coordinates')])
def mrds(dep_id):
    m = MRDS_XML[str(dep_id)]
    return dict(lat=m['lat'], lon=m['lon'], ref=f"USGS MRDS {dep_id} \"{m['name']}\" (WGS84)")
# surveyed sections (SN) and protraction blocks (PB) that carry a section number 1-36; PB blocks numbered 37+ are not sections
from shapely.validation import make_valid
PLSS = {}
for f in json.load(open(A + '/tools/ref/plss_sections.geojson'))['features']:
    if not f['properties']['sec'].isdigit() or int(f['properties']['sec']) > 36: continue
    k = (f['properties']['plss'], f['properties']['sec']); g = make_valid(shape(f['geometry']))
    PLSS[k] = unary_union([PLSS[k], g]) if k in PLSS else g
def plss_keys(p):
    mt = re.match(r'\s*0*(\d+)\s*([NS])', (p.get('township') or '').upper()); mr = re.match(r'\s*0*(\d+)\s*([EW])', (p.get('range') or '').upper())
    if not mt or not mr or p.get('meridian', 'Boise') != 'Boise': return []
    base = 'ID08%03d0%s%03d0%s0' % (int(mt.group(1)), mt.group(2), int(mr.group(1)), mr.group(2))
    return [(base, '%02d' % int(x), f"T{int(mt.group(1))}{mt.group(2)} R{int(mr.group(1))}{mr.group(2)} sec. {int(x)}") for x in re.findall(r'\d+', p.get('section') or '')]
def utm_geom(g): return shp_transform(to_utm.transform, g)
def plss_check(dep_id, lon, lat):
    """distance (m) from the MRDS point to the nearest PLSS section named in its own record; None if not testable"""
    best = None; pu = Point(*to_utm.transform(lon, lat))
    for p in MRDS_XML.get(str(dep_id), {}).get('plss', []):
        for b, sec, lab in plss_keys(p):
            g = PLSS.get((b, sec))
            if g is None: continue
            d = 0.0 if g.contains(Point(lon, lat)) else utm_geom(g).distance(pu)
            if best is None or d < best[0]: best = (d, lab)
    return best
TOWNS = {g['name'].upper(): g for g in GNIS if g['cls'] == 'Populated Place' and EXT.contains(Point(g['lon'], g['lat']))}
TOWNS['OROGRANDE'] = TOWNS['OROGRANDE']; TOWNS['ORGRANDE'] = TOWNS['OROGRANDE']
BEAR = {'N': 0, 'NNE': 22.5, 'NE': 45, 'ENE': 67.5, 'E': 90, 'ESE': 112.5, 'SE': 135, 'SSE': 157.5, 'S': 180, 'SSW': 202.5, 'SW': 225, 'WSW': 247.5, 'W': 270, 'WNW': 292.5, 'NW': 315, 'NNW': 337.5}
REL_RX = re.compile(r'(?:ABOUT |APPROX\.? )?(\d*\.?\d+)\s*(?:OR \d*\.?\d+ )?MI(?:LES?)?\.?\s+(N|S|E|W|NE|NW|SE|SW|NNE|NNW|SSE|SSW|ENE|ESE|WNW|WSW)\.?\s+(?:BY ROAD )?(?:OF|FROM)\s+(?:THE )?(?:TOWN OF )?([A-Z][A-Z .]+?)\s*(?:\(TOWN\))?(?:[,;(]|$| AND| ON| IN| AT)')
def rel_check(rel, lon, lat):
    """compare the MRDS point with its own 'N mi DIR of TOWN' text (towns from GNIS); returns (km_off, text) or None"""
    m = REL_RX.search((rel or '').upper())
    if not m or 'BY ROAD' in m.group(0): return None
    t = TOWNS.get(m.group(3).strip())
    if not t: return None
    km = float(m.group(1)) * 1.609344; th = math.radians(BEAR[m.group(2)])
    x0, y0 = to_utm.transform(t['lon'], t['lat']); x, y = to_utm.transform(lon, lat)
    ex, ey = x0 + 1000 * km * math.sin(th), y0 + 1000 * km * math.cos(th)
    off = math.hypot(x - ex, y - ey) / 1000
    return (off, km) if off > max(1.5, 0.5 * km) else None

# ------------------------------------------------------------------ images
print('images ...')
for r in range(1, 16):
    im = Image.open(f'{P}/maps/target_{r:02d}_lidar_chip.png').convert('RGB')
    im.save(f'{A}/img/target_{r:02d}_lidar.jpg', quality=82, optimize=True)
STUDY_MAPS = [('01_prospectivity_overview', 'Prospectivity overview (score heat-map, targets, MRDS sites, faults, streams)'),
              ('02_elk_city_core_zoom', 'Elk City core zoom'),
              ('03_orogrande_crooked_river_zoom', 'Orogrande / Crooked River zoom'),
              ('08_land_status', 'Land status (BLM SMA, wilderness, claims)'),
              ('07_faults_lineaments', 'Faults and DEM lineaments'),
              ('11_model_validation_auc', 'Model validation (AUC vs known MRDS sites)')]
for n, _ in STUDY_MAPS:
    im = Image.open(f'{P}/maps/{n}.png').convert('RGB'); im.thumbnail((1400, 1400))
    im.save(f'{A}/img/study_{n}.jpg', quality=80, optimize=True)

# ------------------------------------------------------------------ targets
print('targets ...')
rows = list(csv.DictReader(open(P + '/targets.csv')))
tpoly = {f['properties']['rank']: f for f in json.load(open(P + '/layers/targets_polygons.geojson'))['features']}
def num(v, f=float):
    try: return f(v)
    except Exception: return None
targets = []
for r in rows:
    rk = int(r['rank']); lat, lon = float(r['lat']), float(r['lon'])
    try: share = json.loads(r['surface_mgmt_share'])
    except Exception: share = {}
    try: cp = json.loads(r['claim_products'])
    except Exception: cp = {}
    targets.append(dict(
        rank=rk, sel=r['selection'], gtype=r['ground_type'], lat=lat, lon=lon, elev=num(r['elev_m']), drainage=r['drainage'], landform=r['landform'],
        ha=num(r['area_ha']), score=num(r['score_full']), frontier=num(r['score_frontier']),
        F=[num(r[f'F{i}']) for i in range(1, 8)], grad=num(r['gradient_pct']), up=num(r['upstream_km2']), hand=num(r['HAND_m']),
        placer=r['nearest_known_placer'], placer_m=num(r['dist_known_placer_m']), n_placer1k=num(r['n_placer_sites_within_1km'], int), n_mrds1k=num(r['n_mrds_sites_within_1km'], int),
        lode=r['nearest_lode'], lode_m=num(r['dist_lode_m']), fault_m=num(r['dist_mapped_fault_m']), faults500=num(r['faults_within_500m'], int),
        iron_z=num(r['s2_max_iron_z_500m']), clay_z=num(r['s2_max_clay_z_500m']), s2px=num(r['s2_exposed_pixels_500m'], int),
        sma=r['surface_mgmt_at_point'], sma_share=share, wild=(r['inside_wilderness'] == 'True'), wild_km=num(r['dist_to_wilderness_km']),
        claims250=num(r['active_mlrs_claims_within_250m'], int), claim_types=cp, claim_names=r['claim_names_sample'],
        land=r['land_status'], lidar=r['lidar_note'], why=r['why_scores_high'], caveat=r['caveat'], img=f'img/target_{rk:02d}_lidar.jpg'))
targets.sort(key=lambda t: t['rank'])
tpolys = fc([feat(geom_out(shape(tpoly[t['rank']]['geometry']), 0.00004, 5), rank=t['rank'], frontier=t['sel'] != 'full-model') for t in targets])
assert len(targets) == 15

# ------------------------------------------------------------------ MRDS sites (merge geology pull + mrds_gold bbox pull + non-gold)
print('sites ...')
occ = list(csv.DictReader(open(GEO + '/gold_occurrences.csv')))
mg = list(csv.DictReader(open(G + '/mrds_gold.csv')))
mind = list(csv.DictReader(open(GEO + '/mineral_deposits.csv')))
sites = {}
for r in occ:
    i = str(int(float(r['mrds_dep_id'])))
    sites[i] = dict(id=i, name=r['name'], lat=float(r['lat']), lon=float(r['lon']), t=r['deposit_type'] or 'Unspecified', mt=r['mrds_dep_tp'], cm=r['commodities'], host=r['host_rock'],
                    st=r['dev_status'], size=r['deposit_size'], di=r['district'].strip(), rel=r['rel_position'], prod=r['production_recorded'], imp=r['igs_imp_id'], url=r['source_url'], src='geology')
for r in mg:
    i = str(int(r['id']))
    if i in sites:
        continue
    sites[i] = dict(id=i, name=html.unescape(r['name']), lat=float(r['lat']), lon=float(r['lon']), t='Not typed', mt='', cm=r['commod'].strip(), host='', st=r['status'], size='', di='', rel='', prod='', imp='', url=r['url'], src='gold_csv')
goldids = set(sites)
others = []
for r in mind:
    i = str(int(float(r['dep_id'])))
    if i in goldids: continue
    others.append(dict(id=i, name=r['name'], lat=float(r['lat']), lon=float(r['lon']), cm=r['commodities'], st=r['dev_stat'], url=r['url']))
# Sourced notes on key mines (summary.md section 2 / PP610 / C9)
KEY = {
 '10071610': ('Gold-quartz veins found at the Buster in 1870. It became the largest lode producer in the Elk City district, about $300,000 from 1907 to 1909.', 'PP610'),
 '10071631': ('USBM table: 9,931 t ore, 5,223.12 oz Au, 1,830 oz Ag. Total reported production about $110,000, "most of which came from one ore shoot." Shut down in 1923. On Seigal Creek in the Red River district.', 'C9,IC7023'),
 '10071635': ('Glory hole 250 ft across and 100 ft deep. 20-stamp mill built in 1902. 29,847 t yielded 2,530.40 oz Au from 1902 to 1909 (roughly 0.085 oz/t computed from those figures).', 'C9'),
 '10071628': ('The Gnome mine produced 11,582 oz of gold from 1932 to 1937 (Orogrande district).', 'PP610'),
 '10071649': ('Located in 1898. Four stamps yielded over $40,000 in about a year; a 24-stamp mill was installed in 1902. USBM shows 18,179.43 oz Au for 1903-15 (Buffalo Hump area).', 'C9'),
 '10071602': ('About $60,000 before 1902. 2,476.89 oz Au and 1,075 oz Ag from 2,584 t (1916-19 and 1928-31). The small vein on level 3 ran "$20 and $30 to the ton" (Tenmile district).', 'C9'),
 '10071598': ('Worked 1902-03 for 380.27 oz; about 125,000 yd3 of gravel mined (Newsome area).', 'C9'),
 '10071513': ('MRDS past producer in the Dixie area (Dixie Comstock).', 'summary'),
 '10071609': ('Historic lode working in the Elk City quadrangle.', 'DWM206'),
 '10071637': ('Petsite (Knob Hill), 1.5 mi SE of Orogrande: assays ran from $1.34 to $76 per ton in vein quartz and $1.82 to $3 per ton in mineralized dacite. "Very little prospecting has been done... systematic sampling has not been attempted." Silicified dacite with disseminated sulfides at the north end of the stock.', 'C9'),
 '10071453': ('Fisher placer: old bench channel about 200 ft above the river near Meadow Creek; "a large volume of unworked gravel remains" (IC-7023); the unworked face sampled 18 cents/yard (1930s dollars, operator-reported).', 'IC7023'),
 '10096357': ('Umatilla property (Orogrande area): a quartz vein with "considerable disseminated pyrite" in the NW end of the crosscut "has not been followed".', 'C9'),
 '10089255': ('Newsome & Leggett Creek placer: 930.37 oz Au, 1904-12; the pit is about 1,000 ft long and 30-100 ft deep.', 'C9'),
 '10096352': ('Windmiser placer (near the Crooked River confluence): a small section of old channel yielded about $2.60 per square yard of bedrock; adjacent fine sediments too low-grade for profitable small-scale work.', 'IC7023'),
}
site_list = []
for s in sites.values():
    p = Point(s['lon'], s['lat'])
    if not EXT.contains(p): continue
    code = sma_at(s['lon'], s['lat'])
    s['land'] = SMA_LABEL.get(code, 'Not covered')
    s['wild'] = wilderness_at(s['lon'], s['lat']) or ''
    s['claims250'] = claims_near(s['lon'], s['lat']) if AOI.contains(p) else None
    s['inaoi'] = AOI.contains(p)
    if s['id'] in KEY: s['note'], s['nsrc'] = KEY[s['id']]
    site_list.append(s)
for o in others:
    o['land'] = SMA_LABEL.get(sma_at(o['lon'], o['lat']), 'Not covered')

# location quality: test every MRDS point against its own record (PLSS section, 'N mi DIR of TOWN' text); flagged records are resolved below
from collections import Counter, defaultdict
LOCQ = Counter()
at_xy = defaultdict(list)
for s in site_list + others: at_xy[(round(s['lon'], 5), round(s['lat'], 5))].append(s['name'])
for s in site_list + others:
    w = []
    if s['id'].startswith('600'):
        w.append('This is a district-level MRDS record: the point is a nominal district centre, not a mine or prospect.'); LOCQ['district record'] += 1
    pc = plss_check(s['id'], s['lon'], s['lat'])
    if pc and pc[0] > 1000:
        w.append(f"The MRDS coordinates fall {pc[0]/1000:.1f} km outside {pc[1]} (BLM PLSS), the section given in the same MRDS record, so either the point or the section is wrong."); LOCQ['plss>1km'] += 1
    rel = s.get('rel') or MRDS_XML.get(s['id'], {}).get('rel', '')
    rc = rel_check(rel, s['lon'], s['lat'])
    if rc:
        w.append(f"The record describes the site as \"{rel.strip()}\", but the plotted point is {rc[0]:.1f} km from where that description puts it (town positions from USGS GNIS)."); LOCQ['rel text'] += 1
    same = [n for n in at_xy[(round(s['lon'], 5), round(s['lat'], 5))] if n != s['name']]
    if same:
        s['same'] = sorted(set(same))[:6]; LOCQ['shared point'] += 1
    if w:
        s['locw'] = w; s['approx'] = True; LOCQ['flagged approximate'] += 1
    s['plss_m'] = round(pc[0]) if pc else None
print('MRDS location checks', dict(LOCQ))

# ------------------------------------------------------------------ relocation: put each flagged MRDS record where its sources agree
# Every position below is read from a cached source by ID (tools/ref/*): USGS GNIS 2021 mine features (from the 1:24,000 topo maps),
# Idaho Geological Survey DD-1 sites (the 'IMP' records MRDS itself cites), Idaho DEQ Preliminary Assessment GPS, the centre of a
# BLM PLSS section, or a named NHD stream line. No coordinate is typed here. Priority: DEQ field GPS / GNIS topo mine / IGS DD-1
# located to <= 1/4 mi; then the record's own PLSS section when another source (written location, IGS, record elevation) agrees;
# then keeping the MRDS point when the record's PLSS is a township-level placeholder or a transcription slip and IGS agrees.
IGS = {r['IGSID']: r for r in json.load(open(A + '/tools/ref/igs_mines_elk.json'))}
G21 = {str(g['id']): g for g in json.load(open(A + '/tools/ref/gnis2021_elk.json'))}
DEQ = json.load(open(A + '/tools/ref/deq_locations.json'))['sites']
EPQS = defaultdict(list)
for p in json.load(open(A + '/tools/ref/epqs_checks.json'))['points']: EPQS[p['dep_id']].append(p)
def sec_key(label):
    m = re.match(r'T(\d+)N R(\d+)E sec\. (\d+)$', label)
    return ('ID08%03d0N%03d0E0' % (int(m.group(1)), int(m.group(2))), '%02d' % int(m.group(3)))
def sec_centre(label):
    c = utm_geom(PLSS[sec_key(label)]).centroid; lon, lat = from_utm.transform(c.x, c.y); return lon, lat
def igs_txt(i):
    r = IGS[i]; return f"Idaho Geological Survey DD-1 site {i} \"{r['NameList'].split(',')[0].strip()}\" ({'located to within 1/4 mile' if r['LocationType'] == 1 else 'IGS location class: more than 1/4 mile'}; {r['MiningDistrict'] or 'no'} district)"
def elev_txt(dep):
    e = MRDS_XML[dep]['elev']
    return '; '.join(f"{p['what']}: {p['elev_m']} m" for p in EPQS[dep]) + f" (USGS 3DEP); the record gives {e} m" if EPQS[dep] else ''
def snap_line(name, lon, lat):
    ln = nhd_line(name); q = ln.interpolate(ln.project(Point(*to_utm.transform(lon, lat)))); return from_utm.transform(q.x, q.y)
NHD_T = json.load(open(G + '/south_fork_src/nhd_tribs.geojson'))['features']
def nhd_line(name):
    g = linemerge(unary_union([shape(f['geometry']) for f in NHD_T if f['properties'].get('gnis_name') == name]))
    assert g.geom_type == 'LineString', name
    return utm_geom(g)
# (method, reference, why) per MRDS dep_id; methods: deq | gnis | igs | plss | river | keep | district | approx
RELOC = {
 # --- Elk City
 '10145007': ('keep', 'EC0011', 'The record\'s only PLSS, T27N R9E sec. 16, is a township-level placeholder (section 16 is the centre section; USGS rates this record to +/-10 km) and lies 18 km SE in another drainage. IGS DD-1 site EC0011, the Idaho Mines & Prospects record this MRDS record cites, keeps Rich Hill in the Elk City district at the MRDS position, and no topo-map, DEQ or other named source places it anywhere else.'),
 '10089240': ('plss', 'T29N R8E sec. 25', 'The record lists T29N R8E secs. 25, 35, 36 and "1.5 mi SE of Elk City"; that distance and bearing from the GNIS Elk City point falls on the line between secs. 25 and 36, so the marker is the centre of sec. 25, the stated section nearest the written location. The old MRDS point (also copied to IGS EC0004) sat 3.6 km away in sec. 13, outside every section the record names.'),
 '10145123': ('deq', 'bengal', 'Idaho DEQ visited the Bengal in 2011 and gave this GPS position (T29N R8E sec. 36); the record\'s T27N R9E sec. 16 is a township-level placeholder 15 km away.'),
 '10089233': ('igs', 'EC0059', 'IGS DD-1 locates this placer to within 1/4 mile inside T28N R9E sec. 7, the section in the record. The record\'s "4 mi SW of Elk City" disagrees with both and points west of the Red River, so it was not used.'),
 '10071622': ('gnis', '376580', 'The USGS topo map labels the Altemont Mine here, inside T29N R9E sec. 34 as the record says. "About 7 mi SE of Elk City" is a road-style distance and does not fit the section.'),
 '10071607': ('river', 'Crooked River', 'The record\'s "6 mi E of Fall Creek" and the MRDS point agree (0.3 km), and IGS DD-1 also calls it the Crooked River Placer, so the marker is that point moved onto the NHD Crooked River channel. The record lists several sections (T29N R7E 25, 36; T28N R7E 1, 2, 5) along the river.'),
 '10071630': ('keep', 'EC0557', 'The MRDS point lies inside T28N R9E sec. 3, the section in the record (the earlier check missed it because that section is a BLM protraction block); IGS DD-1 EC0557 is 0.4 km away in the same section. "5.5 mi SE of Elk City" is a road-style distance.'),
 '10216527': ('keep', 'EC0038', 'The record\'s T27N R9E sec. 26 has the same section number as the section the MRDS point is in (T29N R8E sec. 26), so the township and range were mis-keyed; IGS DD-1 EC0038 keeps it in the Elk City district at this position.'),
 # --- Red River / Moose Butte / Orogrande
 '10241949': ('gnis', '387937', 'The USGS topo map labels the Old Portland Mine here (IGS DD-1 lists "Old Portland Mine" as an alias). The record\'s T27N R8E sec. 13 is 9 km south and is not supported by any other source.'),
 '10071501': ('igs', 'EC0570', 'IGS DD-1 locates the Gibler-Homestead placer to within 1/4 mile in T28N R9E sec. 30, one of the two sections in the record, beside the GNIS Gibler locale. "7 mi SSW of Elk City" does not fit any source.'),
 '10071502': ('igs', 'EC0575', 'IGS DD-1 locates the Patrin claims to within 1/4 mile, 0.5 km from where the record\'s "7.5 mi SSE of Elk City" puts them. The record\'s T29N R8E secs. 30-32 are 12 km north near Elk City, which conflicts with the written location.'),
 '10266240': ('keep', 'EC0090', 'The record\'s T28N R8E sec. 16 is a township-level placeholder (centre section; USGS rates this record to +/-5 km). The MRDS point is in the same township, and IGS DD-1 EC0090 keeps it here in the Orogrande district. No source names its creek.'),
 '10071503': ('igs', 'EC0578', 'IGS DD-1 locates the Elizabeth placer to within 1/4 mile, on the line between the two sections in the record (T28N R9E sec. 31 and T27N R9E sec. 5).'),
 '10217042': ('igs', 'EC0579', 'IGS DD-1 locates the Little Moose placers to within 1/4 mile (T27N R9E sec. 6), just south of the record\'s T28N R9E sec. 30.'),
 '10071626': ('gnis', '387818', 'The USGS topo map labels the North Hill Mine here; IGS DD-1 EC0076 (located to within 1/4 mile) is at the same spot, on the line with the record\'s T28N R7E sec. 21.'),
 '10192518': ('gnis', '380575', 'The USGS topo map labels the Diamond Hitch Mine here (IGS DD-1 lists "Diamond Hitch" as an alias of Double Diamond Hitch #1). The record\'s T28N R7E sec. 20 is 9 km away and the USGS record is only rated to +/-10 km.'),
 '10289582': ('plss', 'T28N R8E sec. 27', 'The record gives 1,890 m elevation; the centre of its own section, T28N R8E sec. 27, is at 1,855 m, while the MRDS point sits at 1,675 m in the Orogrande valley 7.5 km away. No named source exists for this unnamed prospect, so the marker is the section centre (within about 1 km).'),
 '10105756': ('gnis', '383275', 'The USGS topo map labels the Homestake Mine here, between the sections in the record (T27N R7E 12, 13, 24; T27N R8E 19); IGS DD-1 EC0115 (to within 1/4 mile) agrees. "About 4 mi SE of Orogrande" is a road-style distance.'),
 '10217194': ('keep', 'EC0596', 'This is a GPS-type record (USGS precision 10 m) and the ground at the MRDS point is 2,042 m against 2,048 m in the record. The record\'s T27N R7E sec. 30 has the same section number as the section the point is in (T27N R8E sec. 30), so only the range was mis-keyed. IGS DD-1 EC0596 "Big Creek Placer, Big Creek Meadows" is a separate, older record 2.9 km south at 1,944 m.'),
 '10241948': ('plss', 'T27N R7E sec. 12', 'The MRDS point is on the Tenmile Creek floor at 1,044 m, 650 m below the 1,700 m in the record. The centre of the record\'s own section, T27N R7E sec. 12 (the Pasadena/Orogrande lode area), is at 1,548 m and is the better fit. IGS DD-1 EC0508 repeats the MRDS point and adds no independent evidence.'),
 # --- Tenmile / Golden
 '10071600': ('gnis', '377957', 'The USGS topo map labels the Bluebird Placer Mine here. IGS DD-1 EC0494 "Key Placer, Blue Bird, Keyes Placer, Bluebird" (to within 1/4 mile) is 70 m away in T29N R6E sec. 24, the section in the record.'),
 '10193015': ('igs', 'EC0488', 'IGS DD-1 locates the Anaconda (Graham-Ross) to within 1/4 mile, near the New York and Illinois mines it belongs with. The record\'s T29N R7E sec. 21 is 4.7 km east and is not supported by any other source.'),
 '10105750': ('gnis', '387538', 'The USGS topo map labels the New York Mine here, inside T29N R6E sec. 23 as the record says; IGS DD-1 EC0492 (to within 1/4 mile) agrees.'),
 '10071602': ('gnis', '386006', 'The USGS topo map labels the Lone Pine Mine here; IGS DD-1 EC0507 (to within 1/4 mile) is at the same spot, next to the record\'s T29N R6E sec. 26 and 0.8 km from Golden.'),
 '10241852': ('igs', 'EC1440', 'The MRDS point is 30 km away in the Gospel-Hump wilderness at 2,226 m. The record\'s own T29N R6E sec. 35, near Golden, holds IGS DD-1 EC1440 "Victory Prospect" 0.2 km from the section, and the ground there is 1,427 m against 1,402 m in the record.'),
 # --- Buffalo Hump
 '10120120': ('plss', 'T27N R6E sec. 26', 'The record gives 2,522 m; the centre of its own section, T27N R6E sec. 26, is at 2,489 m, while the MRDS point (also copied to IGS EC0614) is at 2,238 m, 3 km east. No named source exists for this unnamed occurrence.'),
 '10144880': ('deq', 'dice', 'Idaho DEQ (2011) places the patented Dice claims (Virginia, Dice, Christel Lake) here in T26N R6E sec. 2, inside the township the record gives. DEQ notes that the MRDS/IGS point 0.9 km north is the separate Rob Roy workings.'),
 '10119582': ('keep', 'EC0128', 'The record\'s T26N R6E sec. 16 is a township-level placeholder (centre section; USGS rates this record to +/-10 km). The MRDS point is in that township, and IGS DD-1 EC0128 "Buffalo Chief, Starlight, Iron Clad" keeps it here. The Buffalo Chief is not in the DEQ Buffalo Hump survey or on the topo map.'),
 '10119712': ('igs', 'EC0140', 'IGS DD-1 EC0140, the record this MRDS record cites, is located to within 1/4 mile. The record\'s sec. 16 is a township-level placeholder.'),
 '10119998': ('keep', 'EC0131', 'The record\'s T26N R6E sec. 16 is a township-level placeholder (centre section; USGS rates this record to +/-10 km). The MRDS point is in that township, and IGS DD-1 EC0131 keeps it here. Dobbins is not in the DEQ survey or on the topo map.'),
 '10169200': ('deq', 'ajax', 'Idaho DEQ (2011) lists the Phoenix Fraction among the claims of the Ajax Mine group and gives this position. The record\'s sec. 16 is a township-level placeholder.'),
 '10169263': ('deq', 'atlas', 'Idaho DEQ (2011) gives this position for the Atlas Mine and Mill. IGS DD-1 EC0130 (to within 1/4 mile) is 20 m away, and the USGS topo Atlas Mine label is 0.2 km away. The record\'s sec. 16 is a township-level placeholder.'),
 '10169452': ('deq', 'ajax', 'Idaho DEQ (2011) lists Lost Lake among the claims of the Ajax Mine group and gives this position. The record\'s sec. 16 is a placeholder, and its IMP id is shared with the Colonel.'),
 '10193162': ('keep', 'EC0137', 'The record\'s T26N R6E sec. 16 is a township-level placeholder (centre section; USGS rates this record to +/-10 km). The MRDS point is in that township, and IGS DD-1 EC0137 keeps it here. This California is not in the DEQ survey or on the topo map.'),
 # --- Dixie
 '10071656': ('gnis', '390629', 'The USGS topo map labels the Slip Easy Mine here, in T26N R8E sec. 22 as the record says; IGS DD-1 EC0169 (to within 1/4 mile) agrees. The "1.75 mi NW of Dixie" text is loose.'),
 '10071659': ('gnis', '380649', 'The USGS topo map labels the Dixie Queen Mine here, in T26N R8E sec. 33 as the record says; IGS DD-1 EC0185 agrees.'),
 '10071664': ('gnis', '377745', 'The USGS topo map labels the Black Diamond Mine here, in T25N R8E sec. 3 as the record says; IGS DD-1 EC0199 (to within 1/4 mile) agrees.'),
 '10071666': ('gnis', '389456', 'The USGS topo map labels the Robinson Dike Mine here, by T25N R8E sec. 9 as the record says; IGS DD-1 EC0202 (to within 1/4 mile) agrees.'),
 '10168926': ('gnis', '387968', 'The USGS topo map labels the Ontario Mine here; IGS DD-1 EC0190 agrees. The record\'s sec. 16 is a township-level placeholder.'),
 '10169314': ('gnis', '379607', 'The USGS topo map labels the Comstock Mine here (IGS DD-1 EC0204 "Dixie Comstock Mine, Idaho Comstock", to within 1/4 mile, is 40 m away), next to the record\'s T25N R8E sec. 11.'),
 '10193042': ('keep', 'EC0164', 'The record\'s T27N R9E sec. 21 has the same section number as the section the MRDS point is in (T26N R8E sec. 21), so the township and range were mis-keyed. IGS DD-1 EC0164 keeps Lola here in the Dixie district. USGS rates this record to +/-10 km.'),
 '10216581': ('gnis', '381503', 'The USGS topo map labels the Eutopia Mine here; IGS DD-1 EC0603 "Utopia, Eutopia" (to within 1/4 mile) agrees, next to the record\'s T26N R7E sec. 1.'),
 '10192480': ('igs', 'EC1413', 'IGS DD-1 locates the Sweet Baby Bagely placer to within 1/4 mile (T26N R9E sec. 7), 0.2 km from the MRDS point. The record\'s T26N R8E sec. 13 is the adjoining section to the west, so the range was mis-keyed.'),
 # --- placeholder 'sec. 16' records that the PLSS protraction blocks made testable
 '10144612': ('keep', 'EC0081', 'The record\'s T30N R8E sec. 16 is a township-level placeholder (centre section; USGS rates this record to +/-10 km) shared by several unrelated records. IGS DD-1 EC0081 "Toby, Baker Gulch", the record this MRDS record cites, keeps it at this position.'),
 '10192388': ('keep', 'EC0038', 'The record\'s T30N R8E sec. 16 is a township-level placeholder (USGS rates this record to +/-10 km). Its IGS cross-reference, EC0038, is the Deadwood Canyon site in the same section as this MRDS point (T29N R8E sec. 26).'),
 '10193032': ('igs', 'EC0084', 'IGS DD-1 EC0084 "Little Occo, Rainbow Creek", the record this MRDS record cites, is located to within 1/4 mile. The record\'s T30N R8E sec. 16 is a township-level placeholder 23 km away.'),
 '10266558': ('keep', 'EC0523', 'The record\'s T30N R8E sec. 16 is a township-level placeholder (centre section; USGS rates this record to +/-10 km). The MRDS point is in the same township, and IGS DD-1 EC0523 keeps it here.'),
 # --- non-gold
 '10289285': ('approx', None, 'Unresolved. The record says T28N R9E sec. 34 (by the Red River Ranger Station), but the MRDS point is 5.8 km east in T28N R10E sec. 32. Neither spot matches the record\'s 1,605 m elevation (the point is at 1,878 m, the section centre at 1,341 m), and no topo, IGS or DEQ record names this quarry.'),
}
DIST_REC = {'60000947': 'elk-city', '60000218': 'elk-city', '60000023': 'tenmile', '60000254': 'tenmile', '60000235': 'crooked-orogrande', '60000227': 'dixie'}
RELQ = Counter(); moves = []
by_id = {s['id']: s for s in site_list + others}
for dep, (meth, ref, why) in RELOC.items():
    s = by_id[dep]; lon0, lat0 = s['lon'], s['lat']; src = ''
    if meth == 'deq':
        d = DEQ[ref]; lon, lat = d['lon'], d['lat']; src = f"{d['doc']}: \"{d['quote']}\""; s['locurl'] = d['url']
    elif meth == 'gnis':
        g = G21[ref]; lon, lat = g['lon'], g['lat']; src = f"USGS GNIS mine feature {ref} \"{g['name']}\" (from the USGS 1:24,000 {g['map']} topographic map)"
    elif meth == 'igs':
        r = IGS[ref]; lon, lat = r['WGS84lon'], r['WGS84lat']; src = igs_txt(ref)
    elif meth == 'plss':
        lon, lat = sec_centre(ref); src = f"Centre of {ref}, Boise Meridian (BLM CadNSDI PLSS), the section given in the MRDS record"
    elif meth == 'river':
        lon, lat = snap_line(ref, lon0, lat0); src = f"MRDS point moved onto the NHD {ref} channel"
    elif meth == 'keep':
        lon, lat = lon0, lat0; src = f"USGS MRDS coordinates, which match {igs_txt(ref)}"
    else:
        lon, lat = lon0, lat0
    lon, lat = round(lon, 5), round(lat, 5)
    x0, y0 = to_utm.transform(lon0, lat0); x1, y1 = to_utm.transform(lon, lat); mv = math.hypot(x1 - x0, y1 - y0)
    s['conf'] = s.pop('locw', [])
    s['orig'] = [lon0, lat0]; s['moved_m'] = round(mv)
    s['lon'], s['lat'] = lon, lat
    et = elev_txt(dep)
    if meth == 'approx':
        s['approx'] = True; s['loc'] = 'Not resolved: ' + why
    else:
        s['approx'] = False; s['loc'] = src; s['locwhy'] = why
        if et and meth in ('plss', 'igs', 'keep') and EPQS[dep]: s['locelev'] = et
        if meth == 'keep' and MRDS_XML[dep]['prec'] >= 5000: s['lowprec'] = f"USGS rates this record's position to +/-{MRDS_XML[dep]['prec']//1000} km, and no source gives a closer one."
    RELQ[meth] += 1
    moves.append((dep, s['name'], meth, ref, round(mv)))
    p = Point(lon, lat); s['land'] = SMA_LABEL.get(sma_at(lon, lat), 'Not covered')
    if 'wild' in s:
        s['wild'] = wilderness_at(lon, lat) or ''; s['inaoi'] = AOI.contains(p); s['claims250'] = claims_near(lon, lat) if s['inaoi'] else None
for dep in DIST_REC: by_id[dep]['dist'] = DIST_REC[dep]; by_id[dep]['conf'] = by_id[dep].pop('locw', []); by_id[dep]['approx'] = False
left = [s['name'] for s in site_list + others if s.get('approx') and s['id'] not in RELOC and s['id'] not in DIST_REC]
assert not left, f'flagged MRDS records without a relocation decision: {left}'
print('relocations', dict(RELQ), 'district records', len(DIST_REC))
for m in sorted(moves, key=lambda m: -m[4]): print(f'  {m[0]} {m[1][:34]:34s} {m[2]:5s} {str(m[3]):18s} moved {m[4]/1000:6.2f} km')
json.dump([dict(id=m[0], name=m[1], method=m[2], ref=m[3], moved_m=m[4], src=by_id[m[0]].get('loc'), lonlat_before=by_id[m[0]]['orig'], lonlat_after=[by_id[m[0]]['lon'], by_id[m[0]]['lat']]) for m in moves], open(A + '/tools/relocations.json', 'w'), indent=1)
# second pass over the records that passed the self-checks: if the IGS DD-1 site the record cites (or the USGS topo label of the same
# mine) sits inside the record's own PLSS section but more than 800 m from the MRDS point, the topo label / IGS position is used
def _nm(n): return re.sub(r'\s+', ' ', re.sub(r'\b(mines?|placers?|prospects?|deposit|claims?|group|no|lode|the|historical|co|mining|and)\b|[^a-z0-9 ]', ' ', n.lower())).strip()
G21_MINES = [g for g in G21.values() if g['cls'] == 'Mine']
def _d(a, b):
    x0, y0 = to_utm.transform(*a); x1, y1 = to_utm.transform(*b); return math.hypot(x1 - x0, y1 - y0)
def _sec_d(dep, lon, lat):
    ds = [0.0 if PLSS[(b, sec)].contains(Point(lon, lat)) else utm_geom(PLSS[(b, sec)]).distance(Point(*to_utm.transform(lon, lat))) for p in MRDS_XML[dep]['plss'] for b, sec, _ in plss_keys(p) if (b, sec) in PLSS]
    return min(ds) if ds else None
REFINED = []
for s in site_list + others:
    dep = s['id']
    if dep in RELOC or dep in DIST_REC or dep not in MRDS_XML: continue
    for imp in MRDS_XML[dep]['imp']:
        r = IGS.get(imp)
        if not r: continue
        ip = (r['WGS84lon'], r['WGS84lat']); names = {_nm(s['name'])} | {_nm(x) for x in r['NameList'].split(',')}; names.discard('')
        gm = [g for g in G21_MINES if _nm(g['name']) in names and _d((g['lon'], g['lat']), ip) < 500]
        if not (r['LocationType'] == 1 or gm): continue
        sd = _sec_d(dep, *ip)
        if _d((s['lon'], s['lat']), ip) < 800 or sd is None or sd > 500: continue
        if gm:
            g = gm[0]; lon, lat = g['lon'], g['lat']; src = f"USGS GNIS mine feature {g['id']} \"{g['name']}\" (from the USGS 1:24,000 {g['map']} topographic map), which agrees with {igs_txt(imp)}"
        else:
            lon, lat = ip; src = igs_txt(imp)
        lon, lat = round(lon, 5), round(lat, 5)
        s['orig'] = [s['lon'], s['lat']]; s['moved_m'] = round(_d((s['lon'], s['lat']), (lon, lat))); s['lon'], s['lat'] = lon, lat
        s['loc'] = src; s['locwhy'] = f"The MRDS point is inside the record's own section but {s['moved_m']/1000:.1f} km from the better-located IGS / topo-map position of the same mine, which is also inside that section."
        s['land'] = SMA_LABEL.get(sma_at(lon, lat), 'Not covered')
        if 'wild' in s:
            s['wild'] = wilderness_at(lon, lat) or ''; s['inaoi'] = AOI.contains(Point(lon, lat)); s['claims250'] = claims_near(lon, lat) if s['inaoi'] else None
        REFINED.append((dep, s['name'], imp, s['moved_m'])); break
print('refined from IGS/topo', len(REFINED))
for m in REFINED: print(f'  {m[0]} {m[1][:34]:34s} {m[2]} moved {m[3]/1000:.2f} km')
json.dump([dict(id=m[0], name=m[1], method='refine', ref=m[2], moved_m=m[3], src=by_id[m[0]]['loc'], lonlat_before=by_id[m[0]]['orig'], lonlat_after=[by_id[m[0]]['lon'], by_id[m[0]]['lat']]) for m in REFINED], open(A + '/tools/refinements.json', 'w'), indent=1)
# shared-point notes, recomputed on the final positions
at_xy = defaultdict(list)
for s in site_list + others: at_xy[(round(s['lon'], 5), round(s['lat'], 5))].append(s['name'])
for s in site_list + others:
    same = [n for n in at_xy[(round(s['lon'], 5), round(s['lat'], 5))] if n != s['name']]
    if same: s['same'] = sorted(set(same))[:6]
    else: s.pop('same', None)
print('sites', len(site_list), 'others', len(others))
print(Counter(s['t'] for s in site_list), Counter(s['land'] for s in site_list), sum(1 for s in site_list if s['wild']))

# ------------------------------------------------------------------ leads (build_maps.py + summary.md section 5)
# lead anchors: an MRDS record or a GNIS feature, plus (for stream reaches described in IC-7023) the reach drawn on the NHD line
def reach(name, a_pt, a_shift_m, b_pt, b_shift_m, upstream_is_low=True):
    """sub-line of an NHD stream between two anchor points (projected onto it) shifted along the channel by the stated distances"""
    ln = nhd_line(name)
    pa = ln.project(Point(*to_utm.transform(a_pt['lon'], a_pt['lat']))) + a_shift_m
    pb = ln.project(Point(*to_utm.transform(b_pt['lon'], b_pt['lat']))) + b_shift_m
    pa, pb = sorted((max(0, pa), min(ln.length, pb)))
    sub = substring(ln, pa, pb); mid = sub.interpolate(0.5, normalized=True)
    lon, lat = from_utm.transform(mid.x, mid.y)
    return dict(lat=round(lat, 5), lon=round(lon, 5)), geom_out(shp_transform(from_utm.transform, sub), 0.00003, 5), sub.length
def ln_dir(name):
    ln = nhd_line(name); a = from_utm.transform(*ln.coords[0]); b = from_utm.transform(*ln.coords[-1])
    return 1 if a[1] < b[1] else -1   # +1: line runs south->north (Crooked River and Newsome Creek both flow north/south resp.)
MI = 1609.344
BO = mrds(10071635); RELIEF = gnis('Relief Creek', 'Stream'); HAYS = gnis('Haysfork Creek', 'Stream')
# Crooked River flows north; NHD line digitised upstream(south)->downstream(north) is checked below
assert ln_dir('Crooked River') == 1
cr_mid, cr_line, cr_len = reach('Crooked River', BO, -0.25 * MI, RELIEF, +2 * MI)
# Newsome Creek flows south: upstream = towards the north end of the line
nd = ln_dir('Newsome Creek')
nc_ln = nhd_line('Newsome Creek'); h = nc_ln.project(Point(*to_utm.transform(HAYS['lon'], HAYS['lat'])))
nc_sub = substring(nc_ln, h, min(nc_ln.length, h + 3 * MI)) if nd == 1 else substring(nc_ln, max(0, h - 3 * MI), h)
nc_line = geom_out(shp_transform(from_utm.transform, nc_sub), 0.00003, 5)
print(f'L3 Crooked River reach {cr_len/MI:.2f} mi (IC-7023: about 5 mi); L5 Newsome reach {nc_sub.length/MI:.2f} mi (IC-7023: about 3 mi)')
_lt = lambda d, txt, approx, **kw: dict(lat=d['lat'], lon=d['lon'], anchor=txt + ' [' + d['ref'] + ']' if 'ref' in d else txt, approx=approx, **kw)
ELKC = gnis('Elk City', 'Populated Place'); BIGELK = gnis('Big Elk Creek', 'Stream')
ANCH = {
 'L1': _lt(mrds(10071637), 'MRDS Petsite Mine point', False),
 'L2': _lt(mrds(10289902), 'MRDS "Elk City Mines Buffalo Gulch" point; the gold zone follows the north-striking Buffalo Gulch fault, so the point marks the area, not a sampled spot', True),
 'L3': dict(lat=cr_mid['lat'], lon=cr_mid['lon'], anchor=f'Midpoint of the reach drawn on the NHD Crooked River line: from 1/4 mi above the Butte & Orogrande mine (MRDS 10071635) to 2 mi below the Relief Creek mouth (USGS GNIS), {cr_len/MI:.1f} mi along the channel (IC-7023: "approximately 5 miles")', approx=True, line=cr_line),
 'L4': _lt(mrds(10071631), 'MRDS American Eagle Mine point. IC-7023 places the worked ground on Seigal (Siegel) Creek about 1 and 2 miles above the mine; that exact spot is not georeferenced', True),
 'L5': dict(lat=HAYS['lat'], lon=HAYS['lon'], anchor=f'Mouth of Haysfork Creek on Newsome Creek ({HAYS["ref"]}), the lower end of the reach IC-7023 calls virgin; the line shows the next 3 mi up the NHD Newsome Creek line', approx=True, line=nc_line),
 'L6': _lt(mrds(10096357), 'MRDS Umatilla Prospect point', True),
 'L7': _lt(dict(lat=by_id['10071453']['lat'], lon=by_id['10071453']['lon'], ref=by_id['10071453'].get('loc') or 'USGS MRDS 10071453'), 'Fisher Placer', False),
 'L8': _lt(BIGELK, 'Junction of Big and Little Elk Creeks just north of Elk City, the first ground IC-7023 names; the report covers several creeks, so this is a reference point only', True),
}
LEADS = [
 dict(id='L1', name='Petsite (Knob Hill) untested lode', **ANCH['L1'], body='MRDS Petsite point. Assays ran from $1.34 to $76 per ton in vein quartz and $1.82 to $3 per ton in mineralized dacite. "Very little prospecting has been done... systematic sampling has not been attempted." The dacite at the north end of the stock is silicified and carries disseminated sulfides.', src='USGS Circular 9 (Shenon & Reed 1934)', cite='C9'),
 dict(id='L2', name='Buffalo Gulch disseminated gold', **ANCH['L2'], body='MRDS "Elk City Mines Buffalo Gulch" point, about 2 mi WNW of Elk City. Low-grade, disseminated gold in arsenic-rich pyrite in the footwall of the north-striking Buffalo Gulch fault; an exception to the district\'s narrow quartz veins.', src='IGS DWM-206 (Elk City quadrangle)', cite='DWM206'),
 dict(id='L3', name='Crooked River untested placer reach', **ANCH['L3'], body='Placer ground runs about 5 mi, from a quarter mile above the Orogrande mine to the canyon head about 2 mi below Relief Creek. "this ground has never been tested systematically throughout." Average width about 300 ft, gradient about 65 ft/mile; many conflicting claims slowed development (1937).', src='USBM IC-7023 (Lorain & Metzger 1938), pp. 41-42', cite='IC7023'),
 dict(id='L4', name='Seigal (Siegel) Creek gravels above American Eagle', **ANCH['L4'], body='Seigal Creek is one of the larger tributaries of lower Red River. Stream gravels begin about a mile northeast of the road crossing and run about 3.5 mi up the creek; "it is stated" they run 50 to 75 cents a yard (1930s, unverified). Plants were tried about 1 and 2 mi above the American Eagle mine; operators failed because black sand blinded the riffles, and "60 to 75 percent of the deposits remain unworked."', src='USBM IC-7023, pp. 26-27', cite='IC7023'),
 dict(id='L5', name='Upper Newsome Creek gravels reported "virgin"', **ANCH['L5'], body='Newsome gravels were worked imperfectly, often only the top 3-5 ft; the report says the deposits are "virgin" over about 3 mi from Hays Fork to the upper end ("Hays Fork" is the present Haysfork Creek in USGS GNIS; the report adds that "very little is known of the virgin placers above Hays Fork"). Pilot Creek gravels "have not been tested systematically". The marker sits at the Haysfork Creek mouth (lower end of that reach); the source gives no coordinates.', src='USBM IC-7023', cite='IC7023'),
 dict(id='L6', name='Umatilla quartz vein, Orogrande area', **ANCH['L6'], body='A quartz vein with "considerable disseminated pyrite" in the NW end of the crosscut "has not been followed".', src='USGS Circular 9', cite='C9'),
 dict(id='L7', name='Fisher placer bench channel', **ANCH['L7'], body='Old bench channel about 200 ft above the river near Meadow Creek (South Fork Clearwater, far downstream of Elk City). "a large volume of unworked gravel remains"; the unworked face sampled 18 cents/yard (1930s dollars, operator-reported, not assays).', src='USBM IC-7023; south_fork.md', cite='IC7023'),
 dict(id='L8', name='Possible dredging ground: Elk Creek / upper American River / Red River', **ANCH['L8'], body='IC-7023 p. 17: ground suitable for small dredge or dragline remained on Little Elk Creek and possibly upper American River and lower Crooked River (Elk City district), and Red Horse Creek and Seigal Creek (Red River district). "additional large volumes of possible dredging ground remain on Big and Little Elk Creeks and on Red River." Marker at the Big/Little Elk Creek junction (GNIS) for reference only.', src='USBM IC-7023, pp. 17-18', cite='IC7023'),
]
for l in LEADS:
    l['land'] = SMA_LABEL.get(sma_at(l['lon'], l['lat']), 'Not covered')
    l['wild'] = wilderness_at(l['lon'], l['lat']) or ''

# ------------------------------------------------------------------ districts
SRC = {
 'PP610': ['Koschmann & Bergendahl, USGS Prof. Paper 610 (1968), "Idaho County Idaho Gold Production" (Western Mining History transcription)', 'https://westernmininghistory.com/library/111/page1/'],
 'MII9': ['Idaho State Historical Society, "Mining in Idaho 1860-1969", Reference Series No. 9', 'https://history.idaho.gov/wp-content/uploads/2018/08/0009.pdf'],
 'NPS': ['"The Nezperce Story", USFS history of the Nezperce National Forest, sec. 1', 'https://npshistory.com/publications/usfs/region/1/nez-perce/history/sec1.htm'],
 'C9': ['Shenon & Reed 1934, USGS Circular 9, Elk City, Orogrande, Buffalo Hump and Tenmile districts', 'https://pubs.usgs.gov/circ/0009/report.pdf'],
 'IC7023': ['Lorain & Metzger 1938, USBM Information Circular 7023', 'https://www.idahogeology.org/Uploads/Data/USBM-Publications/IC-7023.pdf'],
 'B19': ['Idaho Geological Survey Bulletin 19, "Rush to Idaho"', 'https://www.idahogeology.org/pub/Bulletins/B-19.pdf'],
 'DWM206': ['IGS Geologic Map of the Elk City Quadrangle (DWM-206)', 'https://www.idahogeology.org/pub/Digital_Data/Digital_Web_Maps/DWM-206.pdf'],
 'SUM': ['Project research summary (elk_city_gold/summary.md, compiled 2026-10-17) quoting the sources above', ''],
 'SF': ['Project South Fork Clearwater write-up (elk_city_gold/south_fork.md, 2026-11-01)', ''],
 'MRDS': ['USGS Mineral Resources Data System', 'https://mrdata.usgs.gov/mrds/'],
 'RPT': ['Placer prospectivity study (elk-city-prospect/report.md, 2026-10-28)', ''],
}
def _da(p, txt): return dict(lat=p['lat'], lon=p['lon'], anchor=f"{txt} [{p['ref']}]")
D = [
 dict(id='elk-city', name='Elk City', **_da(gnis('Elk City', 'Populated Place'), 'Elk City townsite; district centre is approximate'),
  facts=[
   ('Parts of Tps. 29 and 30 N., R. 8 E.; first gold discovery in Idaho County was at Elk City in 1861.', 'PP610'),
   ('Gold had been noticed in 1856 by a traveler on the Nez Perce Trail; gold was found before the end of May 1861 and a mining district was organized June 14, 1861.', 'MII9'),
   ('By August 1861 the diggings were rated as "an ounce a day"; some 800 to 1,000 miners were there by late August, but the rush to Florence swept most away by the end of September.', 'MII9'),
   ('John Creighton noted two men made $57.00 with a rocker on Aug 1, 1861 and a $13.00 nugget found Aug 2.', 'B19'),
   ('More than 2,000 people came the first year (PP610); by 1872 the best ground was worked out and Chinese miners took over (after 1872 Chinese placers predominated, MII9).', 'PP610,MII9'),
   ('Gold-quartz veins were found at the Buster property in 1870; very little was mined until 1902. Buster became the largest lode producer, about $300,000 between 1907 and 1909.', 'PP610'),
   ('About $725,000 of quartz (lode) production is recorded; with extensive dredging and dragline operations total production "may have reached as high as sixteen million" dollars.', 'MII9'),
   ('Early placer output estimates range from $5-10 million (Lindgren) to $18.5 million (Thomson & Ballard); PP610 puts the total at about 550,000 to 800,000 oz. USBM figures for 1902-31 credit Elk City with $682,989.', 'PP610,SUM'),
   ('Veins are quartz lenses up to 20 ft thick and 300 ft long, arranged radially in gneiss near the quartz monzonite contact; placers are in so-called high-level gravels of Tertiary age. Placers were active through 1957; lode mines have been inactive since World War II.', 'PP610'),
   ('USBM (1937): Elk City basin floor is about 4,000 ft above sea level; reconcentration of gold from high-level gravels enriched the later stream deposits. "Probably the largest gold resources of the district are contained in the immense deposits of high-level gravels" but only a few favored locations had proved workable.', 'IC7023'),
  ], cites=['PP610', 'MII9', 'B19', 'IC7023', 'SUM']),
 dict(id='american-river', name='American River', **_da(gnis('American River', 'Stream'), 'Mouth of the American River at its confluence with Red River (head of the South Fork Clearwater); American River is a stream area inside the Elk City district, not a separately named district in these sources'),
  facts=[
   ('The American River joins the Red River about 2 miles southwest of Elk City to form the South Fork of the Clearwater; river bottom there about 3,900 ft above sea level. Gradient between 40 and 60 ft/mile from the confluence to the Greckwell Ranch.', 'IC7023'),
   ('The lower half mile flows through a narrow canyon with no placers except possibly very small bars; above it about three-fourths mile of open canyon holds placer deposits 50 to 150 ft wide. "Considerable testing" was done there but no accurate data were available; the section is too narrow and bouldery for a bucket-line dredge.', 'IC7023'),
   ('"A large volume of dredging ground has been proved on lower American River"; ground for small dredge or dragline remained on possibly upper American River (1937).', 'IC7023'),
   ('Dyer pit face averaged 6 cents/yd with about 35 cents/yd on 6-7 ft of gravel on bedrock; gravel 12-22 ft deep (average about 15 ft) above Elk Creek was tested for dredging (1930s dollars, operator-reported).', 'SF'),
   ('In the placer prospectivity study, ranked targets 2, 4, 8 and 14 sit on American River / Elk Creek reaches; most of those reaches already show historic working texture on 1 m lidar.', 'RPT'),
  ], cites=['IC7023', 'SF', 'RPT']),
 dict(id='red-river', name='Red River', **_da(gnis('Siegel Creek', 'Stream'), 'Mouth of Seigal (Siegel) Creek on Red River, in the Red River district of IC-7023; the American Eagle mine (MRDS) is about 1.7 mi (straight line) up Siegel Creek to the northeast'),
  facts=[
   ('IC-7023 treats a Red River district adjoining the Elk City district; the two are separated only by the Red River canyon and the divide between Red Horse Creek and Kirks Fork. Elk City is the supply point for both.', 'IC7023'),
   ('Red River is about 25 miles long; gradient of the lower 15 miles is 25 to 40 ft/mile. The lower 6 miles is a steep canyon with boulders of 1/2 to 25 tons ("unfavorable for dragline or other mechanical operations"); virtually all of it was worked by hand in the early days.', 'IC7023'),
   ('Above the canyon a valley with meadows 1,500 to over 2,000 ft wide extends 4 miles. A small dredging operation at French Creek was apparently unsuccessful; test holes there showed values up to 45 cents/yd, averaging 12 to 15 cents/yd at $20.67/oz gold (1930s). The meadows were patented as agricultural land.', 'IC7023'),
   ('The American Eagle mine (Seigal Creek) is on one of the larger veins: USBM table 9,931 t ore, 5,223.12 oz Au; total reported about $110,000, mostly from one ore shoot; shut down in 1923. Operators on a nearby tributary failed because black sand blinded the riffles; "60 to 75 percent of the deposits remain unworked."', 'SUM,C9,IC7023'),
   ('Ranked placer target 3 (Red River meadow, 0.33 % gradient, 160 km2 drainage) and target 10 (Red River / Loon Creek, State land) lie on Red River; the study notes very low gradient and large drainage suggest fine gold, possibly deep.', 'RPT'),
  ], cites=['IC7023', 'SUM', 'RPT']),
 dict(id='crooked-orogrande', name='Crooked River / Orogrande', **_da(gnis('Orogrande', 'Populated Place'), 'Orogrande townsite on Crooked River; district centre is approximate'),
  facts=[
   ('The Orogrande district is in T. 27 N., R. 7 E., about 12 miles southwest of Elk City. Lode mines were developed in the late 1890s; the largest, the Orogrande-Frisco and the Gnome, were not productive until 1902 and 1932.', 'PP610'),
   ('The Gnome produced 11,582 oz of gold from 1932 to 1937 when it closed; the district total through 1959 was about 32,000 oz, almost all from lodes.', 'PP610'),
   ('Quartz at Orogrande came into prominence in 1896; a mill ran intermittently from 1902 to 1931 for a $70,000 yield and activity resumed in 1932; "Including early placers, the Gnome quartz mine, and recent dredging, Orogrande produced at least $640,000."', 'MII9'),
   ('Crooked River placers "were known from the time of the south gold rush." Orogrande probably followed Elk City closely (date not found).', 'MII9,NPS'),
   ('Two ore types: gold-pyrite disseminated through a silicified shear zone in schist, and small quartz-sulfide veins and stringers in granodiorite and dacite, with mineralization related to the dacite.', 'PP610'),
   ('Butte & Orogrande: glory hole 250 ft across and 100 ft deep, 20-stamp mill built 1902; 29,847 t yielded 2,530.40 oz Au (1902-09).', 'SUM,C9'),
   ('Crooked River placer ground runs continuously about 5 miles, from a quarter mile above the Orogrande mine to the canyon head about 2 miles below Relief Creek; average width about 300 ft, gradient about 65 ft/mile; "this ground has never been tested systematically throughout." Mill tailings from the Orogrande-Frisco and Gnome mines spread over considerable areas. Development was held back by many conflicting claims.', 'IC7023'),
   ('Although an important lode centre, the district "has produced comparatively little placer gold" (rich gulch diggings were developed at only a few points, notably Relief Creek), yet IC-7023 saw a "considerable volume of potential dredging ground" on Crooked River.', 'IC7023'),
   ('In the placer study, Crooked River corridor reaches (targets 1, 6, 7, 11, 12, 15) score high; 1 m lidar shows corrugated/hummocky floors consistent with prior working in much of it. Targets 11, 12 and 15 are "frontier" analogue reaches.', 'RPT'),
  ], cites=['PP610', 'MII9', 'IC7023', 'NPS', 'RPT']),
 dict(id='newsome', name='Newsome', **_da(gnis('Newsome', 'Populated Place'), 'Newsome townsite in Newsome basin; PP610 places Newsome basin in the Tenmile district'),
  facts=[
   ('John Newsome discovered placer ground on Newsome Creek in the early summer of 1861 and three hundred men were at work in July; most early production came from the lower part of the stream.', 'MII9'),
   ('Clearwater Station (near the Leggett Creek placers, just below the mouth of Newsome) was second only to Elk City among the South Fork camps by 1863.', 'MII9'),
   ('Leggett, Moose Meadow and Old Golden placers, followed by dragline operations during the depression (suspended July 1940), may have raised the Newsome-Golden placer total to about $1,600,000; a quartz property at Golden added about $600,000 for a total of $2,940,000.', 'MII9'),
   ('PP610 (Tenmile district): gravels of Newsome Creek yielded approximately $2 million (about 100,000 oz).', 'PP610'),
   ('USBM (1937): gravel continuous about 8 miles, 250-400 ft wide, 8-12 ft deep; worked imperfectly, often only the top 3-5 ft; "By far the greater part of the stream placer production" in the district came from Newsome Basin. A dragline with floating plant was running in 1937.', 'IC7023,SF'),
   ('Buckeye placer (1902-03) 380.27 oz from about 125,000 yd3; Newsome & Leggett Creek placer 930.37 oz (1904-12), pit about 1,000 ft long and 30-100 ft deep.', 'SUM,C9'),
   ('The town was named for John Newsome; a cemetery holds about a half dozen graves.', 'NPS'),
  ], cites=['MII9', 'PP610', 'IC7023', 'SUM', 'NPS']),
 dict(id='dixie', name='Dixie', **_da(gnis('Dixie', 'Populated Place'), 'Dixie townsite; the district is south of the placer study area'),
  facts=[
   ('Tps. 25 and 26 N., R. 8 E., about 20 miles south of Elk City. Gold placers were discovered in 1861 and extensively mined in the early years; lode deposits were developed in 1891 but hampered by remoteness.', 'PP610'),
   ('$270,500 (13,000 oz) of placer gold was shipped from 1861 to 1863; Lorain & Metzger put total placer production at probably less than $1 million, Thomson & Ballard at $1.5 million; lode mines about $50,000; total through 1959 approximately 40,000 to 75,000 oz.', 'PP610'),
   ('The rush to Dixie came the same week as the rush to Florence in August 1861, but "work for practical purposes apparently did not begin around Dixie for more than twenty years"; claims recorded in 1884 mark the beginning of serious activity. More than $100,000 was recovered in the twentieth century, mostly from a depression-era drag line placer.', 'MII9'),
   ('Geology resembles Elk City: quartz monzonite or granodiorite of the Idaho batholith with schist, gneiss and quartzite inclusions; pyrite-gold quartz veins.', 'PP610'),
   ('Dixie was probably founded in 1862 (some say 1864); Midasville on 4th of July Creek near Dixie was established in 1897; the Dixie cemetery holds seven graves.', 'NPS'),
  ], cites=['PP610', 'MII9', 'NPS']),
 dict(id='buffalo-hump', name='Buffalo Hump', **_da(gnis('Concord', 'Populated Place'), "Concord, one of the three Buffalo Hump camps named in the sources (Hump Town, Frog Town, Concord), among the district's MRDS mine cluster; Buffalo Hump peak itself is about 4 km north. Mostly outside the placer study area"),
  facts=[
   ('Gold was discovered in 1898 at the Big Buffalo property, its chief producer. "The rush to this new area was more frantic than to most areas" and the lawlessness and excesses it became known for were perhaps intensified by remoteness.', 'PP610'),
   ('Quartz prospects had been known since 1894; claims were located August 10, 1898 (MII9). The Nezperce history instead says Charles F. Robbins and Bert Rigley Young staked the Big Buffalo and Merrimac claims on August 7, 1898 (NPS). The two sources differ by three days.', 'MII9,NPS'),
   ('Three towns were recognized: Hump Town, Frog Town and Concord. Mills were introduced and the last shut down in 1915.', 'NPS,MII9'),
   ('The district produced ore valued at about $700,000 (PP610; about $540,000 per MII9); USBM figures for 1902-31 give $520,452; 2,307 oz of gold from 1939 through 1941; total gold through 1959 about 27,000 oz.', 'PP610,MII9,SUM'),
   ('About 20 veins occupy an area 5 miles long and 0.5 to 1.75 miles wide in a shear zone along the crest of an overturned anticline of quartzite and schist invaded by quartz monzonite; ore minerals include pyrite, tetrahedrite, sphalerite, chalcopyrite, galena and native gold.', 'PP610'),
   ('Jumbo mine: located 1898; four stamps yielded over $40,000 in about a year; USBM shows 18,179.43 oz Au for 1903-15.', 'SUM,C9'),
  ], cites=['PP610', 'MII9', 'NPS', 'SUM']),
 dict(id='tenmile', name='Tenmile', **_da(gnis('Golden', 'Populated Place'), 'Golden, the camp Circular 9 pairs with the district ("Tenmile (Golden)"); only 4 Tenmile-district MRDS sites fall inside the placer study area'),
  facts=[
   ('The Tenmile district lies between lat 45 33\' and 45 55\' N. and long 115 31\' and 115 44\' W., immediately north of Buffalo Hump and west of Elk City. Both placers and lodes were worked, the placers more productive.', 'PP610'),
   ('Gold was discovered in 1861 in Newsome basin in the gravels of Newsome Creek, which yielded approximately $2 million (about 100,000 oz).', 'PP610'),
   ('Lode properties were developed as early as 1888 and emerged as the more important gold sources; lode mines produced an estimated minimum of 18,400 oz to about 1932 and the district 28,671 oz from 1932 through 1959; total estimated production about 147,000 oz.', 'PP610'),
   ('Ore deposits are quartz veins filling fractures and faults in gneiss, quartz monzonite and quartzite, with pyrite, chalcopyrite, arsenopyrite and other sulfides; gold is associated with the sulfides.', 'PP610'),
   ('Lone Pine mine (Tenmile): about $60,000 before 1902; 2,476.89 oz Au and 1,075 oz Ag from 2,584 t (1916-19, 1928-31).', 'SUM,C9'),
   ('The Golden/Tenmile area lies directly south of Newsome and was productive on high gravels, with hydraulic pits (IC-7023, as summarized in south_fork.md).', 'SF'),
  ], cites=['PP610', 'SUM', 'SF']),
]
# district-level MRDS records sit on their district marker and are listed in its popup, not drawn as mine pins
DD = {d['id']: d for d in D}
for s in site_list + others:
    if s.get('dist'):
        d = DD[s['dist']]; s['orig'] = [s['lon'], s['lat']]
        x0, y0 = to_utm.transform(s['lon'], s['lat']); x1, y1 = to_utm.transform(d['lon'], d['lat']); s['moved_m'] = round(math.hypot(x1 - x0, y1 - y0))
        s['lon'], s['lat'] = d['lon'], d['lat']; s['loc'] = f"District marker for {d['name']} ({d['anchor']})"
        s['land'] = SMA_LABEL.get(sma_at(s['lon'], s['lat']), 'Not covered'); s['wild'] = wilderness_at(s['lon'], s['lat']) or ''; s['claims250'] = None
        d.setdefault('mrds', []).append(dict(id=s['id'], name=s['name'], cm=s['cm'], st=s['st'], url=s['url']))
        print(f"  district record {s['id']} {s['name']} -> {d['id']} marker, moved {s['moved_m']/1000:.2f} km")
# Overview facts used in the History panel header
HIST_NOTE = ('Circular 9 area (Elk City, Orogrande, Buffalo Hump, Tenmile): probably $15 million to $25 million in total, and "most of the production has come from placer mines" (USGS Circular 9, via summary.md). '
             'By 1872 the richest placers were depleted and Chinese miners took over most workings; after 1900 low-grade placers were worked locally and a real placer revival came only in the 1930s with higher gold prices, new equipment and better transport (PP610, citing Lorain & Metzger 1938).')

# ------------------------------------------------------------------ South Fork layers
print('South Fork ...')
sf = json.load(open(G + '/south_fork_src/sf_layers.json'))
def split_jumps(coords, max_deg=0.006):
    out, cur = [], [coords[0]]
    for a, b in zip(coords, coords[1:]):
        if abs(a[0] - b[0]) > max_deg or abs(a[1] - b[1]) > max_deg:
            if len(cur) > 1: out.append(cur)
            cur = [b]
        else: cur.append(b)
    if len(cur) > 1: out.append(cur)
    return out
def ml(coords, tol=0.00008):
    return geom_out(MultiLineString([LineString(c) for c in split_jumps(coords)]), tol)
STRETCH_TEXT = {
 '1': ('Crooked River mouth to Santiam Creek mouth (T29N R7E secs 20-31; USFS)', 'IC-7023 calls the Santiam-to-Crooked stretch one of the two largest main-stem placer areas; it cites about $1 per yard from recent testing (1937). Most 2024 USFS-approved reaches were here. Downsides: boulders; heavily claimed (9 active placer claim polygons plus many lode ones mapped on the sections), so you would need a claimant\'s permission or a free section.'),
 '2': ('Cove Creek to Mill Creek / Castle Creek (T29N R4E secs 18-20, 22, 26-28; USFS)', 'IC-7023\'s other large main-stem placer area: bars of 15-50 cents per yard, "suitable for small-scale operations". Fewest claims of the productive stretches (9 of 14 sample points had no mapped claim); CASTLE PLACER (active, sec 28) and several filed placers are mapped. Most accessible, near Castle Creek Campground. Telegram placer ground is patented.'),
 '3': ('Santiam Creek to below Fall Creek (T29N R6E secs 35, 36, 51-53)', 'Continuation of stretch 1 toward the Newsome/Leggett/Fall Creek inputs. [inference in the write-up] Gold shed from Newsome Creek probably lodges in the first bars below its mouth; IC-7023 does not say this directly. A 2024 reach near the lower end logged the largest dredged volume of the season (1,380 ft3 in 8 days). Sections 35 and 36 are private/unknown; 9 placer claim polygons are mapped.'),
 '4': ('Red/American confluence to Crooked River (T29N R8E secs 29, 30, 32, 33)', 'Head of the river, fed by the best-known placer basins; IC-7023 describes dredgeable American River gravel 12-22 ft deep (the tributary, not the main stem). Heavily claimed: every sample point had a claim polygon; mostly BLM with some private. Ranked lower because IC-7023 has no main-stem grade for this reach and almost all of it is mapped claim ground.'),
 '5': ('Mid-canyon between Johns Creek and T29N R5E sections (about lon -115.95 to -115.80)', 'The only long USFS reach with no mapped claims. No source reports main-stem grades there; IC-7023 says Castle Creek district production was "comparatively insignificant". A gamble: IDWR and the biologists choose sites and a delineation might never be approved.'),
}
stretches = []
for s in sf['stretches']:
    if not s['coords']: continue
    t, b = STRETCH_TEXT[s['rank']]
    g_ = ml(s['coords']); gl = shape(g_)
    # point used for search/selection/Google Maps: halfway along the stretch, on the river (not the bbox centre)
    gl_u = linemerge(utm_geom(gl)) if gl.geom_type == 'MultiLineString' else utm_geom(gl)
    longest = max(getattr(gl_u, 'geoms', [gl_u]), key=lambda x: x.length)
    mp = longest.interpolate(0.5, normalized=True); mlon, mlat = from_utm.transform(mp.x, mp.y)
    stretches.append(feat(g_, rank=int(s['rank']), title=t, body=b, label=s['name'], mid=[round(mlon, 5), round(mlat, 5)]))
sf_open = feat(ml(sf['open']['coordinates'], 0.0001), kind='open', title='South Fork Clearwater: dredge-eligible reach (above Harpster Bridge)', body='Open to permitted small suction dredging July 15 to August 15 only; at most 15 operators a year (IDG370000 / DEQ fact sheet 2024; IDWR 2026 supplement). Needs IPDES approval (DEQ), IDWR small-scale mining approval and a USFS/BLM Plan of Operations before dredging.')
sf_closed = feat(ml(sf['closed']['coordinates'], 0.0001), kind='closed', title='South Fork Clearwater below Harpster Bridge: no dredge discharge', body='Below Harpster Bridge no discharge is allowed at any time (DEQ fact sheet 2024 / IDG370000). Harpster Bridge position is approximated from the OSM Harpster hamlet point.')
mouths = [dict(name=k, lat=v[0], lon=v[1]) for k, v in sf['mouths'].items() if k not in ('Red River',)]
for m in mouths:
    if m['name'] == 'American River': m['name'] = 'American / Red River confluence (SFCR head)'
delin = [dict(n=i + 1, lat=a, lon=b) for i, (a, b) in enumerate(sf['deln'])]
sf_claims = []
for f in sf['claims']['features']:
    g = shape(f['geometry']); p = f['properties']
    sf_claims.append(feat(geom_out(g, 0.00002, 5), name=p['name'], type=p['type'], status=p['status'], cse=p['cse'], trs=p['trs'], acres=p.get('acres')))
print('SF claims', len(sf_claims))

# ------------------------------------------------------------------ streams coloured by channel gradient
print('streams ...')
gr = rasterio.open(P + '/layers/channel_gradient_pct.tif'); gA = gr.read(1, masked=True)
H, W = gA.shape
def grad_at(x, y):
    c, r = ~gr.transform * (x, y); c, r = int(c), int(r)
    if r < 1 or c < 1 or r >= H - 1 or c >= W - 1: return np.nan
    w = gA[r - 1:r + 2, c - 1:c + 2].compressed()
    return float(np.median(w)) if w.size else np.nan
st = json.load(open(P + '/layers/streams_0p5km2.geojson'))
cls_lines = {0: [], 1: [], 2: [], 3: []}  # 0 <1%, 1 1-3%, 2 >=3%, 3 unknown
def cls(v): return 3 if not np.isfinite(v) else 0 if v < 1 else 1 if v < 3 else 2
for f in st['features']:
    g = shape(f['geometry'])
    parts = g.geoms if g.geom_type == 'MultiLineString' else [g]
    for ln in parts:
        xy = np.array(ln.coords)
        if len(xy) < 2: continue
        ux, uy = to_utm.transform(xy[:, 0], xy[:, 1])
        vals = np.array([grad_at(x, y) for x, y in zip(ux, uy)])
        # running median over ~15 vertices to mimic the 300 m window
        k = 7
        sm = np.array([np.nanmedian(vals[max(0, i - k):i + k + 1]) if np.isfinite(vals[max(0, i - k):i + k + 1]).any() else np.nan for i in range(len(vals))])
        cl = [cls(v) for v in sm]
        s0 = 0
        for i in range(1, len(cl) + 1):
            if i == len(cl) or cl[i] != cl[s0]:
                seg = xy[s0:min(i + 1, len(xy))]
                if len(seg) >= 2: cls_lines[cl[s0]].append(LineString(seg))
                s0 = i
streams_fc = []
labels = {0: 'channel gradient < 1 %', 1: 'channel gradient 1-3 %', 2: 'channel gradient >= 3 %', 3: 'gradient not computed'}
for c, ls in cls_lines.items():
    if not ls: continue
    mg_ = unary_union(ls)
    streams_fc.append(feat(geom_out(mg_, 0.00005, 5), c=c, label=labels[c]))
    print('stream class', c, len(ls), 'lines')
tot = sum(sum(l.length for l in v) for v in cls_lines.values())
pct = {c: round(100 * sum(l.length for l in v) / tot, 1) for c, v in cls_lines.items()}
print('stream length share by class (%)', pct)

# ------------------------------------------------------------------ terrace / bench patches
print('terraces ...')
tb = json.load(open(P + '/layers/terrace_bench_patches_ge1ha.geojson'))
terr = []
for f in tb['features']:
    p = f['properties']
    g = shape(f['geometry']).simplify(0.00005, preserve_topology=True)
    if g.is_empty: continue
    terr.append(feat(geom_out(g, 0, 5), id=p['patch_id'], ha=round(p['area_ha'], 2), hand=round(p['hand_median_m'], 1), cl=p['class']))
print('terrace patches', len(terr), Counter(f['properties']['cl'] for f in terr))

# ------------------------------------------------------------------ faults, lineaments, alteration
print('faults ...')
fa = json.load(open(P + '/layers/faults_igs.geojson'))
faults = [feat(geom_out(shape(f['geometry']), 0.00008, 5), name=f['properties'].get('name'), ft=f['properties'].get('ftype'), conf=f['properties'].get('conf'), src=f['properties'].get('src'), km=round(f['properties'].get('len_km') or 0, 2)) for f in fa['features']]
li = json.load(open(P + '/layers/dem_lineaments.geojson'))
lineaments = [feat(geom_out(shape(f['geometry']), 0, 5), km=round(f['properties']['length_m'] / 1000, 2), az=round(f['properties']['azimuth']), kind=f['properties']['kind']) for f in li['features']]
al = json.load(open(P + '/layers/alteration_anomalies.geojson'))
alt = [feat(geom_out(shape(f['geometry']).simplify(0.00002), 0, 5), k=f['properties'].get('kind')) for f in al['features']]
print(len(faults), len(lineaments), len(alt))

# ------------------------------------------------------------------ land status polygons
print('land ...')
LAND = []
for g, code in zip(sma_geoms, sma_codes):
    gg = g.simplify(0.0006, preserve_topology=True).buffer(0)
    if gg.is_empty: continue
    LAND.append(feat(geom_out(gg, 0, 4), code=code, label=SMA_LABEL[code]))
nf = json.load(open(P + '/raw/usfs_nfboundary.geojson'))
nfg = shape(nf['features'][0]['geometry']).intersection(EXT).simplify(0.0008)
wil = [feat(geom_out(g.intersection(EXT).simplify(0.0008), 0, 4), name=n) for n, g in wild_g if not g.intersection(EXT).is_empty]
nfb = feat(geom_out(nfg, 0, 4), name='Nez Perce-Clearwater National Forest (USFS boundary)')
mlrs = []
for f in claims['features']:
    p = f['properties']
    mlrs.append(feat(geom_out(shape(f['geometry']), 0.00002, 5), name=p.get('CSE_NAME'), type=p.get('BLM_PROD'), status=p.get('CSE_DISP'), cse=p.get('CSE_NR')))
print('mlrs', len(mlrs))

# ------------------------------------------------------------------ raster overlays (score + frontier) reprojected to lon/lat
print('rasters ...')
def overlay(tif, out, lo=0.35, hi=0.92):
    with rasterio.open(tif) as src:
        arr = src.read(1, masked=True).astype('float32')
        # MapLibre stretches image sources linearly in Web Mercator, so warp to EPSG:3857 (not 4326, which drifted ~15 m mid-image)
        dst_crs = 'EPSG:3857'
        tr, w, h = calculate_default_transform(src.crs, dst_crs, src.width, src.height, *src.bounds)
        dst = np.full((h, w), np.nan, dtype='float32')
        reproject(source=arr.filled(np.nan), destination=dst, src_transform=src.transform, src_crs=src.crs, dst_transform=tr, dst_crs=dst_crs, resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan)
        to_ll = Transformer.from_crs(3857, 4326, always_xy=True)
        west, north = to_ll.transform(*(tr * (0, 0))); east, south = to_ll.transform(*(tr * (w, h)))
    v = np.clip((dst - lo) / (hi - lo), 0, 1)
    # ramp: dark violet -> red -> orange -> yellow
    stops = np.array([[0, 60, 20, 110], [0.35, 190, 40, 90], [0.7, 245, 130, 40], [1.0, 255, 235, 90]], float)
    xs = stops[:, 0]; img = np.zeros((h, w, 4), np.uint8)
    for ch in range(3): img[..., ch] = np.interp(v, xs, stops[:, ch + 1])
    a = np.where(np.isfinite(dst) & (dst >= lo), 70 + 150 * v, 0)
    img[..., 3] = np.nan_to_num(a).astype(np.uint8)
    Image.fromarray(img, 'RGBA').save(out, optimize=True)
    return [west, south, east, north]
b1 = overlay(P + '/layers/placer_prospectivity_score.tif', A + '/img/score_full.png')
b2 = overlay(P + '/layers/placer_prospectivity_score_frontier_noF5.tif', A + '/img/score_frontier.png')
print('overlay bounds', b1, b2)
rasters = dict(full=dict(img='img/score_full.png', bounds=b1), frontier=dict(img='img/score_frontier.png', bounds=b2))

# ------------------------------------------------------------------ docs (markdown)
docs = []
for key, title, path in [('study', 'Placer prospectivity study (full report)', P + '/report.md'),
                         ('southfork', 'South Fork Clearwater: dredging rules, claims, old production', G + '/south_fork.md'),
                         ('history', 'Historical research summary', G + '/summary.md'),
                         ('geology', 'Geology of Elk City (MRDS list, rocks, faults)', GEO + '/report.md')]:
    docs.append(dict(key=key, title=title, md=open(path).read()))

core = dict(targets=targets, sites=site_list, others=others, leads=LEADS, districts=D, src=SRC, hist_note=HIST_NOTE,
            sf=dict(open=sf_open, closed=sf_closed, stretches=fc(stretches), mouths=mouths, delin=delin, harpster=sf['harpster']),
            tpolys=tpolys, rasters=rasters, studymaps=[[f'img/study_{n}.jpg', t] for n, t in STUDY_MAPS], stream_share=pct,
            counts=dict(terraces=len(terr), streams=sum(len(v) for v in cls_lines.values()), faults=len(faults), lineaments=len(lineaments), alteration=len(alt), mlrs=len(mlrs), sf_claims=len(sf_claims)))
write_js('core', 'core', core)
write_js('docs', 'docs', docs)
write_js('terraces', 'terraces', fc(terr))
write_js('streams', 'streams', fc(streams_fc))
write_js('structure', 'structure', dict(faults=fc(faults), lineaments=fc(lineaments)))
write_js('alteration', 'alteration', fc(alt))
write_js('land', 'land', dict(sma=fc(LAND), forest=feat(nfb['geometry']), wilderness=fc(wil)))
write_js('claims', 'claims', dict(mlrs=fc(mlrs), sf=fc(sf_claims)))
print('done')
