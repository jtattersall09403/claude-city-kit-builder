// Screenshot the walkable viewer (a folder made by make_viewer.py).  Serve it first:  python3 -m http.server 8766 -d <folder>
//   node shot.js out.png "cell=shrine&cut=all&cam=x,y,z&tgt=x,y,z" [w h] [port]
// cam/tgt are in Skyrim units in the cell's own frame; cut=<level> removes everything above that
// level's floor+walls (cutaway from above), cut=all keeps the roof on (camera must be inside).
const { chromium } = require('playwright');
const [,, out, q = '', w = 1100, h = 760, port = 8766] = process.argv;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  p.on('console', m => { if (m.type() === 'error') console.log('console:', m.text()); });
  await p.goto(`http://localhost:${port}/index.html?hideui=1&${q}`);
  await p.waitForFunction(() => window.__ready, null, { timeout: 180000 });
  await p.screenshot({ path: out }); await b.close();
})();
