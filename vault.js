import { createSheets } from './sheets.js';

const clamp = (value) => Math.max(0, Math.min(1, value));

// The opening: one rendered shot that follows the scroll. The vault fills the
// screen, the camera draws back over every skill and on over 4,096
// environments to the chip whose face they stand on, and the graphics card
// closes over it and turns. Then the picture itself draws back to its frame
// above the name.
export function initializeVault() {
  const track = document.querySelector('.hero-track');
  const pin = track.querySelector('.hero-pin');
  const box = track.querySelector('.hero-frame');
  const mast = document.querySelector('.masthead');
  const details = track.querySelector('.hero-details');
  const controls = track.querySelector('.vault-controls');
  const captions = track.querySelector('.shot-captions');
  const lines = [...captions.children];
  const letters = track.querySelector('.name-letters');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const portrait = matchMedia('(max-aspect-ratio: 19/25)');
  // On a very wide or very tall screen the opening shows the whole frame, not a crop of it.
  const extreme = matchMedia('(min-aspect-ratio: 13/5), (max-aspect-ratio: 2/5)');
  // The scroll, as fractions of the track. The shot's frames take the first
  // SHOT of it, shared out among its parts by the sequence's metadata. After
  // it the picture settles into its frame and the name comes in under it.
  const SHOT = 0.77;
  const SETTLE = [0.775, 0.875];
  const TITLE = [0.855, 0.905];
  const NAME = [0.91, 0.95];
  const DETAIL = [0.95, 0.988];
  const canvas = document.querySelector('#vault-canvas');
  const playback = track.querySelector('.vault-playback');
  const button = document.querySelector('#vault-play');
  const slider = document.querySelector('#vault-frame');
  const phase = document.querySelector('#vault-phase');
  const sheetOf = (index) => Math.floor(index / spec.framesPerSheet);
  const sheets = createSheets(canvas, {
    ahead: 3,
    warm: 16,
    retries: 2,
    onReady: (index) => spec && sheetOf(frame) === index && paint(),
    onError: (index) => spec && sheetOf(frame) === index && fallback(),
  });
  let spec,
    layout,
    frame,
    progress = -1,
    scrollRequest = 0,
    playRequest = 0;
  let playing = false,
    lastTime = 0,
    playPosition = 0,
    manual = false;
  // How much larger than its frame the picture is when it fills the screen,
  // and how far its centre then lies from where it rests.
  let fill = 1,
    shiftX = 0,
    shiftY = 0;
  // With reduced motion the opening is a still: the end of the shot over the name.
  let still = false;

  function measureName() {
    track.style.setProperty('--visual-width', letters.getBoundingClientRect().width + 'px');
  }
  new ResizeObserver(measureName).observe(letters);
  measureName();

  // The frame where it rests, read with its transform taken off.
  function measureFrame() {
    pin.classList.add('framed');
    box.style.transform = 'none';
    const screen = pin.getBoundingClientRect();
    const rest = box.getBoundingClientRect();
    const across = screen.width / rest.width;
    const down = screen.height / rest.height;
    // A hair over, so that no edge shows beside a full screen.
    fill = extreme.matches ? Math.min(across, down) : Math.max(across, down) * 1.002;
    shiftX = screen.left + screen.width / 2 - (rest.left + rest.width / 2);
    shiftY = screen.top + screen.height / 2 - (rest.top + rest.height / 2);
  }
  // Drawing back toward one fixed point: the picture shrinks and drifts to its frame at one rate.
  function settle(amount) {
    const scale = Math.pow(fill, 1 - amount);
    const away = fill > 1.001 ? (scale - 1) / (fill - 1) : 1 - amount;
    box.style.transform =
      amount >= 1
        ? 'none'
        : `translate(${(shiftX * away).toFixed(2)}px, ${(shiftY * away).toFixed(2)}px) scale(${scale.toFixed(5)})`;
  }

  function stage(p, start, end) {
    const t = clamp((p - start) / (end - start));
    return t * t * (3 - 2 * t);
  }
  // Which frame a place in the scroll shows: each part of the shot has its share of the scroll.
  function frameAt(p) {
    const total = spec.scroll.reduce((sum, [, share]) => sum + share, 0);
    let rest = clamp(p / SHOT) * total;
    let from = 0;
    for (const [to, share] of spec.scroll) {
      if (rest <= share) return from + (to - from) * (rest / share);
      rest -= share;
      from = to;
    }
    return spec.frameCount - 1;
  }
  // Where in the scroll the vault ends, for its controls to leave by.
  function vaultEnd() {
    if (!spec) return 0.14;
    const total = spec.scroll.reduce((sum, [, share]) => sum + share, 0);
    return (SHOT * spec.scroll[0][1]) / total;
  }
  function stop() {
    cancelAnimationFrame(playRequest);
    playRequest = 0;
    playing = false;
    lastTime = 0;
    button.setAttribute('aria-label', 'Play vault');
    button.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#play"/></svg>';
  }
  function updateLabel() {
    const last = spec.vaultFrames - 1;
    const shown = Math.min(frame, last);
    const at = shown / last;
    const name =
      at < 0.3
        ? 'Approach'
        : at < 0.4
          ? 'Takeoff'
          : at < 0.5
            ? 'Airborne'
            : at < 0.63
              ? 'Hand plant'
              : at < 0.78
                ? 'Landing'
                : 'Run-out';
    phase.textContent = name;
    slider.value = shown;
    slider.setAttribute('aria-valuetext', name + ', frame ' + (shown + 1) + ' of ' + spec.vaultFrames);
    slider.style.setProperty('--progress', (shown / last) * 100 + '%');
  }
  function fallback() {
    stop();
    sheets.clear();
    canvas.hidden = true;
    captions.hidden = true;
    playback.hidden = true;
    pin.classList.remove('running');
  }
  // Follow the frame that actually reached the screen, even on slow connections.
  function caption() {
    const { sixteen, grid, build, rest } = spec.starts;
    const cuts = [sixteen + 5, grid + 14, build + 8, rest - 17];
    const index = lines.findIndex((_, i) => frame >= cuts[i] && frame < cuts[i + 1]);
    captions.hidden = index < 0;
    if (captions.hidden) return;
    const enter = stage(frame, cuts[index], cuts[index] + 12);
    const leave = stage(frame, cuts[index + 1] - 12, cuts[index + 1]);
    captions.style.setProperty('--caption-opacity', enter - leave);
    captions.style.setProperty('--caption-rise', (1 - enter - leave) * 66 + '%');
    lines.forEach((line, i) => {
      line.hidden = i !== index;
    });
  }
  function paint(direction = 1) {
    if (!spec || playback.hidden || still) return;
    if (frame === spec.posterFrame) {
      canvas.hidden = true;
      caption();
      pin.classList.remove('running');
      if (track.getBoundingClientRect().bottom > 0) sheets.load(frame);
      return;
    }
    if (!sheets.draw(frame, direction)) return;
    canvas.hidden = false;
    canvas.dataset.frame = frame;
    caption();
    // The still first picture under the canvas would show as a hairline at its edge.
    pin.classList.add('running');
  }
  function setFrame(value, force = false) {
    if (!spec) return;
    const next = Math.round(value);
    if (!force && frame === next) return;
    const direction = next >= frame ? 1 : -1;
    frame = next;
    updateLabel();
    paint(direction);
  }
  function syncScene(force = false) {
    if (!spec || still) return;
    setFrame(frameAt(progress), force);
  }
  function update(force = false) {
    scrollRequest = 0;
    const rect = track.getBoundingClientRect();
    if (still) {
      mast.classList.toggle('past-intro', rect.bottom < innerHeight * 0.6);
      return;
    }
    const p = clamp(-rect.top / Math.max(1, rect.height - pin.offsetHeight));
    if (p === progress && !force) return;
    progress = p;
    const title = stage(p, ...TITLE);
    const detail = stage(p, ...DETAIL);
    const end = vaultEnd();
    const chrome = 1 - stage(p, end * 0.82, end);
    settle(stage(p, ...SETTLE));
    track.style.setProperty('--title-opacity', title.toFixed(4));
    track.style.setProperty('--name-open', stage(p, ...NAME).toFixed(4));
    track.style.setProperty('--detail-opacity', detail.toFixed(4));
    track.style.setProperty('--controls-opacity', chrome.toFixed(4));
    track.style.setProperty('--shade-opacity', (1 - stage(p, 0.68, SHOT)).toFixed(4));
    details.classList.toggle('ready', detail > 0);
    details.inert = detail < 0.2;
    controls.inert = chrome < 0.1;
    mast.classList.toggle('past-intro', p >= DETAIL[1]);
    if (playing) stop();
    manual = false;
    // A deep link below the introduction only needs the static poster.
    if (rect.bottom > 0) syncScene();
  }
  function scheduleScroll() {
    if (!scrollRequest) scrollRequest = requestAnimationFrame(() => update());
  }
  async function selectLayout() {
    const width = portrait.matches ? 'tall' : 'wide';
    if (layout === width) return;
    layout = width;
    const oldFrame = frame;
    spec = null;
    sheets.use(null);
    stop();
    captions.hidden = true;
    pin.classList.remove('running');
    canvas.hidden = true;
    playback.hidden = true;
    if (!sheets.supported) return;
    try {
      const response = await fetch('media/opening-' + width + '-sequence.json', { cache: 'no-cache' });
      if (!response.ok) throw new Error('Unavailable opening sequence');
      const next = await response.json();
      if (layout !== width) return;
      spec = next;
      sheets.use(spec);
      slider.max = spec.vaultFrames - 1;
      playback.hidden = false;
      if (manual && Number.isFinite(oldFrame)) setFrame(oldFrame, true);
      else if (track.getBoundingClientRect().bottom > 0) syncScene(true);
      else setFrame(spec.posterFrame, true);
      update(true);
    } catch {
      if (layout === width) fallback();
    }
  }
  // Play and the slider run the vault alone, in place.
  function tick(now) {
    if (!playing) return;
    const last = spec.vaultFrames - 1;
    if (lastTime) playPosition = Math.min(last, playPosition + (Math.min(now - lastTime, 64) * spec.fps) / 1000);
    lastTime = now;
    setFrame(playPosition);
    if (playPosition >= last) stop();
    else playRequest = requestAnimationFrame(tick);
  }
  button.addEventListener('click', () => {
    if (!spec) return;
    if (playing) return stop();
    playPosition = manual && frame < spec.vaultFrames - 1 ? frame : 0;
    manual = playing = true;
    button.setAttribute('aria-label', 'Pause vault');
    button.innerHTML =
      '<svg class="icon" aria-hidden="true" viewBox="0 0 16 16"><path d="M5 3v10M11 3v10" stroke-width="3"/></svg>';
    setFrame(playPosition);
    playRequest = requestAnimationFrame(tick);
  });
  slider.addEventListener('input', () => {
    if (playing) stop();
    manual = true;
    setFrame(Number(slider.value));
  });
  new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) {
      if (playing) stop();
      sheets.clear();
    }
  }).observe(pin);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && playing) stop();
  });
  // The frame's place and size follow the window's, so they are measured again with it.
  function reframe() {
    still = reduced.matches;
    track.classList.toggle('still', still);
    if (still) {
      stop();
      for (const name of ['--title-opacity', '--name-open', '--detail-opacity']) {
        track.style.removeProperty(name);
      }
      details.inert = false;
      box.style.transform = 'none';
      canvas.hidden = true;
    } else {
      measureFrame();
    }
    progress = -1;
    update(true);
  }
  window.addEventListener('scroll', scheduleScroll, { passive: true });
  window.addEventListener('resize', reframe);
  new ResizeObserver(reframe).observe(pin);
  portrait.addEventListener('change', selectLayout);
  extreme.addEventListener('change', reframe);
  reduced.addEventListener('change', reframe);
  reframe();
  selectLayout();
}
