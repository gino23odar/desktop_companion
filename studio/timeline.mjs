import {WIDTH, HEIGHT, FRAME_BYTES, MAX_FRAMES, expand} from './artwork-model.mjs';

export function colorByte(hex) {
  const rgb = Number.parseInt(hex.slice(1), 16);
  return ((rgb >> 16) & 224) | ((rgb >> 11) & 28) | ((rgb >> 6) & 3);
}

export function colorHex(byte) {
  return '#' + expand(byte).slice(0, 3).map(v => v.toString(16).padStart(2, '0')).join('');
}

export function collection(id) {
  const i = id.indexOf('__');
  return i > 0 && i + 2 < id.length ? id.slice(0, i) : '';
}

export function makePackId(group, name) {
  if (group && (!/^[a-z0-9_-]+$/.test(group) || group.includes('__') || group.endsWith('_'))) {
    throw Error('Use a short collection name without double or trailing underscores.');
  }
  const id = group ? group + '__' + name : name;
  if (!name || !/^[a-z0-9_-]{1,24}$/.test(id)) {
    throw Error('Use 1–24 lowercase letters, digits, underscores or hyphens for the full pack ID.');
  }
  return id;
}

export function blank(color) {
  return new Uint8Array(FRAME_BYTES).fill(color);
}

// A stroke joins pointer samples so fast mouse movement will not leave holes.
export function stroke(frame, start, end, color, size = 1) {
  const dx = end.x - start.x, dy = end.y - start.y;
  const steps = Math.max(Math.abs(dx), Math.abs(dy), 1);
  const radius = (size - 1) / 2;
  for (let i = 0; i <= steps; i++) {
    const x = start.x + Math.round(dx * i / steps);
    const y = start.y + Math.round(dy * i / steps);
    for (let yy = Math.max(0, y - radius); yy <= Math.min(HEIGHT - 1, y + radius); yy++) {
      for (let xx = Math.max(0, x - radius); xx <= Math.min(WIDTH - 1, x + radius); xx++) {
        frame[yy * WIDTH + xx] = color;
      }
    }
  }
}

export function flood(frame, {x, y}, color) {
  const initial = y * WIDTH + x, old = frame[initial];
  if (old === color) return;
  const stack = [initial];
  frame[initial] = color;
  function visit(i) {
    if (frame[i] === old) {
      frame[i] = color;
      stack.push(i);
    }
  }
  while (stack.length) {
    const i = stack.pop();
    if (i % WIDTH) visit(i - 1);
    if (i % WIDTH !== WIDTH - 1) visit(i + 1);
    if (i >= WIDTH) visit(i - WIDTH);
    if (i + WIDTH < FRAME_BYTES) visit(i + WIDTH);
  }
}

export function loopLength(state) {
  return state.frames.length - Number(state.boop);
}

// Keep the boop out of loop edits. Uncheck the boop option to reorder it.
export function canEdit(state, action) {
  const {frames, index, boop} = state;
  const loop = loopLength(state);
  switch (action) {
    case 'add': case 'duplicate': return frames.length < MAX_FRAMES;
    case 'remove': return loop > 1 || (boop && index === loop);
    case 'left': return index > 0 && index < loop;
    case 'right': return index + 1 < loop;
    default: return false;
  }
}

export function edit(state, action, frame) {
  if (!canEdit(state, action)) throw Error('That edit would break the loop or exceed eight frames.');
  const {frames, index} = state;
  if (action === 'remove') {
    if (index === loopLength(state)) state.boop = false;
    frames.splice(index, 1);
    state.index = Math.min(index, frames.length - 1);
  } else if (action === 'add' || action === 'duplicate') {
    const insert = action === 'add' ? loopLength(state) : Math.min(index + 1, loopLength(state));
    frames.splice(insert, 0, action === 'add' ? frame : frames[index].slice());
    state.index = insert;
  } else {
    const target = index + (action === 'left' ? -1 : 1);
    [frames[index], frames[target]] = [frames[target], frames[index]];
    state.index = target;
  }
}

export class History {
  past = [];
  future = [];
  constructor(state) { this.state = state; }
  change(update) {
    const next = structuredClone(this.state);
    update(next);
    this.past.push(this.state);
    if (this.past.length > 40) this.past.shift();
    this.state = next;
    this.future.length = 0;
  }
  undo() {
    if (this.past.length) {
      this.future.push(this.state);
      this.state = this.past.pop();
    }
  }
  redo() {
    if (this.future.length) {
      this.past.push(this.state);
      this.state = this.future.pop();
    }
  }
}
