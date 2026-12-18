import {WIDTH, HEIGHT, paintFrame, quantize} from './artwork-model.mjs';

// Measure actual ink instead of assuming letters sit inside the font's nominal box.
// Keep two pixels on all four edges even for accents, descenders and serif overhangs.
export function addText(frame, {text, font, position, color, size}) {
  if (!text.trim()) throw Error('Enter a caption first.');
  const canvas = document.createElement('canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  paintFrame(canvas, frame);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = color;
  for (let px = size; px >= 6; px--) {
    ctx.font = 'bold ' + px + 'px ' + font;
    const metrics = ctx.measureText(text);
    const left = metrics.actualBoundingBoxLeft;
    const top = metrics.actualBoundingBoxAscent;
    const w = Math.ceil(left + metrics.actualBoundingBoxRight);
    const h = Math.ceil(top + metrics.actualBoundingBoxDescent);
    if (w > WIDTH - 6 || h > HEIGHT - 6) continue;
    const y = {top: 3, middle: Math.floor((HEIGHT-h)/2), bottom: HEIGHT-h-3}[position];
    ctx.fillText(text, Math.floor((WIDTH-w)/2) + left, y + top);
    return quantize(ctx.getImageData(0, 0, WIDTH, HEIGHT).data);
  }
  throw Error('Caption too wide. Try fewer characters or a different font.');
}
