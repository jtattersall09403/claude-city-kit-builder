// node tools/shots.js out.png "cam=..&tgt=.." [w h]
const { chromium } = require('playwright');
const [,, out, q, w = 1000, h = 750] = process.argv;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: +w, height: +h } });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  await p.goto(`http://localhost:8765/index.html?hideui=1&${q}`);
  await p.waitForFunction(() => window.__ready, null, { timeout: 600000 });
  await p.screenshot({ path: out, timeout: 900000 }); await b.close();
})();
