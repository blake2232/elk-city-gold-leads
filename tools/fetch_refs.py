#!/usr/bin/env python3
"""Fetch the independent location references that build.py uses to check and anchor points.
  tools/ref/gnis_elk.json          USGS GNIS (The National Map Gazetteer) names inside the map extent
  tools/ref/plss_sections.geojson  BLM CadNSDI PLSS sections inside the map extent (to test MRDS points
                                   against the township/range/section stated in their own records); surveyed
                                   sections (SN) plus protraction blocks (PB), which carry the section number
                                   where the township is unsurveyed or resurveyed
  tools/ref/igs_mines_elk.json     Idaho Geological Survey DD-1 'Mines and Prospects of Idaho' sites in the extent
                                   (ArcGIS Online GeoPackage item 8657bdc29f50474b8180cd3526c1826c); LocationType 1 = located
                                   to <= 1/4 mile, 0 = poorer. IGSID = the 'IMP' id that MRDS records cite (EC__11 -> EC0011)
  tools/ref/gnis2021_elk.json      USGS GNIS national file of 2021-08-25 (archived; still has the 'Mine' class taken
                                   from USGS 1:24,000 topographic maps, which the current GNIS no longer carries)
  tools/ref/epqs_checks.json       USGS 3DEP point elevations (EPQS) at candidate positions, compared with the elevation
                                   stated in the MRDS record
  tools/ref/deq_locations.json     Idaho DEQ Preliminary Assessment GPS positions, transcribed by hand with the quote
Run once (needs internet); build.py only reads the cached files.
"""
import json, os, urllib.request, urllib.parse
D = os.path.dirname(os.path.abspath(__file__)) + '/ref'; os.makedirs(D, exist_ok=True)
ENV = '-116.2,45.4,-115.0,46.15'
def get(url, q): return json.load(urllib.request.urlopen(url + '?' + urllib.parse.urlencode(q), timeout=120))
# GNIS
G = 'https://carto.nationalmap.gov/arcgis/rest/services/geonames/MapServer'
out = []
for l in get(G + '/layers', dict(f='json'))['layers']:
    if not l.get('fields') or l['id'] == 8: continue
    d = get(f"{G}/{l['id']}/query", dict(where='1=1', geometry=ENV, geometryType='esriGeometryEnvelope', inSR=4326, outSR=4326, spatialRel='esriSpatialRelIntersects', outFields='gaz_id,gaz_name,gaz_featureclass', f='json', resultRecordCount=5000))
    for f in d.get('features', []):
        g = f['geometry']; x = g.get('x', (g.get('points') or [[None]])[0][0]); y = g.get('y', (g.get('points') or [[None, None]])[0][1])
        a = f['attributes']; out.append(dict(id=a['gaz_id'], name=a['gaz_name'], cls=a['gaz_featureclass'], lon=round(x, 6), lat=round(y, 6)))
json.dump(sorted(out, key=lambda r: (r['name'], r['id'])), open(D + '/gnis_elk.json', 'w'), indent=0)
print('gnis', len(out))
# PLSS sections
P = 'https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer/2/query'
feats, off = [], 0
while True:
    d = get(P, dict(where="FRSTDIVTYP IN ('SN','PB')", geometry=ENV, geometryType='esriGeometryEnvelope', inSR=4326, outSR=4326, spatialRel='esriSpatialRelIntersects', outFields='PLSSID,FRSTDIVNO,FRSTDIVTYP', f='geojson', orderByFields='OBJECTID', resultOffset=off, resultRecordCount=1000, geometryPrecision=5))
    feats += d['features']
    if len(d['features']) < 1000: break
    off += 1000
for f in feats: f['properties'] = {'plss': f['properties']['PLSSID'], 'sec': f['properties']['FRSTDIVNO'], 'typ': f['properties']['FRSTDIVTYP']}; f.pop('id', None)
json.dump({'type': 'FeatureCollection', 'features': feats}, open(D + '/plss_sections.geojson', 'w'), separators=(',', ':'))
print('plss sections', len(feats))

# IGS DD-1 mines (GeoPackage on ArcGIS Online)
import sqlite3, tempfile, zipfile, io, csv
gp = tempfile.mktemp(suffix='.gpkg')
open(gp, 'wb').write(urllib.request.urlopen('https://www.arcgis.com/sharing/rest/content/items/8657bdc29f50474b8180cd3526c1826c/data', timeout=300).read())
c = sqlite3.connect(gp); cols = [r[1] for r in c.execute('pragma table_info(Mines)')]
keep = ['IGSID', 'NameList', 'CommodityList', 'WGS84lon', 'WGS84lat', 'plss', 'MiningDistrict', 'Placer', 'LocationType', 'q24k']
rows = [{k: d[k] for k in keep} for d in (dict(zip(cols, r)) for r in c.execute('select * from Mines where WGS84lon between -116.2 and -115.0 and WGS84lat between 45.4 and 46.15'))]
json.dump(rows, open(D + '/igs_mines_elk.json', 'w'), indent=0); print('igs', len(rows))
# GNIS 2021 archived national file (Idaho), all classes inside the extent
z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen('https://prd-tnm.s3.amazonaws.com/StagedProducts/GeographicNames/Archive/MainDomestic/AllStates.zip', timeout=600).read()))
out = []
for r in csv.DictReader(io.TextIOWrapper(z.open('ID_Features_20210825.txt'), encoding='utf-8-sig'), delimiter='|'):
    try: lat, lon = float(r['PRIM_LAT_DEC']), float(r['PRIM_LONG_DEC'])
    except ValueError: continue
    if -116.2 < lon < -115.0 and 45.4 < lat < 46.15:
        out.append(dict(id=r['FEATURE_ID'], name=r['FEATURE_NAME'], cls=r['FEATURE_CLASS'], lat=lat, lon=lon, map=r['MAP_NAME']))
json.dump(out, open(D + '/gnis2021_elk.json', 'w'), indent=0); print('gnis2021', len(out))
# EPQS elevations at the candidate positions build.py compares with the record elevation
PTS = json.load(open(D + '/epqs_checks.json'))
for p in PTS['points']:
    p['elev_m'] = round(float(json.load(urllib.request.urlopen(f"https://epqs.nationalmap.gov/v1/json?x={p['lon']}&y={p['lat']}&wkid=4326&units=Meters&includeDate=false", timeout=60))['value']))
json.dump(PTS, open(D + '/epqs_checks.json', 'w'), indent=1); print('epqs', len(PTS['points']))
