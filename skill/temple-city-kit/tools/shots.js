// One screenshot of the viewer.  node shots.js out.png "cam=x,y,z&tgt=x,y,z[&wx=0&pl=0&col=1]" [w h]
// cam/tgt in grid cells. Needs the viewer served on PORT (default 8765), see SKILL.md.
const { chromium } = require('playwright');
const [,, out, q, w = 1000, h = 750] = process.argv;
const port = process.env.PORT || 8765;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: +w, height: +h } });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  await p.goto(`http://localhost:${port}/index.html?hideui=1&${q}`);
  await p.waitForFunction(() => window.__ready, null, { timeout: 2400000 });   // software GL is slow
  await p.screenshot({ path: out, timeout: 900000 }); await b.close();
})();
