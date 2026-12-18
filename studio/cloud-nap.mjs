// Original RGB332 starter pack. All five frames are editable, including the reaction.
import {blank, colorByte} from './timeline.mjs';

function scene(phase) {
  const reaction = phase === 4;
  const dy = [0, -1, -2, -1, -3][phase];
  const ink = colorByte('#402349'), pink = colorByte('#ffbed0'), light = colorByte('#fff0df');
  const rose = colorByte('#e96a93'), blush = colorByte('#ff8a93'), gold = colorByte('#ffcb4c');
  const sky = colorByte('#242569'), violet = colorByte('#4945a2'), lavender = colorByte('#a58de4');
  const pixels = blank(sky);
  function rect(x, y, w, h, c) {
    for (let row = Math.max(0, y); row < Math.min(60, y+h); row++) {
      pixels.fill(c, row*80 + Math.max(x, 0), row*80 + Math.min(80, x+w));
    }
  }
  function oval(x, y, rx, ry, color) {
    for (let i = -ry; i <= ry; i++) {
      const half = Math.round(rx * Math.sqrt(1 - (i*i)/(ry*ry)));
      rect(x-half, y+i, 2*half+1, 1, color);
    }
  }
  function sprite(x, y, shape, color) {
    shape.forEach((row, j) => [...row].forEach((v, i) => {
      if (v === '#') rect(x+i, y+j, 1, 1, color);
    }));
  }
  const heart = ['.##.##.', '#######', '#######', '.#####.', '..###..', '...#...'];
  rect(0, 21, 80, 39, violet);
  rect(0, 35, 80, 25, lavender);
  oval(66, 11, 7, 7, gold);
  oval(69, 9, 6, 6, sky);
  for (const [i, [x, y]] of [[5,14],[13,5],[19,23],[27,9],[39,5],[52,7],[58,24],[72,28],[7,31],[76,4],[11,19],[22,3],[49,14],[4,3],[33,14],[56,16]].entries()) {
    const size = (phase+i)%4 === 0 ? 2 : (phase+i)%4 === 1 ? 1 : 0;
    rect(x-size, y, 2*size+1, 1, gold);
    rect(x, y-size, 1, 2*size+1, size ? light : gold);
  }
  for (const [x,y,r] of [[0,38,12],[11,39,8],[18,44,7],[64,42,9],[78,38,13]]) {
    oval(x, y, r, r, colorByte('#8181d9'));
  }
  function cloud(x, y, r) {
    oval(x, y, r, r, light);
    oval(x, y+3, r, r-1, colorByte('#d5ceff'));
  }
  for (const [x,y,r] of [[1,44,10],[15,49,12],[32,51,11],[64,50,12],[78,44,11]]) cloud(x,y,r);
  rect(0, 51, 80, 9, colorByte('#d5ceff'));
  // Ears and the outer curve of the face.
  for (const [x, y, r] of [[25,21+dy,7],[54,19+dy,6]]) {
    oval(x, y, r, 7, ink);
    oval(x, y, r-2, 5, pink);
    oval(x, y+1, r-3, 3, rose);
  }
  const y = 32 + dy;
  oval(40,y,22,17,ink);
  oval(40,y,20,15,blush);
  oval(40,y-1,20,14,pink);
  rect(31,y-12,6,1,light);
  rect(29,y-11,2,1,light);
  for (const x of [30,50]) {
    if (reaction) {
      oval(x, y-1, 2, 3, ink);
      rect(x,y-3,1,2,light);
    } else {
      sprite(x-3, y-2, ['#.....#','##...##','.#####.','..###..'], ink);
    }
    oval(x + (x < 40 ? -3 : 3), y+3, 4, 2, blush);
  }
  oval(40,y+4,7,5,ink);
  oval(40,y+4,6,4,rose);
  oval(40,y+3,6,3,blush);
  for (const x of [37,42]) rect(x,y+2,2,3,ink);
  if (reaction) {
    for (const [x, yy] of [[10,15],[36,3],[60,21]]) sprite(x, yy, heart, rose);
  } else {
    sprite(12, 12+dy, ['#####','...#.','..#..','.#...','#####'],light);
    sprite(8, 21+dy, ['###','.#.','###'],light);
  }
  for (const [x,yy,r] of [[4,58,12],[19,53,9],[29,52,8],[41,55,10],[56,51,9],[68,55,10],[78,56,8]]) cloud(x,yy,r);
  for (const x of [27,53]) {
    oval(x,44,5,4,ink);
    oval(x,44,4,3,pink);
    rect(x-2,45,1,2,rose);
    rect(x+1,45,1,2,rose);
  }
  return pixels;
}

export function cloudNap() {
  return {frames: [0,1,2,3,4].map(scene), duration: 550, boop: true, index: 0};
}
