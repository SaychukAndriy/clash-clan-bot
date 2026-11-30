// Перевіряємо саме поведінку api(): шлюзовий збій перечікується, решта — ні;
// і кеш відповідей у браузері (stale-while-revalidate) — див. index.html.
const fs = require('fs');
const html = fs.readFileSync('miniapp/static/index.html', 'utf8');
const m = html.match(/const GATEWAY_CODES[\s\S]*?\nasync function apiNet[\s\S]*?\n\}/);
if (!m) { console.error('функцію api не знайдено'); process.exit(1); }

function assert(cond, msg) { if (!cond) { console.error('FAIL: ' + msg); process.exit(1); } }

let calls = [];
let plan = [];
const fetchStub = async (url, o) => {
  calls.push([url, (o && o.method) || 'GET', (o && o.headers && o.headers['x-fresh']) || '']);
  const step = plan.shift();
  if (step instanceof Error) throw step;
  const body = step.body || { detail: 'boom' };
  return {
    ok: step.status === 200,
    status: step.status,
    statusText: 'S' + step.status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
};

// Пам'ять браузера — у звичайному об'єкті.
const store = {};
const localStorageStub = {
  get length() { return Object.keys(store).length; },
  key: i => Object.keys(store)[i],
  getItem: k => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: k => { delete store[k]; },
};

// api() позначає час останньої вдалої відповіді — на ній тримається підпис
// свіжості в шапці. Підставляємо лічильник замість малювання.
let freshCalls = 0;
const updateFresh = () => { freshCalls++; };
const env = { renderToken: 1, repaints: 0, hash: '#roster' };
const factory = new Function(
  'initData', 'chatId', 'fetch', 'updateFresh', 'tg', 'localStorage', 'env',
  'let renderToken = env.renderToken; let dataAt = 0;'
  + 'const t = k => k; const currentTab = () => "roster";'
  + 'const go = () => { env.repaints++; };'
  + 'const location = { get hash() { return env.hash; } };'
  + 'const document = { querySelector: () => null, activeElement: null };'
  + 'const window = { scrollY: 0, scrollTo: () => {} };'
  + 'const requestAnimationFrame = f => f();'
  + m[0]
  + '; return { api, swrMem, setBypass: v => { bypassCache = v; }, bump: () => { renderToken++; },'
  + ' age: (u, ms) => { const e = swrMem.get(u); if (e) e.t -= ms; } };');
const T = factory('', '-100', fetchStub, updateFresh, null, localStorageStub, env);
const api = T.api;
const tick = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  // 1. Два шлюзові збої поспіль — далі успіх. Людина нічого не бачить.
  calls = []; plan = [{status:502},{status:502},{status:200, body:{ok:true}}];
  freshCalls = 0;
  const r1 = await api('/api/a');
  assert(r1.ok === true, 'мав повернути дані');
  assert(calls.length === 3, 'спроб: ' + calls.length);
  assert(freshCalls === 1, 'свіжість позначено разів: ' + freshCalls);

  // 2. 401 не повторюємо — від повтору він не виправиться.
  calls = []; plan = [{status:401, body:{detail:'Немає доступу'}}];
  let err = null;
  freshCalls = 0;
  try { await api('/api/b'); } catch (e) { err = e; }
  assert(err && err.message === 'Немає доступу' && err.status === 401, 'помилка: ' + err);
  assert(calls.length === 1, 'зайві спроби: ' + calls.length);
  assert(freshCalls === 0, 'свіжість позначено на помилці');

  // 3. POST не повторюємо навіть на 502: заявку двічі слати не можна.
  calls = []; plan = [{status:502}];
  err = null;
  try { await api('/api/c', {method:'POST', body:'{}'}); } catch (e) { err = e.message; }
  assert(err !== null, 'мала бути помилка');
  assert(calls.length === 1, 'POST повторився: ' + calls.length);

  // 4. Якщо шлюз лежить довго — здаємось, але лише після всіх спроб.
  calls = []; plan = [{status:502},{status:502},{status:502},{status:502}];
  err = null;
  try { await api('/api/d'); } catch (e) { err = e.message; }
  assert(err !== null && calls.length === 4, 'спроб: ' + calls.length);

  // --- Кеш у браузері --------------------------------------------------------
  // 5. Друге відкриття — з пам'яті, без мережі.
  calls = []; plan = [{status:200, body:{v:1}}];
  const a1 = await api('/api/roster');
  const a2 = await api('/api/roster');
  assert(a1.v === 1 && a2.v === 1 && calls.length === 1, 'друге відкриття пішло в мережу');
  assert(a1 !== a2, 'вкладки мають отримувати окремі копії даних');
  assert(Object.keys(store).some(k => k.startsWith('swr1:dev:/api/roster')), 'не лягло в localStorage');

  // 6. Старше за 15 с — показуємо збережене одразу, свіже питаємо у фоні й
  //    перемальовуємо лише якщо змінилось.
  T.age('/api/roster?chat_id=-100', 20000);
  calls = []; plan = [{status:200, body:{v:2}}];
  const a3 = await api('/api/roster');
  assert(a3.v === 1, 'мало показати збережене одразу');
  await tick(120);
  assert(calls.length === 1, 'фонового запиту не було');
  assert(env.repaints === 1, 'нові дані не перемалювали вкладку');
  const a4 = await api('/api/roster');
  assert(a4.v === 2 && calls.length === 1, 'свіже не лягло в кеш');

  // 7. «Оновити» — повз кеш, з x-fresh.
  T.setBypass(true);
  calls = []; plan = [{status:200, body:{v:3}}];
  const a5 = await api('/api/roster');
  T.setBypass(false);
  assert(a5.v === 3 && calls.length === 1 && calls[0][2] === '1', '«оновити» віддало з кешу');

  // 8. POST скидає весь кеш — і пам'ять, і localStorage.
  calls = []; plan = [{status:200, body:{ok:true}}];
  await api('/api/settings', {method:'POST', body:'{}'});
  assert(T.swrMem.size === 0, 'POST не скинув пам\'ять');
  assert(!Object.keys(store).some(k => k.startsWith('swr1:')), 'POST не скинув localStorage');

  // 9. Фонове 403 — запис видаляємо (роль могли забрати).
  calls = []; plan = [{status:200, body:{v:1}}];
  await api('/api/race');
  T.age('/api/race?chat_id=-100', 20000);
  plan = [{status:403, body:{detail:'no'}}];
  await api('/api/race');
  await tick(120);
  assert(!T.swrMem.has('/api/race?chat_id=-100'), '403 не видалив запис');

  // 10. /api/me не кешується: від нього залежить роль.
  calls = []; plan = [{status:200, body:{is_staff:true}}, {status:200, body:{is_staff:false}}];
  await api('/api/me');
  const me2 = await api('/api/me');
  assert(calls.length === 2 && me2.is_staff === false, '/api/me узято з кешу');

  console.log('повтори запитів і кеш у браузері: усі перевірки пройдено');
})();
