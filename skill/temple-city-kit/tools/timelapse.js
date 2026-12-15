// Timelapse of a place being built, one kit reference per frame, then moss and plants growing in.
//   PORT=8765 node timelapse.js <frames_dir> [width height] [from to]
// then: ffmpeg -framerate 30 -i <frames_dir>/f%05d.jpg -c:v libx264 -pix_fmt yuv420p -crf 20 out.mp4
// Needs the place's viewer served on PORT (see SKILL.md). One headless page renders every frame
// (no reloads), so the cost is load once + one render per frame.
const { chromium } = require('playwright');
const fs = require('fs');
const [,, dir, w = 1280, h = 720, from = 0, to = 1e9] = process.argv;
const port = process.env.PORT || 8765;
(async () => {
  fs.mkdirSync(dir, { recursive: true });
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: +w, height: +h } });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  await p.goto(`http://localhost:${port}/index.html?hideui=1&tl=1`);
  await p.waitForFunction(() => window.__ready && window.__tl, null, { timeout: 900000 });
  const n = await p.evaluate(() => window.__tl.frames);
  const t0 = Date.now();
  for (let f = +from; f <= Math.min(n, +to); f++) {
    const url = await p.evaluate(f => window.__tl.frame(f), f);
    fs.writeFileSync(`${dir}/f${String(f).padStart(5, '0')}.jpg`, Buffer.from(url.split(',')[1], 'base64'));
    if (f % 50 === 0) console.log(`frame ${f}/${n}  ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
  await b.close();
})();
