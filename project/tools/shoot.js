// usage: node tools/shoot.js outprefix [extra query]
const { chromium } = require('playwright');
const [,, out = 'renders/v', extra = ''] = process.argv;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 1000, height: 750 }, deviceScaleFactor: 1 });
  p.on('console', m => { if (m.type() === 'error') console.log('console:', m.text()); });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  for (const v of (process.env.VIEWS || 'South,East,West,North').split(',')) {
    await p.goto(`http://localhost:8765/index.html?view=${v}&hideui=1${extra}`);
    await p.waitForFunction(() => window.__ready, null, { timeout: 120000 });
    await p.screenshot({ path: `${out}_${v}.png` });
  }
  await b.close();
})();
