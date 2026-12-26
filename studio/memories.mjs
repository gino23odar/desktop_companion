import {StudioApi} from './api.mjs';
import {stillFrame} from './artwork-import.mjs';
import {addText} from './artwork-text.mjs';
import {decodePack, encodePack, paintFrame, fromBase64, toBase64, WIDTH, HEIGHT} from './artwork-model.mjs';

const el = id => document.getElementById(id);
const status = text => { el('status').textContent = text; };
const clear = id => el(id).getContext('2d').clearRect(0, 0, 80, 60);
let api, source, frame, busy = false, importId = 0, selection = 0;

function errorMessage(error) {
  return ({
    409: 'Choose an unused artwork ID or free space in the artwork catalog.',
    429: 'Wait a few seconds before sending again.',
    404: 'Memory unavailable. Refresh the album and check the server version.',
    422: 'Check the artwork ID and photo format.',
  })[error.status] || error.message;
}

async function view() {
  const session = api, ticket = ++selection, id = el('items').value;
  clear('picture');
  el('publish').disabled = el('unshare').disabled = true;
  if (!id) return;
  try {
    const item = await session.request('GET','/memories/' + encodeURIComponent(id));
    if (session !== api || ticket !== selection) return;
    paintFrame(el('picture'), decodePack(fromBase64(item.pack)).frames[0]);
    el('publish').disabled = el('unshare').disabled = false;
  } catch (error) {
    if (session === api && ticket === selection) status(errorMessage(error));
  }
}

async function load(session) {
  const ids = await session.request('GET','/memories');
  if (session !== api) return;
  el('items').replaceChildren(...ids.map(id => new Option(id, id)));
  el('album').hidden = !ids.length;
  el('empty').hidden = !!ids.length;
  await view();
}

el('login').onsubmit = async event => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  try {
    api = new StudioApi(el('token').value);
    el('token').value = '';
    await api.catalog(); // Require admin even though paired devices can view the album.
    await load(api);
    el('workspace').hidden = false;
    el('login').hidden = true;
    status('Connected.');
  } catch (error) { api = null; status(errorMessage(error)); }
  finally { busy = false; }
};

function reset() {
  ++importId;
  source = frame = null;
  el('compose').reset();
  el('share').disabled = true;
  clear('draft');
}

el('logout').onclick = () => {
  api = null;
  busy = false;
  reset();
  clear('picture');
  el('items').replaceChildren();
  el('login').hidden = false;
  el('workspace').hidden = true;
  status('Disconnected.');
};

function caption() {
  if (!source) return;
  const text = el('caption').value.trim();
  try {
    frame = source;
    if (text) {
      // Dim the caption band in RGB332 so the text stays visible on bright photos.
      const shaded = source.slice();
      for (let i = WIDTH * (HEIGHT - 16); i < shaded.length; i++) {
        shaded[i] = (shaded[i] & 0x90) >> 2;
      }
      frame = addText(shaded, {text, font:'sans-serif', position:'bottom', color:'#ffffff', size:10});
    }
    paintFrame(el('draft'), frame);
    el('share').disabled = false;
    status('Preview ready. Check the caption before sharing.');
  } catch (error) {
    frame = null;
    el('share').disabled = true;
    paintFrame(el('draft'), source);
    status(error.message);
  }
}

el('caption').oninput = caption;
el('photo').onchange = async () => {
  const ticket = ++importId;
  source = frame = null;
  clear('draft');
  el('share').disabled = true;
  if (!el('photo').files.length) return;
  try {
    const image = await stillFrame(el('photo').files[0]);
    if (ticket !== importId) return;
    source = image;
    caption();
  } catch (error) { if (ticket === importId) status(error.message); }
};

async function act(action) {
  if (busy || !api) return;
  const session = api;
  busy = true;
  try { await action(session); }
  catch (error) { if (api === session) status(errorMessage(error)); }
  finally { if (api === session) busy = false; }
}

el('compose').onsubmit = event => {
  event.preventDefault();
  if (!frame) return;
  const pack = toBase64(encodePack([frame], 500, false));
  const id = el('name').value, saved = frame;
  act(async session => {
    await session.request('POST','/memories',{id, pack});
    if (api !== session) return;
    if (saved === frame) reset();
    status('Shared ' + id + ' in Companion.');
    await load(session);
  });
};
el('items').onchange = view;
el('refresh').onclick = () => act(load);
el('boop').onclick = () => act(async session => {
  await session.request('POST','/remote-boops');
  if (api === session) status('Boop available for 15 seconds. Delivery is unconfirmed.');
});
el('publish').onclick = () => act(async session => {
  const id = el('items').value;
  await session.request('PUT','/active/artwork',{artwork_id:id},2);
  if (api === session) status('Published ' + id + ' to Svinka.');
});
el('unshare').onclick = () => act(async session => {
  await session.request('DELETE','/memories/' + encodeURIComponent(el('items').value));
  if (api !== session) return;
  status('Removed from album. Saved artwork and publications are unchanged.');
  await load(session);
});
