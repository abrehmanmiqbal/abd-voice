import { createScene } from './scene.js';

const $ = (s) => document.getElementById(s);
const scene = createScene($('core'));
if (!scene) document.querySelector('.core').classList.add('flat');

const GROUPS = [
  ['Identity', [['first_name', 'First name'], ['last_name', 'Last name'], ['date_of_birth', 'Date of birth'], ['sex', 'Sex']]],
  ['Contact', [['phone_number', 'Phone'], ['email', 'Email']]],
  ['Address', [['address_line_1', 'Street', 'wide'], ['city', 'City'], ['state', 'State'], ['zip_code', 'ZIP']]],
  ['Optional', [['insurance_provider', 'Insurance'], ['insurance_member_id', 'Member ID'], ['emergency_contact_name', 'Emergency contact'], ['emergency_contact_phone', 'Their phone'], ['preferred_language', 'Language']]],
];
const REQUIRED = ['first_name', 'last_name', 'date_of_birth', 'sex', 'phone_number', 'address_line_1', 'city', 'state', 'zip_code'];

const st = { sid: null, mode: null, active: false, run: 0, lang: 'en', speaking: false, busy: false, stream: null, ctx: null, an: null, freq: null, turns: 0, t0: 0, timer: null, chart: {} };

/* ---------- chart ---------- */
function buildChart() {
  const box = $('fields');
  box.replaceChildren();
  for (const [title, fields] of GROUPS) {
    const h = document.createElement('p');
    h.className = 'group';
    h.textContent = title;
    const g = document.createElement('div');
    g.className = 'fgrid';
    for (const [key, label, kind] of fields) {
      const d = document.createElement('div');
      d.className = 'f' + (kind === 'wide' ? ' wide' : '');
      d.id = 'f-' + key;
      const s = document.createElement('span');
      s.textContent = label;
      d.append(s, document.createElement('b'), document.createElement('small'));
      g.append(d);
    }
    box.append(h, g);
  }
  box.scrollTop = 0;
}
function show(key, value) {
  const digits = value.replace(/\D/g, '');
  return /phone/.test(key) && digits.length === 10 ? digits.replace(/(\d{3})(\d{3})(\d{4})/, '($1) $2-$3') : value;
}
function typeInto(el, text) {
  let i = 0;
  clearInterval(el._t);
  el._t = setInterval(() => {
    el.textContent = text.slice(0, ++i);
    if (i >= text.length) clearInterval(el._t);
  }, 22);
}
function updateChart(chart = {}, invalid = {}) {
  for (const [k, raw] of Object.entries(chart)) {
    const row = $('f-' + k);
    if (!row) continue;
    const value = show(k, String(raw));
    if (st.chart[k] !== value) {
      typeInto(row.querySelector('b'), value);
      row.classList.remove('filled');
      void row.offsetWidth; // restart the highlight animation
      const box = $('fields');
      box.scrollTo({ top: row.offsetTop - box.offsetTop - box.clientHeight / 2, behavior: 'smooth' });
    }
    st.chart[k] = value;
    row.classList.add('filled');
    row.classList.toggle('bad', k in invalid);
    row.querySelector('small').textContent = k in invalid ? 'Please check this' : '';
  }
  const done = REQUIRED.filter((k) => st.chart[k] && !(k in invalid)).length;
  $('count').textContent = `${done}/9`;
  $('arc').style.strokeDashoffset = 119.4 * (1 - done / 9);
  scene?.setProgress(done / 9);
  $('patientName').textContent = [st.chart.first_name, st.chart.last_name].filter(Boolean).join(' ') || 'New patient';
}
function setStage(stage) {
  const now = { collecting: 1, readback: 3, saved: 5 }[stage] || 1;
  for (const li of $('steps').children) {
    const n = +li.dataset.s;
    li.className = n < now ? 'done' : n === now ? 'now' : '';
  }
  $('confirmRow').hidden = stage !== 'readback';
  if (stage === 'saved') $('arc').style.stroke = 'var(--ok)';
}
function stamp(ref) {
  $('ref').textContent = 'REF ' + String(ref || '').slice(0, 8).toUpperCase();
  $('stamp').hidden = false;
}
function reset() {
  st.chart = {};
  st.turns = 0;
  scene?.reset();
  st.lang = 'en';
  buildChart();
  updateChart();
  setStage('collecting');
  $('stamp').hidden = true;
  $('arc').style.stroke = '';
  $('turns').textContent = '';
  $('heard').textContent = '';
  $('log').replaceChildren();
}

/* ---------- stage ---------- */
function ui(state, label) {
  $('stage').dataset.state = state;
  $('status').textContent = label;
  scene?.setState(state);
}
function caption(text) {
  const h = $('caption');
  h.className = 'said';
  h.replaceChildren(
    ...text.split(' ').flatMap((w, i) => {
      const s = document.createElement('span');
      s.textContent = w;
      s.style.animationDelay = Math.min(i * 45, 1400) + 'ms';
      return [s, ' '];
    }),
  );
}
function addMsg(role, text) {
  $('log').querySelector('.empty')?.remove();
  const d = document.createElement('div');
  d.className = 'msg ' + role;
  d.textContent = text;
  $('log').append(d);
  $('log').scrollTop = 1e9;
  if (role !== 'err') $('turns').textContent = ++st.turns;
  if (role === 'agent') caption(text);
  if (role === 'user') $('heard').textContent = `“${text}”`;
  if (role === 'err') $('heard').textContent = text;
}
function controls(on) {
  $('entry').hidden = on;
  $('active').hidden = !on;
  $('textForm').hidden = !on || st.mode === 'demo';
  $('mic').hidden = st.mode !== 'tap';
  if (!on) $('confirmRow').hidden = true;
}
function startTimer() {
  st.t0 = Date.now();
  clearInterval(st.timer);
  st.timer = setInterval(() => {
    const s = Math.floor((Date.now() - st.t0) / 1000);
    $('timer').textContent = `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  }, 500);
}
for (const b of document.querySelectorAll('.tabs button')) {
  b.onclick = () => {
    for (const o of document.querySelectorAll('.tabs button')) o.setAttribute('aria-selected', String(o === b));
    $('fields').hidden = b.dataset.tab !== 'fields';
    $('log').hidden = b.dataset.tab !== 'log';
  };
}

/* ---------- live call ---------- */
async function begin(mode) {
  if (st.active) return;
  const r = await fetch('/api/session', { method: 'POST' });
  if (!r.ok) {
    addMsg('err', r.status === 429 ? 'Too many requests. Please wait a moment.' : 'Could not start a call.');
    return;
  }
  const s = await r.json();
  reset();
  Object.assign(st, { sid: s.session_id, mode, active: true, busy: false });
  controls(true);
  startTimer();
  ui('thinking', 'Connecting');
  try {
    await ensureMic();
  } catch {
    $('heard').textContent = 'Microphone unavailable. You can type your answers below.';
  }
  addMsg('agent', s.greeting);
  await speak(s.greeting);
  if (st.active) next();
}
function finish(label = 'Call ended') {
  st.run++;
  st.active = false;
  window.speechSynthesis?.cancel();
  st.stream?.getTracks().forEach((t) => t.stop());
  st.stream = null;
  st.ctx?.close();
  st.ctx = null;
  st.an = null;
  clearInterval(st.timer);
  scene?.setLevel(0);
  controls(false);
  if ($('stamp').hidden) ui('idle', label);
  else ui('saved', 'Saved');
}
function next() {
  if (!st.active) return;
  if (st.mode === 'call' && st.stream) listenAuto();
  else ui('idle', 'Your turn');
}
async function send(text) {
  if (!st.active || st.busy || st.mode === 'demo') return;
  st.busy = true;
  addMsg('user', text);
  ui('thinking', 'Thinking');
  $('confirmRow').hidden = true;
  try {
    const r = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: st.sid, text }),
    });
    const d = await r.json();
    if (!r.ok) {
      addMsg('err', typeof d.error === 'string' ? d.error : 'Something went wrong.');
      st.busy = false;
      if (r.status === 404) finish('Session expired');
      else next();
      return;
    }
    st.lang = d.language || 'en';
    if (d.session_id) st.sid = d.session_id;
    updateChart(d.chart, d.invalid);
    setStage(d.stage);
    addMsg('agent', d.reply);
    if (d.result) stamp(d.result.patient_id);
    if (d.emergency) $('alert').hidden = false;
    await speak(d.reply);
    st.busy = false;
    if (d.ended) {
      finish('Call complete');
      if (d.emergency) ui('alert', 'Emergency');
      return;
    }
  } catch {
    addMsg('err', 'Network problem. Please try again.');
    st.busy = false;
  }
  next();
}
function speak(text) {
  return new Promise((done) => {
    if (!window.speechSynthesis) return done();
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = st.lang === 'es' ? 'es-US' : 'en-US';
    const voices = speechSynthesis.getVoices().filter((v) => v.lang.startsWith(st.lang));
    const voice = voices.find((x) => /aria|jenny|samantha|zira|google/i.test(x.name)) || voices[0];
    if (voice) u.voice = voice;
    st.speaking = true;
    ui($('stamp').hidden ? 'speaking' : 'saved', $('stamp').hidden ? 'Speaking' : 'Saved');
    let over = false;
    // some machines have no voices and never fire onend, so there is a time limit too
    const limit = setTimeout(end, Math.min(20000, 2500 + text.length * 85));
    function end() {
      if (over) return;
      over = true;
      clearTimeout(limit);
      st.speaking = false;
      done();
    }
    u.onend = u.onerror = end;
    speechSynthesis.speak(u);
  });
}

/* ---------- microphone ---------- */
async function ensureMic() {
  if (st.stream) return;
  st.stream = await Promise.race([
    navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }),
    new Promise((_, no) => setTimeout(() => no(new Error('timeout')), 7000)),
  ]);
  st.ctx = new AudioContext();
  st.an = st.ctx.createAnalyser();
  st.an.fftSize = 512;
  st.ctx.createMediaStreamSource(st.stream).connect(st.an);
  st.freq = new Uint8Array(st.an.frequencyBinCount);
}
function loudness() {
  if (!st.an) return 0;
  st.an.getByteFrequencyData(st.freq);
  return st.freq.reduce((a, b) => a + b, 0) / st.freq.length;
}
const mime = () => ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'].find((t) => window.MediaRecorder?.isTypeSupported(t));
const recorder = () => new MediaRecorder(st.stream, mime() ? { mimeType: mime() } : {});
async function transcribe(blob) {
  const f = new FormData();
  f.append('audio', blob, 'clip.' + (blob.type.includes('mp4') ? 'm4a' : blob.type.includes('ogg') ? 'ogg' : 'webm'));
  const r = await fetch('/api/transcribe', { method: 'POST', body: f });
  if (!r.ok) throw new Error('stt');
  return (await r.json()).text;
}
let auto = null;
function listenAuto() {
  if (!st.active || !st.stream || (auto && auto.state !== 'inactive')) return;
  ui('listening', 'Listening');
  const rec = (auto = recorder());
  const chunks = [];
  const started = Date.now();
  let spoke = false;
  let quiet = null;
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  rec.onstop = async () => {
    auto = null;
    scene?.setLevel(0);
    if (!st.active || st.busy || st.speaking) return;
    const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
    if (!spoke || blob.size < 1500) return listenAuto();
    ui('thinking', 'Transcribing');
    try {
      const text = await transcribe(blob);
      if (text) await send(text);
      else listenAuto();
    } catch {
      addMsg('err', 'I had trouble hearing that.');
      listenAuto();
    }
  };
  rec.start();
  (function tick() {
    if (rec.state === 'inactive') return;
    if (!st.active || st.speaking || st.busy) return rec.stop();
    const level = loudness();
    scene?.setLevel(Math.min(1, level / 60));
    if (level > 22) {
      spoke = true;
      quiet = null;
    } else if (spoke) {
      quiet ??= Date.now();
      if (Date.now() - quiet > 1100) return rec.stop();
    }
    if (Date.now() - started > 20000) return rec.stop();
    requestAnimationFrame(tick);
  })();
}
let tap = null;
$('mic').onclick = async () => {
  if (!st.active || st.busy) return;
  if (tap) return tap.stop();
  try {
    await ensureMic();
  } catch {
    addMsg('err', 'Allow microphone access, or type below.');
    return;
  }
  const chunks = [];
  tap = recorder();
  tap.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  tap.onstop = async () => {
    const blob = new Blob(chunks, { type: tap.mimeType || 'audio/webm' });
    tap = null;
    $('mic').textContent = 'Tap to talk';
    scene?.setLevel(0);
    if (blob.size < 1500) return next();
    ui('thinking', 'Transcribing');
    try {
      const t = await transcribe(blob);
      if (t) await send(t);
      else next();
    } catch {
      addMsg('err', 'Transcription failed.');
      next();
    }
  };
  tap.start();
  $('mic').textContent = 'Tap to send';
  ui('listening', 'Listening');
  (function tick() {
    if (!tap) return;
    scene?.setLevel(Math.min(1, loudness() / 60));
    requestAnimationFrame(tick);
  })();
};

/* ---------- scripted demo: fictional data, no AI call ---------- */
const DEMO = [
  ['agent', 'Thanks for calling. I’m an AI assistant. Can I get your first and last name?'],
  ['user', 'Hi, I’m Sara Malik.', { first_name: 'Sara', last_name: 'Malik' }],
  ['agent', 'Nice to meet you, Sara. What’s your date of birth and sex?'],
  ['user', 'Twelfth of April 1994, female.', { date_of_birth: '1994-04-12', sex: 'Female' }],
  ['agent', 'Got it. And the best phone number for you?'],
  ['user', '404 555 0142.', { phone_number: '4045550142' }],
  ['agent', 'Thanks. What is your home address, with city, state and ZIP?'],
  ['user', '18 Maple Court, Atlanta, Georgia 30309.', { address_line_1: '18 Maple Court', city: 'Atlanta', state: 'GA', zip_code: '30309' }],
  ['agent', 'Would you like to add insurance or an emergency contact?'],
  ['user', 'My insurance is Blue Shield.', { insurance_provider: 'Blue Shield' }],
  ['agent', 'To confirm: Sara Malik, born April 12, 1994, female, 404 555 0142, 18 Maple Court, Atlanta GA 30309, Blue Shield. Is that right?', null, 'readback'],
  ['user', 'Yes, that’s right.'],
  ['agent', 'You’re all set, Sara. You’re registered with us.', null, 'saved'],
];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function demo() {
  if (st.active) return;
  reset();
  Object.assign(st, { mode: 'demo', active: true });
  const run = ++st.run;
  controls(true);
  startTimer();
  for (const [who, text, fields, stage] of DEMO) {
    if (run !== st.run) return;
    if (who === 'user') {
      ui('listening', 'Scripted demo · listening');
      for (let i = 0; i < 14; i++) {
        scene?.setLevel(0.25 + Math.random() * 0.6);
        await wait(75);
      }
      scene?.setLevel(0);
      if (run !== st.run) return;
      $('confirmRow').hidden = true;
      addMsg('user', text);
      if (fields) updateChart(fields);
      await wait(900);
    } else {
      ui(stage === 'saved' ? 'saved' : 'speaking', stage === 'saved' ? 'Saved' : 'Scripted demo · speaking');
      addMsg('agent', text);
      if (stage) setStage(stage);
      if (stage === 'saved') stamp('DEMO');
      await wait(1300 + text.length * 30);
    }
  }
  if (run === st.run) finish('Demo finished');
}

/* ---------- wiring ---------- */
$('startCall').onclick = () => begin('call');
$('startTap').onclick = () => begin('tap');
$('demo').onclick = demo;
$('end').onclick = () => finish();
$('alertClose').onclick = () => {
  $('alert').hidden = true;
};
$('textForm').onsubmit = (e) => {
  e.preventDefault();
  const v = $('textIn').value.trim();
  if (v) {
    $('textIn').value = '';
    send(v);
  }
};
$('confirmRow').onclick = (e) => {
  const b = e.target.closest('button');
  if (b) send(b.dataset.q);
};

reset();
fetch('api/config')
  .then((r) => r.json())
  .then((c) => {
    $('brand').textContent = c.brand;
    document.title = c.brand + ' | Voice front desk';
    if (!c.ready) {
      $('health').classList.add('warn');
      $('healthText').textContent = 'No AI key: demo only';
      $('startCall').disabled = $('startTap').disabled = true;
      $('demo').className = 'btn primary';
    }
  })
  .catch(() => {
    // no backend (for example the static GitHub Pages copy): only the scripted demo can run
    $('health').classList.add('warn');
    $('healthText').textContent = 'Demo mode';
    $('startCall').disabled = $('startTap').disabled = true;
    $('demo').className = 'btn primary';
    document.querySelector('.navlink').hidden = true;
  });
if (new URLSearchParams(location.search).has('demo')) demo();
