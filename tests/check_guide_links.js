// Посилання в тексті гайду застосунку (gText, index.html), 27.09.2026:
// банка й адреси — посилання; @автор — посилання; «@username»-приклад — ні; HTML у тексті — екранований.
const fs = require('fs');
const html = fs.readFileSync('miniapp/static/index.html', 'utf8');
const esc = html.match(/function esc\(s\) \{[\s\S]*?\n\}/);
const g = html.match(/const G_LINK_RE[\s\S]*?\nfunction gText\(s\) \{[\s\S]*?\n\}/);
if (!esc || !g) { console.error('esc або gText не знайдено'); process.exit(1); }
const gText = new Function(esc[0] + '\n' + g[0] + '\nreturn gText;')();

function assert(cond, msg) { if (!cond) { console.error('FAIL: ' + msg); process.exit(1); } }

const jar = gText('Банка автора в monobank: send.monobank.ua/jar/2YJRGLAtnP — будь-яка сума.');
assert(jar.includes('<a class="g-link" data-glink="https://send.monobank.ua/jar/2YJRGLAtnP">send.monobank.ua/jar/2YJRGLAtnP</a>'), jar);

const dot = gText('Деталі: https://telegra.ph/x-09-27.');
assert(dot.endsWith('</a>.') && dot.includes('data-glink="https://telegra.ph/x-09-27"'), 'крапка речення — не частина адреси: ' + dot);

const author = gText('Або просто напиши автору — @mc_ny.');
assert(author.includes('data-glink="https://t.me/mc_ny">@mc_ny</a>.'), author);

const example = gText('Постав собі @username у налаштуваннях.');
assert(!example.includes('<a'), 'приклад @username — не посилання: ' + example);

const evil = gText('<img src=x onerror=alert(1)> https://a.b/"x');
assert(!evil.includes('<img') && !evil.includes('"x"'), 'HTML у тексті екранується: ' + evil);

const card = gText('Інший банк — переказ на картку банки: 4874 1000 3375 5144.');
assert(!card.includes('<a'), 'номер картки лишається текстом');

console.log('посилання в гайді: ok');
