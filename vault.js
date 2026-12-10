import { createSheets } from './sheets.js';

const clamp = (value) => Math.max(0, Math.min(1, value));

export function initializeVault() {
  const track = document.querySelector('.hero-track');
  const pin = track.querySelector('.hero-pin');
  const mast = document.querySelector('.masthead');
  const details = track.querySelector('.hero-details');
  const controls = track.querySelector('.vault-controls');
  const letters = track.querySelector('.name-letters');
  const gpu = track.querySelector('.gpu');
  const pane = track.querySelector('.gpu-window');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const portrait = matchMedia('(max-aspect-ratio: 19/25)');
  // On a very wide or very tall screen the opening shows the whole frame, not a crop of it.
  const extreme = matchMedia('(min-aspect-ratio: 13/5), (max-aspect-ratio: 2/5)');
  // The scroll, as fractions of the track: the vault, the pull back to the
  // card, what the card did, the card alone, then the card rising as the name
  // and the lines around it come in under it.
  const VAULT = 0.44;
  const PULL = [0.22, 0.47];
  const CARD = [0.27, 0.43];
  const STAT = [0.41, 0.5];
  const RISE = [0.57, 0.71];
  const TITLE = [0.6, 0.71];
  const NAME = [0.73, 0.84];
  const DETAIL = [0.84, 0.92];
  const CHROME = [0.17, 0.26];
  const canvas = document.querySelector('#vault-canvas');
  const playback = track.querySelector('.vault-playback');
  const button = document.querySelector('#vault-play');
  const slider = document.querySelector('#vault-frame');
  const phase = document.querySelector('#vault-phase');
  const sheetOf = (index) => Math.floor(index / spec.framesPerSheet);
  const sheets = createSheets(canvas, {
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
  // How much larger than its place in the card the window is when it fills
  // the screen, and how far its centre then lies from where it rests.
  let fill = 1,
    shiftX = 0,
    shiftY = 0;
  // How far below its resting place the card stands while it is alone on the screen.
  let lift = 0;

  // The card and its window where they rest, read with the card's transform taken off.
  function measureCard() {
    pin.classList.add('framed');
    gpu.style.transform = 'none';
    const frame = pin.getBoundingClientRect();
    const card = gpu.getBoundingClientRect();
    const glass = pane.getBoundingClientRect();
    const across = frame.width / glass.width;
    const down = frame.height / glass.height;
    // A hair over, so that no edge of the card shows beside a full screen.
    fill = extreme.matches ? Math.min(across, down) : Math.max(across, down) * 1.002;
    shiftX = frame.left + frame.width / 2 - (glass.left + glass.width / 2);
    shiftY = frame.top + frame.height / 2 - (glass.top + glass.height / 2);
    // Alone, the card sits in the middle of the screen under the masthead.
    const bar = mast.getBoundingClientRect().height;
    lift = frame.top + bar + (frame.height - bar) / 2 - (card.top + card.height / 2);
    track.style.setProperty('--lift', `${lift.toFixed(1)}px`);
    gpu.style.transformOrigin = `${glass.left + glass.width / 2 - card.left}px ${glass.top + glass.height / 2 - card.top}px`;
  }
  // The camera pulls back toward one fixed point, so the window shrinks and
  // drifts to its place in the card at one rate. The card comes to rest in the
  // middle of the screen and rises from there when the name arrives.
  function frameCard(pull, rise) {
    const scale = Math.pow(fill, 1 - pull);
    const away = fill > 1.001 ? (scale - 1) / (fill - 1) : 1 - pull;
    const x = shiftX * away;
    const y = shiftY * away + lift * (1 - rise) * (1 - away);
    gpu.style.transform =
      pull >= 1 && rise >= 1 ? 'none' : `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px) scale(${scale.toFixed(5)})`;
  }

  function measureName() {
    track.style.setProperty('--visual-width', letters.getBoundingClientRect().width + 'px');
  }
  new ResizeObserver(measureName).observe(letters);
  measureName();

  function stage(p, start, end) {
    if (reduced.matches) return p >= (start + end) / 2 ? 1 : 0;
    const t = clamp((p - start) / (end - start));
    return t * t * (3 - 2 * t);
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
    const name =
      frame < 20
        ? 'Approach'
        : frame < 25
          ? 'Takeoff'
          : frame < 32
            ? 'Airborne'
            : frame < 40
              ? 'Hand plant'
              : frame < 49
                ? 'Landing'
                : 'Run-out';
    phase.textContent = name;
    slider.value = frame;
    slider.setAttribute('aria-valuetext', name + ', frame ' + (frame + 1) + ' of ' + spec.frameCount);
    slider.style.setProperty('--progress', (frame / (spec.frameCount - 1)) * 100 + '%');
  }
  function fallback() {
    stop();
    sheets.clear();
    canvas.hidden = true;
    playback.hidden = true;
  }
  function paint(direction = 1) {
    if (!spec || playback.hidden) return;
    if (frame === spec.posterFrame) {
      canvas.hidden = true;
      if (!reduced.matches && track.getBoundingClientRect().bottom > 0) sheets.load(frame);
      return;
    }
    if (!sheets.draw(frame, direction)) return;
    canvas.hidden = false;
    canvas.dataset.frame = frame;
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
    if (!spec) return;
    const travel = reduced.matches ? 0 : clamp(progress / VAULT);
    setFrame((spec.frameCount - 1) * travel, force);
  }
  function update(force = false) {
    scrollRequest = 0;
    const rect = track.getBoundingClientRect();
    const p = clamp(-rect.top / Math.max(1, rect.height - pin.offsetHeight));
    if (p === progress && !force) return;
    progress = p;
    const title = stage(p, ...TITLE);
    const detail = stage(p, ...DETAIL);
    const chrome = 1 - stage(p, ...CHROME);
    const rise = stage(p, ...RISE);
    frameCard(stage(p, ...PULL), rise);
    track.style.setProperty('--rise', rise.toFixed(4));
    track.style.setProperty('--gpu-opacity', stage(p, ...CARD).toFixed(4));
    track.style.setProperty('--stat-opacity', stage(p, ...STAT).toFixed(4));
    track.style.setProperty('--title-opacity', title.toFixed(4));
    track.style.setProperty('--name-open', stage(p, ...NAME).toFixed(4));
    track.style.setProperty('--detail-opacity', detail.toFixed(4));
    track.style.setProperty('--controls-opacity', chrome.toFixed(4));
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
    canvas.hidden = true;
    playback.hidden = true;
    if (!sheets.supported) return;
    try {
      const response = await fetch('media/parkour-' + width + '-sequence.json');
      if (!response.ok) throw new Error('Unavailable vault sequence');
      const next = await response.json();
      if (layout !== width) return;
      spec = next;
      sheets.use(spec);
      slider.max = spec.frameCount - 1;
      playback.hidden = false;
      if (manual && Number.isFinite(oldFrame)) setFrame(oldFrame, true);
      else if (track.getBoundingClientRect().bottom > 0) syncScene(true);
      else setFrame(spec.posterFrame, true);
    } catch {
      if (layout === width) fallback();
    }
  }
  function tick(now) {
    if (!playing) return;
    if (lastTime)
      playPosition = Math.min(
        spec.frameCount - 1,
        playPosition + (Math.min(now - lastTime, 64) * spec.fps) / 1000,
      );
    lastTime = now;
    setFrame(playPosition);
    if (playPosition >= spec.frameCount - 1) stop();
    else playRequest = requestAnimationFrame(tick);
  }
  button.addEventListener('click', () => {
    if (!spec) return;
    if (playing) return stop();
    playPosition = manual && frame < spec.frameCount - 1 ? frame : 0;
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
  // The card's place and size follow the window's, so both are measured again with it.
  function reframe() {
    measureCard();
    update(true);
  }
  window.addEventListener('scroll', scheduleScroll, { passive: true });
  window.addEventListener('resize', reframe);
  new ResizeObserver(reframe).observe(pin);
  portrait.addEventListener('change', selectLayout);
  extreme.addEventListener('change', reframe);
  reduced.addEventListener('change', () => update(true));
  measureCard();
  update();
  selectLayout();
}
