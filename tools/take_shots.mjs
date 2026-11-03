import { chromium } from 'playwright';
const b = await chromium.launch({ args: ['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--enable-unsafe-swiftshader'] });
const errs = [];
async function shot(name, qs, w, h, wait=7000, act) {
  const c = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2, isMobile: w<700, hasTouch: w<700 });
  const p = await c.newPage();
  p.on('console', m => { if (['error'].includes(m.type())) errs.push(name+' '+m.type()+': '+m.text().slice(0,250)); });
  p.on('pageerror', e => errs.push(name+' PAGEERR '+e.message));
  await p.goto('http://localhost:8877/index.html?'+qs, { waitUntil: 'load' });
  await p.waitForFunction(() => window.ECG_READY, null, { timeout: 60000 });
  await p.waitForTimeout(wait);
  if (act) await act(p);
  await p.screenshot({ path: '/workspace/elk_city_app/shots/'+name+'.png' });
  await c.close();
}
await shot('01_overview_desktop', 'nointro=1', 1280, 800);
await shot('02_target_popup_desktop', 'nointro=1&shot=target&n=1', 1280, 800, 8000);
await shot('03_mobile_target', 'nointro=1&shot=target&n=3', 390, 844, 8000);
await shot('04_mobile_overview', 'nointro=1', 390, 844);
await shot('05_history_desktop', 'nointro=1&shot=district&id=red-river', 1280, 800, 6000);
await shot('06_layers_mobile', 'nointro=1&shot=layers', 390, 844, 5000);
await shot('07_rules_desktop', 'nointro=1&shot=rules', 1280, 800, 5000);
await shot('08_intro_mobile', '', 390, 844, 4000);
console.log(errs.join('\n') || 'no console errors');
await b.close();
