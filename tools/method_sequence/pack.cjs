// Composite the 42-second method film offline so the page only decodes a muted video.
// With Node 22, ffmpeg, and @napi-rs/canvas 1.2.1 installed, run
// node tools/method_sequence/pack.cjs /tmp/loop media
const { createCanvas, loadImage, GlobalFonts } = require('@napi-rs/canvas');
const { readFileSync, writeFileSync } = require('node:fs');
const { join } = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');

const [, , source, out] = process.argv;
const read = (name) => readFileSync(join(source, name));
const { hand, probes, normal, palm } = JSON.parse(read('anchors.json'));
const depth = read('depth.u8');
const contactDepth = read('contact-depth.u8');
const width = 1440,
  height = 810,
  fps = 25,
  length = fps * 42;
const screen = createCanvas(width, height),
  ctx = screen.getContext('2d');
GlobalFonts.registerFromPath(join(__dirname, '../../fonts/instrument-sans.woff2'), 'Instrument');

const white = '#f6fbff',
  cyan = '#6aecf3',
  gold = '#ffb56b',
  navy = '#041024';
const clamp = (x) => Math.min(Math.max(x, 0), 1);
function ease(a, b, x) {
  const u = clamp((x - a) / (b - a));
  return u * u * (3 - 2 * u);
}
function layer(opacity, fn) {
  if (!opacity) return;
  ctx.save();
  ctx.globalAlpha *= opacity;
  fn();
  ctx.restore();
}
function text(label, x, y, size, color = white, align = 'left', weight = 600) {
  ctx.font = weight + ' ' + size + 'px Instrument';
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.fillText(label, x, y);
}
function line(points, color, weight = 4) {
  ctx.beginPath();
  for (const [x, y] of points) ctx.lineTo(x, y);
  ctx.strokeStyle = color;
  ctx.lineWidth = weight;
  ctx.stroke();
}
function spot([x, y], r, color, border = navy, weight = 3) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  if (color) {
    ctx.fillStyle = color;
    ctx.fill();
  }
  if (border) {
    ctx.strokeStyle = border;
    ctx.lineWidth = weight;
    ctx.stroke();
  }
}
function glow(point, color, radius) {
  layer(1, () => {
    ctx.shadowBlur = radius * 2;
    ctx.shadowColor = color;
    spot(point, radius, color, null);
    spot(point, radius * 0.55, white, null);
  });
}
function shade(x, y, dx, dy, alpha = 0.9) {
  const g = ctx.createLinearGradient(x, y, x + dx, y + dy);
  g.addColorStop(0, 'rgba(1,7,16,' + alpha + ')');
  g.addColorStop(1, 'rgba(1,7,16,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, width, height);
}
function target(p, t) {
  const r = 31 - 6 * ease(0, 0.5, t);
  spot(p, r, null, navy, 9);
  spot(p, r, null, gold, 5);
  spot(p, 9, gold);
  layer(1 - ease(0, 0.9, t), () => spot(p, r + 50 * t, null, gold, 4));
}

// Same two views of the handplant as panel A. Build the reference contour
// once from the alpha channel of the aligned Blender render.
function referenceOutline(image) {
  const result = createCanvas(width, height);
  const c = result.getContext('2d');
  for (let j = 0; j < 36; j++) {
    const a = (2 * Math.PI * j) / 36;
    c.drawImage(image, 5.5 * Math.cos(a), 5.5 * Math.sin(a));
  }
  c.globalCompositeOperation = 'source-in';
  c.fillStyle = gold;
  c.fillRect(0, 0, width, height);
  c.globalCompositeOperation = 'destination-out';
  c.globalAlpha = 0.86;
  c.drawImage(image, 0, 0);
  return result;
}

function opening(t, reference, contour) {
  const split = ease(0.25, 1.55, t);
  const compare = ease(4.95, 5.7, t);
  layer(1 - ease(9.55, 10, t), () => {
    shade(0, 0, 700, 0, 0.94);
    layer(1 - ease(0.17, 0.52, split), () => {
      text('4,096', 62, 139, 80);
      text('parallel simulations', 64, 198, 43);
    });
    for (let group = 0; group < 2; group++) {
      const vision = group === 0;
      const color = vision ? cyan : gold;
      const y = 241 + group * 211 + (vision ? -95 : 69) * split;
      layer(ease(0.42, 1, split), () => {
        text(vision ? 'Vision' : 'Motion tracker', 62, y - 43, 44, color);
        text('2,048', 554, y - 43, 43, white, 'right');
      });
      // One mark per simulated robot. Only the upper group renders depth.
      layer(1 - compare, () => {
        const opacity = ctx.globalAlpha;
        for (let i = 0; i < 64; i++) {
          const x = 65 + i * 6.95 + Math.floor(i / 8) * 5.6;
          const lit = i / 64 < split;
          ctx.fillStyle = lit ? color : white;
          const sweep =
            vision && lit ? Math.max(0, 1 - Math.abs(((t * 44 + 88 - i) % 87) - 11) / 11) : 0;
          ctx.globalAlpha = opacity * (0.8 + 0.2 * sweep);
          const size = 4.5 + sweep;
          for (let j = 0; j < 32; j++) {
            ctx.fillRect(x, y + j * 6.15 + Math.floor(j / 8) * 3.7, size, size);
          }
        }
      });
    }
    layer(1 - ease(4.62, 4.95, t), () => {
      const captions = ease(1.15, 1.68, t);
      layer(captions, () => {
        text('Uses a depth camera', 62, 409, 39);
        text('Follows a motion clip', 62, 773, 39);
      });
    });
    layer(compare, () => {
      depthTile(contactDepth, 0, 64, 136, 3.5);
      ctx.drawImage(reference, 689, 147, 516, 412, 52, 499, 286, 228);
      text('Depth image', 62, 393, 40);
      text('Reference pose', 62, 773, 40);
    });
    layer(ease(5.7, 6.5, t), () => {
      ctx.shadowColor = navy;
      ctx.shadowBlur = 6;
      ctx.drawImage(contour, 0, 0);
      const edge = [
        [878, 174],
        [960, 91],
        [1010, 91],
      ];
      line(edge, gold, 4);
      spot(edge[0], 7, gold, null);
      text('Reference', 1034, 104, 43, gold);
    });
  });
}

function fit(t, frame, prediction) {
  const points = probes[Math.min(frame, 40)];
  // Show the whole set on the frozen body. Keep the near arm visible in close-up.
  points.forEach((p, i) => {
    if (i === hand) return;
    const near = [41, 42, 44, 45, 46].includes(i);
    const a = ease(i / 170, 0.5 + i / 170, t) * (near ? 1 : 1 - ease(0.85, 1.6, t));
    layer(a, () => spot(p, 6 + ease(6.6, 7.7, t) * 4, cyan));
  });
  const [x, y] = points[hand];
  layer(ease(1.55, 2, t), () => {
    shade(0, height, 0, -310, 0.8);
    const lead = [
      [72, 638],
      [293, 638],
      [415, y],
      [x - 28, y],
    ];
    line(lead, navy, 8);
    line(lead, gold, 4);
    spot(lead[0], 7, gold, null);
    text('Right palm', 66, 711, 46);
    const top = normal[1] + 45;
    const left = x - 196;
    const shaft = [
      [left, y - 27],
      [left, top],
    ];
    const arrow = [
      [left - 13, top + 16],
      [left, top],
      [left + 13, top + 16],
    ];
    for (const segment of [shaft, arrow]) {
      line(segment, navy, 8);
      line(segment, gold, 4);
    }
    layer(1, () => {
      ctx.shadowBlur = 10;
      ctx.shadowColor = navy;
      text('Surface normal', left - 40, top + 14, 42, gold, 'right');
    });
    spot([976, 630], 11, white);
    text('Simulator', 1005, 644, 39);
  });
  const overlay = ease(2, 2.8, t);
  layer(overlay, () => {
    layer(0.46 + 0.17 * Math.cos(t * 5), () => ctx.drawImage(prediction, 0, 0));
    spot([976, 698], 11, cyan);
    text('8-step prediction', 1005, 712, 39, cyan);
  });
  target([x, y], 1);
}

// Same near-to-far ramp as Vision. Slot k is the actual delayed observation
// that produced action k, including the history from before the replay start.
const ramp = [
  [255, 243, 174],
  [255, 148, 61],
  [255, 94, 129],
  [166, 115, 255],
  [66, 138, 255],
];
const palette = Array.from({ length: 256 }, (_, i) => {
  const pos = (i * 4) / 255,
    k = Math.min(3, Math.floor(pos));
  return (
    'rgb(' + ramp[k].map((a, j) => Math.round(a + (ramp[k + 1][j] - a) * (pos - k))).join(',') + ')'
  );
});
function depthTile(pixels, k, x, y, scale) {
  ctx.save();
  ctx.beginPath();
  ctx.roundRect(x, y, 87 * scale, 58 * scale, 16);
  ctx.clip();
  const first = k * 87 * 58;
  for (let i = 0; i < 87 * 58; i++) {
    ctx.fillStyle = palette[pixels[first + i]];
    const col = i % 87,
      row = Math.floor(i / 87);
    ctx.fillRect(
      x + Math.round(col * scale),
      y + Math.round(row * scale),
      Math.ceil(scale),
      Math.ceil(scale),
    );
  }
  ctx.restore();
}

function sensor(k) {
  text('Depth input', 62, 105, 45);
  depthTile(depth, Math.min(31, k), 64, 151, 4);
  text('87 × 58', 65, 444, 38, '#becde0');
}

function imagine(k) {
  sensor(k);
  text(k + ' / 32', 1374, 123, 65, cyan, 'right');
  text('imagined steps', 1374, 176, 38, white, 'right');

  const trace = palm.slice(0, k + 1);
  line(trace, navy, 11);
  line(trace, cyan, 6);
  for (let i = 0; i <= k; i += 8) spot(palm[i], 7, cyan);
  glow(palm[k], cyan, 11);
}

// Panel C, one visual step. The images correspond to the same instant in
// the reference motion and the imagined rollout (168 + 17 = 185).
// The bars are a schematic of the loss, not measured activations. Holding
// the target fixed here represents stop-gradient on the motion code only.
function alignment(t, reference) {
  const slide = ease(1.35, 2.95, t);
  const adjust = ease(3.32, 5.87, t);
  const upper = 256,
    lower = 605;
  const background = ctx.createLinearGradient(0, 0, 1440, 810);
  background.addColorStop(0, '#0b2030');
  background.addColorStop(0.55, '#070f1c');
  background.addColorStop(1, '#121620');
  ctx.fillStyle = background;
  ctx.fillRect(0, 0, width, height);

  text('At the handplant', 60, 83, 54);
  text('32 numbers per code · Illustration', 1376, 79, 39, '#c1cfde', 'right');
  depthTile(depth, 17, 64, 153, 3.5);
  ctx.drawImage(reference, 689, 147, 516, 412, 65, 463, 300, 240);
  text('Depth image', 216, 411, 41, cyan, 'center');
  text('Reference pose', 216, 752, 41, gold, 'center');
  for (const [y, color] of [
    [upper, cyan],
    [lower, gold],
  ]) {
    line(
      [
        [409, y],
        [503, y],
      ],
      color,
      5,
    );
    line(
      [
        [485, y - 15],
        [503, y],
        [485, y + 15],
      ],
      color,
      5,
    );
    const pulse = ease(0.2, 1.2, t);
    layer(1 - ease(1, 1.4, t), () => glow([409 + 94 * pulse, y], color, 8));
    line(
      [
        [550, y],
        [1370, y],
      ],
      '#66748a',
      2,
    );
  }
  const build = ease(0.12, 1.38, t);
  const pitch = 25.35;
  const bar = (i, y, v, color, outline = false) => {
    const x = 559 + i * pitch;
    const size = Math.max(4, Math.abs(v * build));
    ctx.beginPath();
    ctx.roundRect(x, v < 0 ? y - size : y, 15, size, 3);
    if (outline) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.6;
      ctx.stroke();
    } else {
      ctx.fillStyle = color;
      ctx.fill();
    }
  };
  for (let i = 0; i < 32; i++) {
    const target = 62 * Math.cos(0.56 * i) - 29 * Math.sin(1.63 * i + 1);
    const error = 59 * Math.sin(i * 2.18 + 1.9);
    const visual = 0.62 * target + error;
    bar(i, lower, target, gold);
    bar(i, upper, visual + (target - visual) * adjust * 0.92, cyan);
    layer(ease(1.35, 1.75, t) * 0.86, () => {
      bar(i, lower + (upper - lower) * slide, target, gold, true);
    });
  }
  text('Vision’s code', 548, 408, 44, cyan);
  text('Tracker’s code', 548, 751, 44, gold);
  layer(1 - ease(1.48, 2.02, t), () => text('Target', 1370, 751, 41, gold, 'right'));
  layer(ease(2.93, 3.38, t), () => {
    text('Moves closer', 1370, 408, 41, white, 'right');
    text('Target for this step', 1370, 751, 39, white, 'right');
  });
}

function backward(t) {
  // Symbolic flow. The trace is the model's palm path, not gradient magnitudes.
  const progress = ease(0.14, 2.32, t);
  const k = Math.round(32 * (1 - progress));
  line(palm, cyan, 5);
  const trail = palm.slice(k);
  line(trail, navy, 12);
  line(trail, gold, 7);
  glow(palm[k], gold, 11);
  layer(ease(0.2, 0.68, t), () => {
    shade(0, height, 0, -176, 0.95);
    const stop = 288;
    const x = 1304 - (1304 - stop) * ease(1.66, 4.38, t);
    const labels = ['Renderer', 'Encoder', 'Decoder', 'Model', 'Score'];
    for (let i = 0; i < labels.length; i++) {
      const center = 146 + i * 289.5;
      text(labels[i], center, 727, 43, center >= x ? gold : white, 'center');
      if (i === 4) continue;
      const a = center + 145;
      line(
        [
          [a - 20, 712],
          [a + 20, 712],
        ],
        cyan,
      );
      line(
        [
          [a + 7, 700],
          [a + 20, 712],
          [a + 7, 724],
        ],
        cyan,
      );
    }
    line(
      [
        [1304, 746],
        [1304, 770],
        [x, 770],
      ],
      gold,
      5,
    );
    line(
      [
        [stop, 748],
        [stop, 791],
      ],
      gold,
      7,
    );
    glow([x, 770], gold, 11);
    text('Policy gradient', 64, 545, 46, gold);
    layer(ease(4, 4.44, t), () => {
      text('Stops at depth image', 64, 606, 39);
      const r = ease(4.38, 4.94, t);
      layer(1 - r, () => spot([x, 770], 15 + 39 * r, null, gold, 5));
    });
  });
}

function deploy(t) {
  layer(ease(1, 1.6, t), () => {
    shade(width, 0, -527, 0, 0.85);
    for (const [i, name] of ['Depth', 'Direction', 'Joint history'].entries()) {
      const y = 234 + i * 84;
      const a = ease(1.14 + 0.22 * i, 1.78 + 0.22 * i, t);
      layer(a, () => {
        spot([1048, y - 13], 9, cyan);
        text(name, 1082, y, 44);
      });
    }
    layer(ease(2.25, 2.86, t), () => {
      line(
        [
          [1048, 440],
          [1048, 506],
        ],
        cyan,
      );
      line(
        [
          [1034, 491],
          [1048, 506],
          [1062, 491],
        ],
        cyan,
      );
      text('One visual policy', 1028, 592, 43, cyan);
    });
  });
}

// Reuse the last decoded plate during holds. No interpolation between recorded poses.
async function composite() {
  const prediction = await loadImage(read('fit.png'));
  const reference = await loadImage(read('reference.png'));
  const contour = referenceOutline(reference);
  const ghosts = await Promise.all(
    ['ghost00', 'ghost16'].map((name) => loadImage(read(name + '.png'))),
  );
  let previous, image;
  async function plate(name, i, digits = 3) {
    const key = i === undefined ? name : name + String(i).padStart(digits, '0');
    if (previous !== key) {
      image = await loadImage(read(key + '.png'));
      previous = key;
    }
    ctx.drawImage(image, 0, 0);
  }
  const compare = (n) =>
    n >= 18 ? plate('compare') : n > 0 ? plate('widen', n, 2) : plate('run', 124);
  return async (frame) => {
    const t = frame / fps;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    if (t < 10) {
      if (frame < 124) await plate('run', frame);
      else await compare(frame - 124);
      opening(t, reference, contour);
    } else if (t < 16) {
      const i = frame - 10 * fps - 18;
      if (i <= 0) await compare(-i);
      else await plate('zoom', Math.min(i, 40));
      if (i >= 0) fit(i / fps, i, prediction);
    } else if (t >= 22 && t < 30) {
      alignment(t - 22, reference);
    } else if (t < 36) {
      const k = Math.min(32, Math.max(0, Math.floor((frame - 16 * fps - 5) / 4)));
      await plate('roll', k, 2);
      layer(0.46 * ease(1, 6, k), () => ctx.drawImage(ghosts[0], 0, 0));
      layer(0.71 * ease(17, 22, k), () => ctx.drawImage(ghosts[1], 0, 0));
      if (t < 22) imagine(k);
      else backward(t - 30);
    } else {
      const i = frame - 36 * fps;
      await plate('exit', Math.min(94, i));
      deploy(t - 36);
    }
    for (const cut of [16, 22, 30, 36]) {
      layer(0.9 * (1 - ease(0, 0.22, Math.abs(t - cut))), () => {
        ctx.fillStyle = '#010608';
        ctx.fillRect(0, 0, width, height);
      });
    }
  };
}

async function encode() {
  const draw = await composite();
  const ffmpeg = spawn(
    'ffmpeg',
    [
      '-y',
      '-loglevel',
      'error',
      '-f',
      'rawvideo',
      '-pix_fmt',
      'rgba',
      '-s',
      width + 'x' + height,
      '-framerate',
      String(fps),
      '-i',
      '-',
      '-vf',
      'scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p',
      '-color_primaries',
      'bt709',
      '-color_trc',
      'bt709',
      '-colorspace',
      'bt709',
      '-c:v',
      'libx264',
      '-crf',
      '20',
      '-x264-params',
      'aq-strength=0.65',
      '-preset',
      'slow',
      '-threads',
      '6',
      '-g',
      '50',
      '-movflags',
      '+faststart',
      join(out, 'method.mp4'),
    ],
    { stdio: ['pipe', 'inherit', 'inherit'] },
  );
  const result = once(ffmpeg, 'exit');
  try {
    for (let frame = 0; frame < length; frame++) {
      await draw(frame);
      if (frame === 200) writeFileSync(join(out, 'method.webp'), screen.toBuffer('image/webp', 84));
      if (!ffmpeg.stdin.write(screen.data())) await once(ffmpeg.stdin, 'drain');
    }
  } finally {
    ffmpeg.stdin.end();
  }
  const [status] = await result;
  if (status !== 0) throw Error('Method film failed to encode');
}
encode().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
