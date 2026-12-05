# Elk City Gold Leads

A static, mobile-friendly map of **desk research** on gold around Elk City, Idaho County, Idaho. It is modeled on the Oregon Gold apps.

**Live app:** https://blake2232.github.io/elk-city-gold-leads/

Repo: https://github.com/blake2232/elk-city-gold-leads (served by GitHub Pages from `main`, root). It is a plain static site.

## What is in it
- **Ranked placer target reaches** (15): ranks 1–10 from the full model, ranks 11–15 "frontier" analogues. Each popup has the score, the F1–F7 factor bars, the "why it scores high" text, the lidar read, the land and claims context, the caveat and a 1 m lidar chip.
- Target reach polygons, score and frontier heat-maps, 327 terrace/bench patches (≥ 1 ha, by height above drainage), streams coloured by channel gradient (low-gradient < 1 % highlighted).
- 278 USGS MRDS gold sites (clustered, with historical notes where the sources give them) and 14 non-gold MRDS records.
- 8 "overlooked leads" from the old USGS/USBM/IGS reports.
- 8 districts with cited history: Elk City, American River, Red River, Crooked River/Orogrande, Newsome, Dixie, Buffalo Hump, Tenmile.
- South Fork Clearwater: open and closed dredge reaches, 5 ranked stretches, 11 tributary mouths, 14 delineated 2024 reaches, 151 corridor claims.
- Land status: BLM SMA (USFS / BLM / State / Private-or-unknown), Nez Perce–Clearwater NF boundary, wilderness, 1,576 BLM MLRS claim polygons.
- Geology: 449 faults, 33 DEM lineaments, 4,216 Sentinel-2 iron/clay anomaly polygons.
- In-app documents: study report, South Fork write-up, history summary, geology report. Six study figures.
- Rules tab: caveats, Idaho salmon-stream and suction-dredge rules (cited), terms, known gaps. A first-visit disclaimer is shown.

## Run
```
python3 -m http.server 8000
# open http://localhost:8000/
```
It needs http (not file://) for fonts and data scripts. Basemaps and shaded relief need internet; all project data is bundled.

Basemaps: Dark and Topo (Esri), **Satellite** (Esri World Imagery, native to zoom 19 around Elk City; the map overzooms one step to 20). **Clarity** (older Esri World Imagery Clarity snapshot, native to zoom 18; often crisper, sometimes still snowy). **Hybrid** (Esri imagery plus place and road names). USGS Imagery Only tiles stop at zoom 16 here, and USGS NAIP Plus exportImage was too unreliable (blank tiles on 502/504) to ship as a basemap. Google imagery is not used (terms do not allow it as a free basemap).

URL options: `?nointro=1`, `?base=sat` (also `clarity|hybrid|topo|dark`), `?on=sma,mlrs`, `?off=terr`, `?shot=target&n=1` (also `layers|leads|history|district&id=red-river|rules`).

## Rebuild the data bundle
`build.py` reads the Elk City folders in `/workspace` (`elk-city-prospect`, `elk_city_gold`, `elk-city-geology`) and the statewide Idaho BLM SMA data, and writes `data/*.js` and `img/`.
Needs shapely, rasterio, pyproj, Pillow. Then `python3 build.py`.

`tools/fetch_refs.py` caches the independent location references in `tools/ref/`: USGS GNIS names (current and the 2021 file that still has topo-map mine labels), BLM PLSS sections and protraction blocks, the Idaho Geological Survey DD-1 mines database, USGS 3DEP elevations at candidate spots, and Idaho DEQ Preliminary Assessment GPS positions (`deq_locations.json`, transcribed with the quote). build.py uses them to anchor every hand-placed marker and to check and place MRDS points.

## Location checks (Nov 2026)
- District markers and old-report leads are no longer typed coordinates. Each is anchored by name or ID to a USGS GNIS feature or an MRDS record, and the anchor is shown in its popup. The Crooked River (IC-7023) and upper Newsome Creek leads also draw their reach on the NHD stream line.
- Each MRDS point is tested against the PLSS section in its own record and its own "N mi DIR of TOWN" text. Every record that fails (55) has a decision in `RELOC` in build.py. It goes to an Idaho DEQ field GPS fix, a USGS topo-map mine label, or an IGS DD-1 site located to within 1/4 mile. If none of those exist, it goes to the centre of its own PLSS section when another source agrees (written location, IGS, or record elevation). It stays at the MRDS point only when the record's PLSS is a township-level placeholder or a mis-keyed township and IGS agrees. Each popup shows "Located by" and "Why here". `tools/relocations.json` lists every move.
- A second pass moves 11 more records that passed the checks but sit more than 800 m from the IGS or topo position of the same mine inside their own section (`tools/refinements.json`).
- The 6 district-level MRDS records sit on their district marker and are listed in its popup, not drawn as mine pins.
- The score and frontier overlays are warped to Web Mercator, which removes a drift of about 15 m mid-image.

## Verify
`tools/verify_layers.mjs` toggles every layer on and reports console errors (Playwright). `tools/take_shots.mjs` regenerates `shots/`.

## Honest caveats
- Screening only. No grade, tonnage or production data exist for any target.
- Most high scores are historic workings. The realistic play is brownfield benches and paleochannels.
- Suction dredging is closed on all South Fork tributaries and below Harpster Bridge. Check the current IDWR/DEQ/USFS rules, and whether anything changed for 2027.
- Land status is generalized. "Private / unknown" is not confirmed private. MLRS polygons are PLSS-approximate. District markers sit at a GNIS town or stream mouth, not a surveyed district centre. One MRDS record (Red River Rock Quarry) is still approximate: no source agrees with either its point or its section. 10 kept records carry a "Low precision" badge because USGS rates them to +/-5 to 10 km.

Basemaps © Esri and contributors. Data sources are listed in the app (Rules and History tabs).
