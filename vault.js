const clamp = (value) => Math.max(0, Math.min(1, value));

export function initializeVault() {
  const track = document.querySelector('.hero-track');
  const pin = track.querySelector('.hero-pin');
  const mast = document.querySelector('.masthead');
  const details = track.querySelector('.hero-details');
  const controls = track.querySelector('.vault-controls');
  const letters = track.querySelector('.name-letters');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const portrait = matchMedia('(max-aspect-ratio: 19/25)');
  const canvas = document.querySelector('#vault-canvas');
  const playback = track.querySelector('.vault-playback');
  const button = document.querySelector('#vault-play');
  const slider = document.querySelector('#vault-frame');
  const phase = document.querySelector('#vault-phase');
  const ctx = canvas.getContext('2d', { alpha: false });
  const cache = new Map();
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
    cache.clear();
    canvas.hidden = true;
    playback.hidden = true;
  }
  function loadSheet(index) {
    if (index < 0 || index >= spec.sheets.length || cache.has(index)) return;
    const image = new Image();
    const entry = { image, ready: false };
    cache.set(index, entry);
    image.src = 'media/' + spec.sheets[index];
    image
      .decode()
      .then(() => {
        if (cache.get(index) !== entry) return;
        entry.ready = true;
        if (Math.floor(frame / spec.framesPerSheet) === index) paint();
      })
      .catch(() => {
        if (cache.get(index) !== entry) return;
        cache.delete(index);
        if (Math.floor(frame / spec.framesPerSheet) === index) fallback();
      });
  }
  function paint(direction = 1) {
    if (!spec || playback.hidden) return;
    if (frame === spec.posterFrame) {
      canvas.hidden = true;
      if (!reduced.matches && track.getBoundingClientRect().bottom > 0) {
        loadSheet(Math.floor(frame / spec.framesPerSheet));
      }
      return;
    }
    const index = Math.floor(frame / spec.framesPerSheet);
    const adjacent = index + direction;
    for (const key of cache.keys()) if (key !== index && key !== adjacent) cache.delete(key);
    loadSheet(index);
    loadSheet(adjacent);
    const entry = cache.get(index);
    if (!entry?.ready) return;
    const local = frame % spec.framesPerSheet;
    ctx.drawImage(
      entry.image,
      (local % spec.columns) * spec.width,
      Math.floor(local / spec.columns) * spec.height,
      spec.width,
      spec.height,
      0,
      0,
      spec.width,
      spec.height,
    );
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
    const travel = reduced.matches ? 0 : clamp(progress / 0.46);
    setFrame((spec.frameCount - 1) * travel, force);
  }
  function update(force = false) {
    scrollRequest = 0;
    const rect = track.getBoundingClientRect();
    const p = clamp(-rect.top / Math.max(1, rect.height - pin.offsetHeight));
    if (p === progress && !force) return;
    progress = p;
    const title = stage(p, 0.33, 0.47);
    const detail = stage(p, 0.81, 0.92);
    const chrome = 1 - stage(p, 0.3, 0.45);
    track.style.setProperty(
      '--scene-shade',
      (0.75 * stage(p, 0.29, 0.48) + 0.1 * stage(p, 0.64, 0.84)).toFixed(4),
    );
    track.style.setProperty('--title-opacity', title.toFixed(4));
    track.style.setProperty('--name-open', stage(p, 0.62, 0.82).toFixed(4));
    track.style.setProperty('--detail-opacity', detail.toFixed(4));
    track.style.setProperty('--controls-opacity', chrome.toFixed(4));
    details.classList.toggle('ready', detail > 0);
    details.inert = detail < 0.2;
    controls.inert = chrome < 0.1;
    mast.classList.toggle('past-intro', p >= 0.91);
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
    cache.clear();
    stop();
    canvas.hidden = true;
    playback.hidden = true;
    if (!ctx) return;
    try {
      const response = await fetch('media/parkour-' + width + '-sequence.json');
      if (!response.ok) throw new Error('Unavailable vault sequence');
      const next = await response.json();
      if (layout !== width) return;
      spec = next;
      canvas.width = spec.width;
      canvas.height = spec.height;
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
      cache.clear();
    }
  }).observe(pin);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && playing) stop();
  });
  window.addEventListener('scroll', scheduleScroll, { passive: true });
  window.addEventListener('resize', scheduleScroll);
  portrait.addEventListener('change', selectLayout);
  reduced.addEventListener('change', () => update(true));
  update();
  selectLayout();
}
