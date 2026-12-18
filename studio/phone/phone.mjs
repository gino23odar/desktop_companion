import {StudioApi} from '../api.mjs';
import {drawMood} from '../preview.mjs';
import {decodePack, fromBase64, paintFrame} from '../artwork-model.mjs';

const el = id => document.getElementById(id);
const status = message => { el('status').textContent = message; };
const key = 'svinka.phone.favorites';
const worker = navigator.serviceWorker?.register('./worker.mjs').catch(() => null);
let api, known, busy = false, notes = false, alerts = false, sequence = 0;
let favorites = new Set();
const selected = () => {
  const [kind, target_id] = el('target').value.split('/');
  return {kind, target_id};
};

function optionsChanged() {
  el('star').setAttribute('aria-pressed', String(favorites.has(el('target').value)));
  el('star').textContent = favorites.has(el('target').value) ? '★' : '☆';
  el('note-field').hidden = !notes || selected().kind !== 'mood';
  const later = el('when').value === 'later';
  el('time-field').hidden = !later;
  el('time').required = later;
  el('submit').textContent = later ? 'Schedule surprise' : 'Publish now';
}

function renderFavorites() {
  const box = el('favorites');
  box.replaceChildren();
  for (const option of el('target').options) {
    if (!favorites.has(option.value)) continue;
    const button = document.createElement('button');
    button.textContent = option.text;
    const [kind, target_id] = option.value.split('/');
    button.onclick = () => send({kind, target_id});
    box.append(button);
  }
  if (!box.childElementCount) box.textContent = 'Use ☆ below to pin a design on this phone.';
  optionsChanged();
}

el('star').onclick = () => {
  const value = el('target').value;
  if (favorites.has(value)) favorites.delete(value);
  else favorites.add(value);
  try { localStorage.setItem(key, JSON.stringify([...favorites])); }
  catch { status('Favorites are only available in this tab.'); }
  renderFavorites();
};

function updateInbox(rows) {
  const ids = new Set(rows.map(row => row.event_id));
  const count = known ? [...ids].filter(id => !known.has(id)).length : 0;
  known = ids;
  if (count) {
    const message = count === 1 ? 'Svinka sent a boop!' : 'Svinka sent ' + count + ' boops!';
    status(message);
    if (alerts) navigator.serviceWorker.ready.then(reg => {
      if (alerts && known === ids) return reg.showNotification('Svinka', {body:message, tag:'svinka-boop'});
    }).catch(() => status('Boop received. Phone alerts unavailable.'));
  }
  el('inbox').textContent = rows.length
    ? 'Last shared touch · ' + new Date(rows[0].received_at).toLocaleString()
    : 'No shared touches yet.';
}

async function refresh(catalog = false) {
  const session = api, ticket = ++sequence;
  const calls = [session.request('GET','/active',undefined,2), session.request('GET','/delivery'),
    session.request('GET','/boops')];
  if (catalog) calls.push(session.catalog(), session.request('GET','/artworks'),
    session.request('GET','/personal').catch(error => {
      if (error.status !== 404) throw error;
      return null; // Older server without temporary notes.
    }));
  const [active, delivery, boops, moods, art, personal] = await Promise.all(calls);
  if (ticket !== sequence || session !== api) return;
  if (catalog) {
    const previous = el('target').value;
    notes = Boolean(personal);
    el('target').replaceChildren(...moods.map(m => new Option(m.id, 'mood/' + m.id)),
      ...art.map(id => new Option(id + ' · art', 'artwork/' + id)));
    if ([...el('target').options].some(o => o.value === previous)) el('target').value = previous;
    renderFavorites();
  }
  const canvas = el('preview');
  el('current').textContent = active.artwork?.id ?? active.mood.id;
  el('message').textContent = active.artwork ? '' : active.mood.message;
  canvas.width = active.artwork ? 80 : 320;
  canvas.height = active.artwork ? 60 : 240;
  if (active.artwork) paintFrame(canvas, decodePack(fromBase64(active.artwork.pack)).frames[0]);
  else drawMood(canvas, active.mood);
  const receipt = delivery.revision === active.revision && delivery.status;
  el('receipt').textContent = 'Revision ' + active.revision + ' · ' +
    (receipt === 'verified' ? 'Verified on device' :
      receipt === 'primitive_fallback' ? 'Fallback verified' : 'No receipt yet');
  updateInbox(boops);
}

function setSending(value) {
  busy = value;
  for (const control of document.querySelectorAll('#favorites button, #send button, #refresh')) {
    control.disabled = value;
  }
}

async function send(design) {
  if (busy || !api) return;
  const session = api;
  setSending(true);
  ++sequence;
  let sent = false;
  try {
    if (design.publish_at) await session.request('POST','/schedules',design);
    else if (design.note) await session.request('POST','/temporary',design);
    else if (design.kind === 'artwork')
      await session.request('PUT','/active/artwork',{artwork_id:design.target_id},2);
    else await session.publish(design.target_id);
    if (session !== api) return;
    sent = true;
    if (design.note) el('note').value = '';
    status((design.publish_at ? 'Scheduled ' : 'Published ') + design.target_id + '.');
    await refresh();
  } catch (error) {
    if (session === api) status(sent ? 'Sent. Refresh to check delivery.' : error.message);
  } finally { if (session === api) setSending(false); }
}

el('send').onsubmit = event => {
  event.preventDefault();
  const design = selected();
  if (!el('note-field').hidden && el('note').value.trim()) {
    design.note = el('note').value.trim();
    if (/[^ -~]/.test(design.note)) return status('Use printable ASCII for this screen.');
    design.duration = 300;
  }
  if (el('when').value === 'later') {
    const date = new Date(el('time').value);
    if (!(date > new Date())) return status('Choose a future time.');
    design.publish_at = date.toISOString();
  }
  send(design);
};
el('when').onchange = el('target').onchange = optionsChanged;

el('login').onsubmit = async event => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  try {
    api = new StudioApi(el('token').value);
    el('token').value = '';
    try { favorites = new Set(JSON.parse(localStorage.getItem(key))); }
    catch { favorites = new Set(); }
    await refresh(true);
    el('login').hidden = true;
    el('dashboard').hidden = el('logout').hidden = false;
    status('Connected.');
  } catch (error) { api = null; status(error.message); }
  finally { busy = false; }
};

el('logout').onclick = () => {
  api = known = null;
  alerts = false;
  setSending(false);
  ++sequence;
  el('login').hidden = false;
  el('dashboard').hidden = el('logout').hidden = true;
  el('send').reset();
  el('preview').width = 320;
  for (const id of ['favorites','target','current','message','receipt','inbox']) el(id).replaceChildren();
  el('alerts').setAttribute('aria-pressed','false');
  el('alerts').textContent = 'Enable alerts while open';
  status('Disconnected.');
};

el('alerts').hidden = !worker || !('Notification' in window);
el('alerts').onclick = async () => {
  const session = api;
  try {
    const enable = !alerts && await Notification.requestPermission() === 'granted' && Boolean(await worker);
    if (session !== api) return;
    if (!enable && !alerts) status('Phone alerts unavailable. Check browser permissions.');
    alerts = enable;
    el('alerts').setAttribute('aria-pressed',String(alerts));
    el('alerts').textContent = alerts ? 'Disable alerts' : 'Enable alerts while open';
  } catch { status('Use the in-app boop inbox on this browser.'); }
};

async function check(full = false) {
  if (!api || busy || document.hidden) return;
  const session = api;
  if (full) status('Refreshing…');
  try {
    await refresh(full);
    if (full && api === session) status('Updated.');
  } catch (error) { if (session === api) status(error.message); }
}
el('refresh').onclick = () => check(true);
setInterval(() => check(), 12000);
document.addEventListener('visibilitychange', () => check());
