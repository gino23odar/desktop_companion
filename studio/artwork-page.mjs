import {StudioApi} from './api.mjs';
import {encodePack, decodePack, toBase64, fromBase64, paintFrame, MAX_PACK_BYTES} from './artwork-model.mjs';
import {History, blank, canEdit, edit, stroke, flood, loopLength, collection, makePackId, colorByte, colorHex} from './timeline.mjs';
import {stillFrame, gifPack} from './artwork-import.mjs';
import {cloudNap} from './cloud-nap.mjs';
import {addText} from './artwork-text.mjs';

const $ = id => document.getElementById(id);
const board = $('art-canvas');
const preview = $('art-preview');
let api = null, ids = [], active = null, saved = null, busy = false;
let history, initial, originId, sample, gesture = null;
let feedbackTimer;
let tool = 'pen', started = performance.now(), boopUntil = 0, lastShown;
const state = () => history.state;
const current = () => state().frames[state().index];
const ink = () => colorByte($('ink').value);
const paper = () => colorByte($('paper').value);
const actions = ['left', 'right', 'duplicate', 'remove', 'add'];
const rawId = () => ($('group').value ? $('group').value + '__' : '') + $('art-id').value;
const selection = () => makePackId($('group').value, $('art-id').value);
const pack = () => encodePack(state().frames, $('art-duration').valueAsNumber, state().boop);

function status(message, error = false) {
  $('art-status').textContent = message;
  $('art-status').dataset.error = String(error);
  if ($('art-status').getBoundingClientRect().bottom < 0) {
    $('feedback').textContent = message;
    $('feedback').hidden = false;
    clearTimeout(feedbackTimer);
    feedbackTimer = setTimeout(() => { $('feedback').hidden = true; }, 4200);
  } else {
    $('feedback').hidden = true;
  }
}
function samePack(record) {
  try { return record?.id === rawId() && record.pack === toBase64(pack()); }
  catch { return false; }
}
function dirty() {
  if (samePack(saved)) return false;
  try { return rawId() !== originId || toBase64(pack()) !== initial; }
  catch { return true; }
}
function discard() {
  return !dirty() || confirm('Discard unsaved artwork changes?');
}
function load(data, record = null, isSample = false) {
  history = new History({index: 0, frames: data.frames, duration: data.duration, boop: data.boop});
  sample = isSample;
  saved = record;
  originId = record?.id || '';
  const group = collection(originId);
  $('group').value = group;
  $('art-id').value = group ? originId.slice(group.length + 2) : originId;
  $('art-duration').value = data.duration;
  initial = record || isSample ? toBase64(pack()) : null;
  render();
}

function update() {
  const s = state();
  let id, error = '';
  try { id = selection(); } catch (e) { error = e.message; }
  const same = samePack(saved);
  const validTime = $('art-duration').validity.valid;
  const taken = ids.includes(id);
  if (!validTime) error = 'Use a whole number from 250 to 5000 ms.';
  else if (taken && !same) error = 'That ID is in use. Choose another to save your changes.';
  else if (!rawId()) error = '';
  $('full-id').textContent = error || (id ? 'ID · ' + id : 'Choose an ID to save. Up to 24 characters total.');
  $('full-id').dataset.error = String(Boolean(error));
  $('draft').textContent = same ? 'Saved' : sample && !dirty() ? 'Sample' : 'Draft';
  $('art-save').disabled = busy || !api || !id || !!error || taken;
  $('art-publish').disabled = busy || !api || !same;
  $('art-delete').disabled = busy || !api || !same || active?.artwork?.id === id;
  $('art-export').disabled = busy || !validTime;
  $('art-refresh').disabled = busy || !api;
  $('filter').disabled = busy || !api;
  $('art-image').disabled = $('choose-image').disabled = busy || s.frames.length >= 8;
  $('art-boop').disabled = busy || s.frames.length < 2;
  $('art-preview-boop').disabled = busy || !s.boop;
  $('undo').disabled = busy || !history.past.length;
  $('redo').disabled = busy || !history.future.length;
  for (const action of actions) $(action).disabled = busy || !canEdit(s, action);
}

function render() {
  const s = state();
  started = performance.now();
  boopUntil = 0;
  $('art-duration').value = s.duration;
  $('art-boop').checked = s.boop;
  paintFrame(board, current());
  $('art-frames').replaceChildren();
  $('count').textContent = s.frames.length + ' / 8';
  s.frames.forEach((frame, i) => {
    const reaction = i === loopLength(s);
    const name = 'Frame ' + (i+1);
    const button = document.createElement('button');
    const canvas = document.createElement('canvas');
    canvas.width = 80;
    canvas.height = 60;
    paintFrame(canvas, frame);
    const label = reaction ? name + ' · Boop' : name;
    button.append(canvas, label);
    button.setAttribute('aria-label', label);
    button.setAttribute('aria-pressed', String(s.index === i));
    if (s.index === i) $('frame-title').textContent = reaction ? 'Boop reaction' : name;
    button.disabled = busy;
    button.onclick = () => {
      if (busy || gesture) return;
      s.index = i;
      render();
      $('art-frames').children[i].focus({preventScroll: true});
    };
    $('art-frames').append(button);
  });
  update();
}

function change(fn) {
  if (busy || gesture) return;
  try { history.change(fn); render(); }
  catch (e) { status(e.message, true); }
}

function play(now) {
  const s = state();
  const reacting = now < boopUntil;
  const index = reacting ? s.frames.length - 1 : $('art-animate').checked
    ? Math.floor(Math.max(0, now - started) / s.duration) % loopLength(s) : s.index;
  if (s.frames[index] !== lastShown) {
    lastShown = s.frames[index];
    paintFrame(preview, lastShown);
  }
  const label = index === loopLength(s) ? 'Boop' : (index + 1) + ' / ' + loopLength(s);
  if ($('playing').textContent !== label) $('playing').textContent = label;
  requestAnimationFrame(play);
}
$('art-animate').checked = !matchMedia('(prefers-reduced-motion: reduce)').matches;
$('art-animate').onchange = () => { started = performance.now(); boopUntil = 0; };
$('art-preview-boop').onclick = () => { boopUntil = performance.now() + 1000; };
$('art-boop').onchange = () => change(s => { s.boop = $('art-boop').checked; });
$('art-duration').oninput = update;
$('art-duration').onchange = () => {
  if ($('art-duration').validity.valid) change(s => { s.duration = $('art-duration').valueAsNumber; });
};
$('art-id').oninput = $('group').oninput = update;
$('grid').onchange = () => board.parentNode.classList.toggle('grid', $('grid').checked);
for (const action of actions) {
  $(action).onclick = () => change(s => edit(s, action, action === 'add' ? blank(paper()) : undefined));
}
$('undo').onclick = () => { if (!busy && !gesture) { history.undo(); render(); } };
$('redo').onclick = () => { if (!busy && !gesture) { history.redo(); render(); } };
document.addEventListener('keydown', e => {
  if (e.target.matches('input,select,textarea') || !(e.ctrlKey || e.metaKey)) return;
  if (e.key.toLowerCase() === 'z') {
    e.preventDefault();
    $(e.shiftKey ? 'redo' : 'undo').click();
  }
});
$('stamp').onclick = () => {
  const options = {text: $('caption').value, color: colorHex(ink()), position: $('position').value,
    font: $('font').value, size: Number($('text-size').value)};
  change(s => {
    for (const [i, frame] of s.frames.entries()) {
      if (i === s.index || $('all-frames').checked) s.frames[i] = addText(frame, options);
    }
    status('Text added to the artwork. Undo to change it.');
  });
};
$('clear').onclick = () => change(s => { s.frames[s.index] = blank(paper()); });
$('art-new').onclick = () => {
  if (!discard()) return;
  load({frames: [blank(paper())], duration: 500, boop: false});
  initial = toBase64(pack());
  status('New pack. Draw on the canvas or import an image.');
};
$('example').onclick = () => { if (discard()) { load(cloudNap(), null, true); status('Loaded Cloud Nap.'); } };

// Ink swatches use the actual RGB332 output, including the custom color picker.
function setTool(name) {
  tool = name;
  for (const button of $('tools').children) button.setAttribute('aria-pressed', String(button.dataset.tool === tool));
}
function setInk(color) {
  $('ink').value = colorHex(color);
  for (const b of $('swatches').children) b.setAttribute('aria-pressed', String(Number(b.value) === color));
  if (tool === 'pick' || tool === 'erase') setTool('pen');
}
for (const b of $('tools').children) b.onclick = () => setTool(b.dataset.tool);
for (const value of [0, 33, 70, 107, 183, 255, 161, 233, 241, 246, 252, 253, 24, 30, 91, 79, 139, 206]) {
  const b = document.createElement('button');
  const chip = document.createElement('canvas');
  chip.width = chip.height = 1;
  const ctx = chip.getContext('2d');
  ctx.fillStyle = colorHex(value);
  ctx.fillRect(0, 0, 1, 1);
  b.append(chip);
  b.value = value;
  b.title = colorHex(value);
  b.setAttribute('aria-label', 'Color ' + b.title);
  b.onclick = () => setInk(value);
  $('swatches').append(b);
}
$('ink').onchange = () => setInk(ink());
$('paper').onchange = () => { $('paper').value = colorHex(paper()); };
setInk(233);

function point(e) {
  const box = board.getBoundingClientRect();
  return {
    x: Math.min(79, Math.max(0, Math.floor((e.clientX - box.left) * 80 / box.width))),
    y: Math.min(59, Math.max(0, Math.floor((e.clientY - box.top) * 60 / box.height))),
  };
}
function extend(p) {
  stroke(gesture.frame, gesture.last, p, gesture.color, gesture.size);
  gesture.last = p;
  paintFrame(board, gesture.frame);
}
board.onpointerdown = e => {
  if (busy || gesture || e.button !== 0) return;
  const p = point(e);
  if (tool === 'pick') return setInk(current()[p.y * 80 + p.x]);
  if (tool === 'fill') return change(s => flood(s.frames[s.index], p, ink()));
  board.setPointerCapture(e.pointerId);
  gesture = {id: e.pointerId, last: p, frame: current().slice(), color: tool === 'erase' ? paper() : ink(),
    size: Number($('size').value)};
  extend(p);
};
board.onpointermove = e => {
  const p = point(e);
  $('coords').textContent = p.x + ', ' + p.y;
  if (gesture?.id === e.pointerId) extend(p);
};
board.onpointerup = e => {
  if (gesture?.id !== e.pointerId) return;
  extend(point(e));
  const frame = gesture.frame;
  gesture = null;
  change(s => { s.frames[s.index] = frame; });
};
board.onpointercancel = board.onlostpointercapture = e => {
  if (gesture?.id === e.pointerId) { gesture = null; paintFrame(board, current()); }
};
board.onpointerleave = () => { $('coords').textContent = ''; };

async function perform(fn) {
  if (busy || gesture) return;
  busy = true;
  const controls = document.querySelectorAll('input,button,select');
  controls.forEach(el => { el.disabled = true; });
  try { await fn(); }
  catch (e) {
    const messages = {404: 'Pack missing. Refresh the library.', 409: 'ID already used, published or scheduled.',
      422: 'Invalid artwork pack or ID.'};
    status(messages[e.status] || e.message || 'Operation failed.', true);
  } finally {
    busy = false;
    controls.forEach(el => { el.disabled = false; });
    render();
    library();
  }
}

function library() {
  const parent = $('art-list');
  const group = $('filter').value;
  parent.replaceChildren();
  const matches = ids.filter(id => group === '*' || collection(id) === group);
  if (!matches.length) {
    const message = document.createElement('small');
    message.textContent = api ? 'No saved packs here yet.' : 'Connect to load saved artwork.';
    parent.append(message);
  }
  for (const id of matches) {
    const b = document.createElement('button');
    b.textContent = id;
    b.setAttribute('aria-pressed', String(saved?.id === id));
    b.onclick = () => {
      if (!discard()) return;
      perform(async () => {
        const a = await api.request('GET', '/artworks/' + encodeURIComponent(id));
        load(decodePack(fromBase64(a.pack)), a);
        status('Loaded ' + id + '. Use a new ID to save edits.');
      });
    };
    parent.append(b);
  }
}
$('filter').onchange = library;

function catalog() {
  const groups = [...new Set(ids.map(collection).filter(Boolean))].sort();
  const old = $('filter').value;
  $('groups').replaceChildren(...groups.map(g => new Option(g, g)));
  $('filter').replaceChildren(new Option('All collections', '*'), new Option('Ungrouped', ''),
    ...groups.map(g => new Option(g, g)));
  $('filter').value = old === '' || groups.includes(old) ? old : '*';
  $('art-revision').textContent = active ? 'Revision ' + active.revision : '';
  $('art-active').textContent = active ? active.artwork?.id || 'Mood · ' + active.mood.id : 'Disconnected';
  const published = $('art-published');
  published.hidden = !active?.artwork;
  if (active?.artwork) paintFrame(published, decodePack(fromBase64(active.artwork.pack)).frames[0]);
  else published.getContext('2d').clearRect(0, 0, 80, 60);
}
async function refresh(client = api) {
  const [list, publication] = await Promise.all([
    client.request('GET', '/artworks'), client.request('GET', '/active', undefined, 2),
  ]);
  ids = list;
  active = publication;
  catalog();
}
$('art-login').onsubmit = e => {
  e.preventDefault();
  const token = $('art-token').value.trim();
  $('art-token').value = '';
  perform(async () => {
    const candidate = new StudioApi(token);
    await refresh(candidate);
    api = candidate;
    $('art-login').hidden = true;
    $('art-logout').hidden = false;
    status('Connected. Save a new pack or open one from your library.');
  });
};
$('art-logout').onclick = () => {
  if (!discard()) return;
  api = active = null;
  ids = [];
  $('caption').value = '';
  $('feedback').textContent = '';
  $('art-login').hidden = false;
  $('art-logout').hidden = true;
  catalog();
  library();
  load(cloudNap(), null, true);
  status('Disconnected. Artwork and credentials cleared from the editor.');
};
$('art-refresh').onclick = () => perform(async () => { await refresh(); status('Library refreshed.'); });
$('art-save').onclick = () => perform(async () => {
  const item = {id: selection(), pack: toBase64(pack())};
  saved = await api.request('POST', '/artworks', item);
  initial = item.pack;
  originId = item.id;
  sample = false;
  if (!ids.includes(item.id)) ids.push(item.id);
  $('filter').value = '*';
  await refresh();
  status('Saved ' + saved.id + '. Nothing published.');
});
async function verifySaved() {
  const item = await api.request('GET', '/artworks/' + encodeURIComponent(saved.id));
  if (!samePack(item)) throw Error('This pack has changed on the server. Refresh and review it first.');
}
$('art-publish').onclick = () => {
  if (!samePack(saved) || !confirm('Publish ' + saved.id + ' to Svinka?')) return;
  perform(async () => {
    await verifySaved();
    active = await api.request('PUT', '/active/artwork', {artwork_id: saved.id}, 2);
    catalog();
    status('Published revision ' + active.revision + '. Awaiting sync.');
  });
};
$('art-delete').onclick = () => {
  if (!samePack(saved) || !confirm('Delete ' + saved.id + '?')) return;
  perform(async () => {
    await verifySaved();
    await api.request('DELETE', '/artworks/' + encodeURIComponent(saved.id));
    load(cloudNap(), null, true);
    await refresh();
    status('Deleted pack.');
  });
};

function fileInput(button, input, action) {
  $(button).onclick = () => $(input).click();
  $(input).onchange = e => {
    const file = e.target.files[0];
    e.target.value = '';
    if (file) perform(() => action(file));
  };
}
fileInput('choose-image', 'art-image', async file => {
  const frame = await stillFrame(file);
  if (!dirty() && (sample || (!saved && state().frames.length === 1))) {
    load({frames: [frame], duration: 500, boop: false});
  } else {
    history.change(s => edit(s, 'add', frame));
  }
  status('Frame added. Images keep their aspect ratio with black padding.');
});
fileInput('choose-gif', 'art-gif', async file => {
  if (!discard()) return;
  const data = await gifPack(file);
  load(data);
  status('GIF imported · ' + data.sourceCount + ' source frames → ' + data.frames.length + ' frames at ' + data.duration + ' ms.');
});
fileInput('choose-pack', 'art-import', async file => {
  if (!discard()) return;
  if (file.size > MAX_PACK_BYTES) throw Error('Pack too large.');
  load(decodePack(new Uint8Array(await file.arrayBuffer())));
  status('Pack imported. Choose a new ID.');
});
$('art-export').onclick = () => {
  const url = URL.createObjectURL(new Blob([pack()], {type: 'application/octet-stream'}));
  const a = document.createElement('a');
  a.href = url;
  a.download = (/^[a-z0-9_-]{1,24}$/.test(rawId()) ? rawId() : 'svinka') + '.svp';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
window.addEventListener('beforeunload', e => {
  if (dirty()) { e.preventDefault(); e.returnValue = ''; }
});

// Match the pixel mascot in the desktop app.
const logo = $('logo').getContext('2d');
const colors = {p: '#ffbed0', s: '#e96991', d: '#542841', w: '#fff7ee'};
[
  '................', '..ddd......ddd..', '.dpppd....dpppd.', '.dpssddddddsspd.',
  '.dppppppppppppd.', '.dppppppppppppd.', 'dpppdppppppdpppd', 'dpppdppppppdpppd',
  'dpssppppppppsspd', 'dppppssssssppppd', 'dpppswsssssspppd', '.dppssdssdssppd.',
  '.dpppsssssspppd.', '..dppppppppppd..', '...dddddddddd...', '................',
].forEach((row, y) => [...row].forEach((symbol, x) => {
  if (colors[symbol]) {
    logo.fillStyle = colors[symbol];
    logo.fillRect(x, y, 1, 1);
  }
}));
load(cloudNap(), null, true);
catalog();
library();
requestAnimationFrame(play);
