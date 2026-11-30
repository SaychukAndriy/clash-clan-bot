// Знімки екранів застосунку без рук (12.10.2026): headless Chrome через DevTools Protocol, без жодних
// бібліотек (Node ≥ 22 має WebSocket). Для новин каналу й гайда: застосунок відкривається на локальному
// прев'ю (miniapp_preview_db.json — вигадані ніки), скрипт `setup` доводить екран до потрібного стану й
// позначає елементи для рамки атрибутом data-shot="1", «2»…; ми знімаємо PNG і координати цих елементів.
//
//   node scripts/shoot.mjs <specs.json> <тека_виходу> [http://127.0.0.1:8099]
//
// specs.json: [{"name": "set-share", "url": "/?chat_id=…&tab=decks", "setup": "JS (може бути async)", "wait": 1500}]
// На виході: <name>.png і <name>.json ({"w", "h", "dpr", "marks": [[x, y, w, h], …]} у CSS-пікселях).
import { spawn } from 'node:child_process';
import { readFileSync, writeFileSync, mkdtempSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [specPath, outDir, base = 'http://127.0.0.1:8099'] = process.argv.slice(2);
const specs = JSON.parse(readFileSync(specPath, 'utf8'));
const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find(p => existsSync(p));
const PORT = 9333;
const W = 390, H = 844, DPR = 2;
const sleep = ms => new Promise(r => setTimeout(r, ms));

const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`, '--no-first-run',
  '--hide-scrollbars', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'shoot-'))}`, 'about:blank'], { stdio: 'ignore' });

async function target() {
  for (let i = 0; i < 50; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find(t => t.type === 'page');
      if (page) return page.webSocketDebuggerUrl;
    } catch (e) { /* Chrome ще стартує */ }
    await sleep(200);
  }
  throw new Error('Chrome не відповів');
}

const ws = new WebSocket(await target());
await new Promise(r => ws.addEventListener('open', r, { once: true }));
let seq = 0;
const pending = new Map();
ws.addEventListener('message', ev => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
});
const cdp = (method, params = {}) => new Promise((res, rej) => {
  const id = ++seq;
  pending.set(id, m => (m.error ? rej(new Error(method + ': ' + m.error.message)) : res(m.result)));
  ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async expr => {
  const r = await cdp('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || 'JS error');
  return r.result.value;
};

await cdp('Page.enable');
await cdp('Runtime.enable');
await cdp('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: DPR, mobile: true });
await cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] });

try {
  for (const s of specs) {
    await cdp('Page.navigate', { url: base + s.url });
    await sleep(s.load || 2500);
    if (s.setup) await evaluate(`(async () => { ${s.setup} })()`);
    await sleep(s.wait || 1200);
    // Вітальні й інші шторки (свіжий профіль браузера бачить «Вітаю в CR Clan Helper») — геть, якщо кадр
    // не про шторку: інакше вони закривають те, що обводимо.
    if (!s.keepSheets) await evaluate(`document.querySelectorAll('.sheet-bg, .tour-mask, .tour-hole, .tour-card').forEach(x => x.remove()); try { localStorage.setItem('tour_off_v1', '1'); } catch (e) {} 1`);
    await sleep(300);
    const marks = await evaluate(`[...document.querySelectorAll('[data-shot]')]
      .sort((a, b) => a.dataset.shot.localeCompare(b.dataset.shot))
      .map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })`);
    const shot = await cdp('Page.captureScreenshot', { format: 'png' });
    writeFileSync(join(outDir, s.name + '.png'), Buffer.from(shot.data, 'base64'));
    writeFileSync(join(outDir, s.name + '.json'), JSON.stringify({ w: W, h: H, dpr: DPR, marks }));
    console.log('ok', s.name, marks.length, 'позначок');
  }
} finally {
  ws.close();
  chrome.kill();
}
