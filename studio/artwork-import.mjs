import {WIDTH, HEIGHT, MAX_FRAMES, quantize} from './artwork-model.mjs';

function fit(source, width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  const scale = Math.min(WIDTH / width, HEIGHT / height);
  const w = Math.max(1, Math.round(width * scale)), h = Math.max(1, Math.round(height * scale));
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(source, Math.floor((WIDTH - w) / 2), Math.floor((HEIGHT - h) / 2), w, h);
  return quantize(ctx.getImageData(0, 0, WIDTH, HEIGHT).data);
}

export async function stillFrame(file) {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 5 * 1024 ** 2) {
    throw Error('Choose PNG, JPEG or WebP up to 5 MiB.');
  }
  const img = await createImageBitmap(file);
  try {
    if (img.width > 4096 || img.height > 4096) throw Error('Use an image up to 4096 × 4096.');
    return fit(img, img.width, img.height);
  } finally { img.close(); }
}

// Inspect dimensions and sub-block boundaries before handing compressed data to the browser.
export function inspectGif(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  function check(ok) { if (!ok) throw Error('Invalid or incomplete GIF.'); }
  const word = i => view.getUint16(i, true);
  const tableSize = flags => (flags & 128) ? 3 * (2 << (flags & 7)) : 0;
  check(bytes.length >= 13 && /^GIF8[79]a$/.test(String.fromCharCode(...bytes.subarray(0, 6))));
  const w = word(6), h = word(8);
  if (!w || !h || w > 1024 || h > 1024) throw Error('GIF must be at most 1024 × 1024.');
  let pos = 13 + tableSize(bytes[10]), delay = 100;
  const delays = [];
  function blocks() {
    while (pos < bytes.length) {
      const n = bytes[pos++];
      if (n === 0) return;
      pos += n;
    }
    check(false);
  }
  while (pos < bytes.length) {
    const tag = bytes[pos++];
    if (tag === 0x3b) {
      check(delays.length > 0);
      return {w, h, delays};
    }
    if (tag === 0x21) {
      const label = bytes[pos++];
      if (label === 0xf9) {
        check(bytes[pos] === 4 && pos + 5 < bytes.length);
        delay = word(pos + 2) * 10 || 100;
      }
      blocks();
      continue;
    }
    check(tag === 0x2c && pos + 10 <= bytes.length);
    check(word(pos + 4) > 0 && word(pos + 6) > 0);
    check(word(pos) + word(pos + 4) <= w && word(pos + 2) + word(pos + 6) <= h);
    delays.push(delay);
    if (delays.length > 120 || delays.length * w * h > 16_777_216) {
      throw Error('Shorten or resize the GIF (120 frames and 16 megapixels total).');
    }
    delay = 100;
    pos += 10 + tableSize(bytes[pos + 8]); // descriptor, optional palette and LZW code size
    blocks();
  }
  check(false);
}

export function timing(delays) {
  const total = delays.reduce((sum, d) => sum + d, 0);
  const count = Math.min(delays.length, MAX_FRAMES);
  const indices = [];
  let index = 0, end = delays[0];
  for (let i = 0; i < count; i++) {
    // Keep every source frame for small GIFs. Sample longer animations in time order.
    while (index + 1 < delays.length && end <= i * total / count) end += delays[++index];
    indices.push(delays.length <= count ? i : index);
  }
  return {indices, duration: Math.max(250, Math.min(5000, Math.round(total / count)))};
}

export async function gifPack(file) {
  if (file.size > 5 * 1024 ** 2) throw Error('Choose a GIF up to 5 MiB.');
  const data = new Uint8Array(await file.arrayBuffer());
  const {w, h, delays} = inspectGif(data);
  if (!globalThis.ImageDecoder || !await ImageDecoder.isTypeSupported('image/gif')) {
    throw Error('GIF decoding unavailable. Use a compatible browser over HTTPS or add individual images.');
  }
  const decoder = new ImageDecoder({data, type: 'image/gif', preferAnimation: true});
  try {
    await decoder.tracks.ready;
    const {indices, duration} = timing(delays);
    const frames = [];
    for (const frameIndex of indices) {
      const {image} = await decoder.decode({frameIndex});
      try { frames.push(fit(image, w, h)); } finally { image.close(); }
    }
    return {frames, duration, boop: false, sourceCount: delays.length};
  } finally { decoder.close(); }
}
