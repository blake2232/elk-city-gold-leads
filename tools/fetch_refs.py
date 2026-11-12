#!/usr/bin/env python3
"""Fetch the independent location references that build.py uses to check and anchor points.
  tools/ref/gnis_elk.json          USGS GNIS (The National Map Gazetteer) names inside the map extent
  tools/ref/plss_sections.geojson  BLM CadNSDI PLSS sections inside the map extent (to test MRDS points
                                   against the township/range/section stated in their own records)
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
    d = get(P, dict(where="FRSTDIVTYP='SN'", geometry=ENV, geometryType='esriGeometryEnvelope', inSR=4326, outSR=4326, spatialRel='esriSpatialRelIntersects', outFields='PLSSID,FRSTDIVNO', f='geojson', orderByFields='OBJECTID', resultOffset=off, resultRecordCount=1000, geometryPrecision=5))
    feats += d['features']
    if len(d['features']) < 1000: break
    off += 1000
for f in feats: f['properties'] = {'plss': f['properties']['PLSSID'], 'sec': f['properties']['FRSTDIVNO']}; f.pop('id', None)
json.dump({'type': 'FeatureCollection', 'features': feats}, open(D + '/plss_sections.geojson', 'w'), separators=(',', ':'))
print('plss sections', len(feats))
