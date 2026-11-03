import { chromium } from 'playwright';
const base = 'http://localhost:8877/index.html';
const b = await chromium.launch({ args: ['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--enable-unsafe-swiftshader'] });
const c = await b.newContext({ viewport: { width: 1280, height: 800 } });
const p = await c.newPage();
const errs = [];
p.on('console', m => { if (['error','warning'].includes(m.type())) errs.push(m.type()+': '+m.text().slice(0,250)); });
p.on('pageerror', e => errs.push('PAGEERR '+e.message));
p.on('requestfailed', r => { if (!/arcgisonline|nationalmap/.test(r.url())) errs.push('REQFAIL '+r.url()); });
p.on('response', r => { if (r.status()>=400 && !/arcgisonline|nationalmap/.test(r.url())) errs.push('HTTP '+r.status()+' '+r.url()); });
await p.goto(base+'?nointro=1', { waitUntil: 'load' });
await p.waitForFunction(() => window.ECG_READY, null, { timeout: 60000 });
const ids = await p.evaluate(async () => {
  const E = window.ECG; const all = E.LAYERS.filter(l => l.id);
  for (const l of all) await E.toggleLayer(l.id, true);
  await new Promise(r => setTimeout(r, 4000));
  const out = [];
  for (const l of all) {
    if (l.dom) { out.push([l.id,'dom',document.querySelectorAll('.mk').length]); continue; }
    for (const lid of l.ids) out.push([lid, E.map.getLayer(lid) ? E.map.getLayoutProperty(lid,'visibility') : 'MISSING']);
  }
  return out;
});
console.log(JSON.stringify(ids));
// rendered counts at full view
await p.evaluate(() => window.ECG.map.fitBounds([[-115.575,45.68],[-115.233,45.919]], {duration:0}));
await p.waitForTimeout(5000);
const rendered = await p.evaluate(() => { const m = window.ECG.map; const r = {}; for (const l of window.ECG.LAYERS.filter(x=>x.id&&x.ids)) for (const lid of l.ids) { if (!m.getLayer(lid)) continue; try { r[lid] = m.queryRenderedFeatures({ layers: [lid] }).length; } catch(e){ r[lid]='err '+e.message; } } return r; });
console.log(JSON.stringify(rendered));
console.log('--- errors/warnings ---'); console.log(errs.join('\n') || 'none');
await b.close();
