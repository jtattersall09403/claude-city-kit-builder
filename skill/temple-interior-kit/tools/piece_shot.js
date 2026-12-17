// Screenshot kit pieces close up, clay or textured, with assets/viewer/piece.html.
//   node piece_shot.js <served dir> <out.png> "<query>" [w h]
// <served dir> must hold piece.html + lib/ (from assets/viewer), kit/ (meshes + materials.json)
// and tex/ (maps); make_viewer.py --review builds one. Query: see piece.html, e.g.
//   "p=MKI_WallTimber,MKI_WallDoorTimber&clay=1&cam=0,-260,150&tgt=0,0,140"
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');
const [,, dir, out, q = '', w = 1400, h = 900] = process.argv;
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png',
                '.glb': 'model/gltf-binary', '.webp': 'image/webp', '.jpg': 'image/jpeg' };
const srv = http.createServer((req, res) => {
  const f = path.join(dir, decodeURIComponent(req.url.split('?')[0]));
  fs.readFile(f, (e, b) => { if (e) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' }); res.end(b); });
}).listen(0, async () => {
  const port = srv.address().port;
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  await p.goto(`http://localhost:${port}/piece.html?${q}`);
  await p.waitForFunction(() => window.__ready, null, { timeout: 600000 });
  console.log(out, 'tris', await p.evaluate(() => window.__tris));
  await p.screenshot({ path: out }); await b.close(); srv.close();
});
