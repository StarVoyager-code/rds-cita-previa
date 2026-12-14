import fs from 'node:fs';
import path from 'node:path';

const CDP = 'http://127.0.0.1:9333';
const BASE = 'http://127.0.0.1:8123';
const OUT = path.join(process.cwd(), 'assets', 'screenshots');
fs.mkdirSync(OUT, { recursive: true });

const targets = await (await fetch(`${CDP}/json/list`)).json();
const target = targets.find((item) => item.type === 'page') || targets[0];
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  ws.addEventListener('open', resolve, { once: true });
  ws.addEventListener('error', reject, { once: true });
});

let nextId = 0;
const pending = new Map();
ws.addEventListener('message', (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(JSON.stringify(message.error)));
    else resolve(message.result);
  }
});
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++nextId;
  pending.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function evaluate(expression) {
  const result = await send('Runtime.evaluate', {
    expression, returnByValue: true, awaitPromise: true,
  });
  if (result.exceptionDetails) {
    throw new Error('evaluate failed: ' + JSON.stringify(result.exceptionDetails));
  }
  return result.result.value;
}

async function shot(name) {
  const result = await send('Page.captureScreenshot', { format: 'png' });
  const target = path.join(OUT, name);
  fs.writeFileSync(target, Buffer.from(result.data, 'base64'));
  console.log('saved', name, fs.statSync(target).size + 'B');
}

async function waitFor(expression, timeout = 15000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (await evaluate(expression)) return true;
    await sleep(150);
  }
  throw new Error('timeout waiting for: ' + expression);
}

const fill = (values) => evaluate(`(() => {
  const values = ${JSON.stringify(values)};
  for (const [id, value] of Object.entries(values)) {
    const el = document.getElementById(id);
    if (!el) throw new Error('missing #' + id);
    const proto = Object.getPrototypeOf(el);
    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(el, value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  return true;
})()`);

const click = (selector) => evaluate(`(() => {
  const el = document.querySelector(${JSON.stringify(selector)});
  if (!el) throw new Error('missing ' + ${JSON.stringify(selector)});
  el.click();
  return true;
})()`);

const setViewport = (width, height, mobile = false) => send('Emulation.setDeviceMetricsOverride', {
  width, height, deviceScaleFactor: 1, mobile,
});
const setLang = (lang) => click(`#langs button[lang="${lang}"]`);

await send('Page.enable');
await send('Runtime.enable');
await setViewport(1440, 1000);
await send('Page.navigate', { url: BASE + '/' });
await sleep(1500);
await waitFor(`document.getElementById('city').options.length > 0`);
// The headless browser reports zh as the preferred language; make the
// Spanish screenshots actually Spanish instead of trusting the default.
await waitFor(`!!document.querySelector('#langs button[lang="es"]')`);
await click('#langs button[lang="es"]');
await waitFor(`document.documentElement.lang === 'es'`);
await sleep(600);
await shot('01-form-es-desktop.png');

// Happy path, step 1: fill once.
await fill({
  alias: 'Lince-01', birth_year: '1990', city: 'Madrid',
  specialty: 'Cardiología', insurance: 'ALFA-1001', window_days: '7',
});
await sleep(300);
await shot('02-form-filled-es.png');

// Step 2: match.
await click('#submit');
await waitFor(`!document.getElementById('view-slots').hidden`);
await sleep(400);
await shot('03-slots-es.png');

// Step 3: choose a slot, review, confirm.
await click('#slots li button');
await waitFor(`!document.getElementById('view-confirm').hidden`);
await sleep(300);
await shot('04-confirm-step-es.png');
await click('#confirm-booking');
await waitFor(`!document.getElementById('view-done').hidden`);
await sleep(400);
await shot('05-confirmed-es.png');

// Chinese UI, both the result and the form.
await setLang('zh');
await sleep(800);
await shot('06-confirmed-zh.png');
await click('#restart');
await waitFor(`!document.getElementById('view-form').hidden`);
await sleep(600);
await shot('07-form-zh.png');

// Back to Spanish for the failure paths.
await setLang('es');
await waitFor(`document.documentElement.lang === 'es'`);
await sleep(600);

// Failure 1: expired policy (in Spanish).
await fill({
  alias: 'Lince-02', birth_year: '1990', city: 'Madrid',
  specialty: 'Cardiología', insurance: 'BETA-2002', window_days: '7',
});
await click('#submit');
await waitFor(`!document.getElementById('banner').hidden && document.getElementById('banner').textContent.includes('no está en vigor')`);
await sleep(300);
await shot('08-error-expired-es.png');

// Failure 2: no slot in window (Genética Clínica only exists from day 11).
await fill({
  alias: 'Lince-03', birth_year: '1990', city: 'Madrid',
  specialty: 'Genética Clínica', insurance: 'ALFA-1001', window_days: '3',
});
await click('#submit');
await waitFor(`!document.getElementById('banner').hidden && document.getElementById('banner').textContent.includes('No hay huecos')`);
await sleep(300);
await shot('09-error-no-slots-es.png');

// Failure 3: hospital refuses the insurer (Rehabilitación is Altamira-only).
await fill({
  alias: 'Lince-04', birth_year: '1990', city: 'Madrid',
  specialty: 'Rehabilitación', insurance: 'GAMMA-3001', window_days: '7',
});
await click('#submit');
await waitFor(`!document.getElementById('banner').hidden && document.getElementById('banner').textContent.includes('no trabaja con')`);
await sleep(300);
await shot('10-error-hospital-refuses-es.png');

// Accessibility panel, open on the (empty) form.
await click('#a11y-toggle');
await sleep(500);
await shot('11-a11y-panel-es.png');
await click('#a11y-toggle');

// Mobile viewport (the form, clean state).
await click('#restart');
await sleep(500);
await setViewport(390, 844, true);
await sleep(600);
await shot('12-form-es-mobile.png');

// Narrow form with the Chinese UI too.
await setViewport(390, 844, true);
await setLang('zh');
await sleep(800);
await shot('13-form-zh-mobile.png');

console.log('done');
ws.close();
