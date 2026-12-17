// Screenshot kit pieces close up, clay or textured, with assets/viewer/piece.html.
//   node piece_shot.js <out.png> "<query>" [w h] [--kit <kit dir>] [--tex <texture dir>]
// Serves piece.html and lib/ from assets/viewer, kit/ from the kit folder (default assets/kit) and
// tex/ from the material textures (default assets/textures). Query: see piece.html, e.g.
//   "p=MKI_WallTimber,MKI_WallDoorTimber&game=1&clay=1&cam=0,260,150&tgt=0,0,140"
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');
const args = process.argv.slice(2), opt = {};
for (const k of ['--kit', '--tex']) { const i = args.indexOf(k); if (i >= 0) { opt[k] = args[i + 1]; args.splice(i, 2); } }
const [out, q = '', w = 1400, h = 900] = args;
const A = path.join(__dirname, '..', 'assets');
const ROOTS = [['/kit/', opt['--kit'] || path.join(A, 'kit')], ['/tex/', opt['--tex'] || path.join(A, 'textures')],
               ['/', path.join(A, 'viewer')]];
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png',
                '.glb': 'model/gltf-binary', '.webp': 'image/webp', '.jpg': 'image/jpeg' };
const srv = http.createServer((req, res) => {
  const u = decodeURIComponent(req.url.split('?')[0]), [pre, root] = ROOTS.find(([p]) => u.startsWith(p));
  const f = path.join(root, u.slice(pre.length));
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
