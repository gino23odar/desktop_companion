import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {History, blank, colorByte, colorHex, collection, makePackId, stroke, flood, edit, loopLength} from '../../studio/timeline.mjs';
import {inspectGif, timing} from '../../studio/artwork-import.mjs';
import {cloudNap} from '../../studio/cloud-nap.mjs';
import {encodePack, decodePack} from '../../studio/artwork-model.mjs';

test('all RGB332 colors survive picking and painting', () => {
  for (let i = 0; i < 256; i++) assert.equal(colorByte(colorHex(i)), i);
});
test('strokes interpolate pointer gaps and clip large brushes at frame edges', () => {
  const f = blank(3);
  stroke(f, {x: 0, y: 0}, {x: 79, y: 0}, 23, 3);
  assert.ok(f.slice(0, 160).every(x => x === 23));
  assert.ok(f.slice(160).every(x => x === 3));
  stroke(f, {x: 79, y: 59}, {x: 79, y: 59}, 4, 9);
  assert.equal(f.filter(x => x === 4).length, 25);
});
test('flood respects edges and barriers, even when filling the entire board', () => {
  const f = blank(0);
  flood(f, {x: 0, y: 0}, 12);
  assert.ok(f.every(x => x === 12));
  stroke(f, {x: 10, y: 0}, {x: 10, y: 59}, 7);
  flood(f, {x: 1, y: 1}, 9);
  assert.equal(f.filter(x => x === 9).length, 600);
  assert.equal(f[79], 12);
});
test('timeline keeps boop separate and preserves at least one loop frame', () => {
  const state = {index: 0, frames: [blank(1), blank(2)], boop: true};
  assert.throws(() => edit(state, 'remove'));
  assert.throws(() => edit(state, 'right'));
  edit(state, 'duplicate');
  state.frames[1][0] = 9;
  assert.equal(state.frames[0][0], 1);
  edit(state, 'left');
  edit(state, 'add', blank(4));
  assert.deepEqual(state.frames.map(f => f[0]), [9, 1, 4, 2]);
  state.index = 3;
  assert.throws(() => edit(state, 'left'));
  edit(state, 'remove');
  assert.equal(state.boop, false);
  assert.equal(loopLength(state), 3);
  while (state.frames.length < 8) edit(state, 'duplicate');
  assert.throws(() => edit(state, 'add', blank(3)));
});
test('history isolates frames, rolls back rejected changes and limits memory', () => {
  const h = new History({frames: [blank(1)], index: 0, boop: false});
  h.change(s => { s.frames[0][0] = 42; });
  h.undo();
  assert.equal(h.state.frames[0][0], 1);
  h.redo();
  assert.equal(h.state.frames[0][0], 42);
  assert.throws(() => h.change(s => edit(s, 'remove')));
  h.undo();
  h.change(s => edit(s, 'duplicate'));
  assert.equal(h.future.length, 0);
  for (let i = 0; i < 60; i++) h.change(s => { s.frames[0][1] = i; });
  assert.equal(h.past.length, 40);
});
test('collections preserve existing IDs and the firmware ID budget', () => {
  assert.equal(collection('sleepy_stars'), '');
  assert.equal(makePackId('bedtime', 'stars'), 'bedtime__stars');
  assert.equal(collection('bedtime__stars'), 'bedtime');
  assert.equal(makePackId('', 'a'.repeat(24)).length, 24);
  for (const group of ['bad name', 'a__b', 'g_', 'x'.repeat(22)]) {
    assert.throws(() => makePackId(group, 'stars'));
  }
  assert.throws(() => makePackId('abc', ''));
});
test('Cloud Nap round-trips through the existing firmware codec', () => {
  const s = cloudNap();
  const encoded = encodePack(s.frames, s.duration, s.boop);
  const sample = readFileSync(new URL('../../examples/artwork/Cloud-Nap.svp', import.meta.url));
  assert.deepEqual(encoded, new Uint8Array(sample));
  const out = decodePack(encoded);
  assert.deepEqual(out.frames, s.frames);
  assert.equal(loopLength(out), 4);
  assert.notDeepEqual(out.frames[0], out.frames.at(-1));
});
test('GIF timing is bounded and respects variable delays when sampling', () => {
  assert.deepEqual(timing([100, 300, 500]), {indices: [0,1,2], duration: 300});
  assert.equal(timing([1]).duration, 250);
  assert.equal(timing([9000]).duration, 5000);
  assert.deepEqual(timing(Array(16).fill(200)).indices, [0,2,4,6,8,10,12,14]);
  assert.equal(timing([1000, ...Array(10).fill(10)]).indices[1], 0);
});
test('preflight rejects malformed, oversized and excessive GIFs before decode', () => {
  const header = Buffer.from('47494638396101000100800000ff00000000ff', 'hex');
  const image = Buffer.from('21f904001e0000002c0000000001000100000202440100', 'hex');
  const gif = n => Buffer.concat([header, ...Array(n).fill(image), Buffer.from([59])]);
  assert.deepEqual(inspectGif(gif(2)), {w: 1, h: 1, delays: [300,300]});
  for (const bad of [gif(0), gif(121), gif(1).slice(0, -2), Buffer.from('x')]) {
    assert.throws(() => inspectGif(bad));
  }
  const huge = gif(2);
  huge.writeUInt16LE(5000, 6);
  assert.throws(() => inspectGif(huge));
});
