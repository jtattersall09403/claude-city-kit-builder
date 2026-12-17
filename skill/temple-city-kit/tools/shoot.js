// The four compass views used to compare with a 4-view reference.  node shoot.js <prefix> [extra query]
// Writes <prefix>_South.png ... (VIEWS env overrides the list).
const { chromium } = require('playwright');
const [,, out = 'renders/v', extra = ''] = process.argv;
const port = process.env.PORT || 8765;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 1000, height: 750 }, deviceScaleFactor: 1 });
  p.on('pageerror', e => console.log('pageerror:', e.message));
  for (const v of (process.env.VIEWS || 'South,East,West,North').split(',')) {
    await p.goto(`http://localhost:${port}/index.html?view=${v}&hideui=1${extra}`);
    await p.waitForFunction(() => window.__ready, null, { timeout: 900000 });
    await p.screenshot({ path: `${out}_${v}.png`, timeout: 900000 });
  }
  await b.close();
})();
