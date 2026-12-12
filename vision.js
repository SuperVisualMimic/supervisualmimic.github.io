import { Downloads } from './web_demo/src/load.js';

export async function initializeVision(section) {
  const canvas = section.querySelector('canvas');
  if (!canvas.getContext('webgl2', { antialias: true })) return;
  const downloads = new Downloads();
  const [{ createVisionScene }, meta, record] = await Promise.all([
    import('./vision-scene.js'),
    downloads.json('web_demo/assets/meta.json'),
    downloads.json('media/vision-vault.json.gz'),
  ]);
  const draw = createVisionScene(canvas, meta, record);
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const views = section.querySelectorAll('[data-view]');
  const button = section.querySelector('.vision-play');
  const jump = section.querySelector('.vision-jump');
  const scrub = section.querySelector('input');
  const label = section.querySelector('.vision-phase');
  const last = record.frames.length - 1;
  const freeze = record.atLimit[Math.floor(record.atLimit.length / 2)];
  let position = record.poster;
  let stopAt = null;
  let orbit = 0;
  // The first time the scene comes into view, unfold the image into 3D once.
  let auto = !motion.matches;
  let phase = auto ? 1 : 0;
  let target = phase;
  let visible = false, previous = 0, request = 0;
  let painted = -1, lastPhase, lastOrbit;
  let rotated = false;

  function animate() {
    if (!request && !document.hidden && visible) request = requestAnimationFrame(tick);
  }
  function tick(now) {
    request = 0;
    const elapsed = previous ? Math.min(64, now - previous) : 0;
    previous = now;
    if (stopAt !== null) {
      // Half speed, advancing only through recorded poses.
      position = Math.min(stopAt, position + elapsed / (2000 * record.dt));
      if (position === stopAt) playTo(null);
    }
    const step = elapsed / 1250;
    phase = phase < target ? Math.min(target, phase + step) : Math.max(target, phase - step);
    render();
    if (stopAt !== null || phase !== target) animate();
    else previous = 0;
  }
  function render(force = false) {
    const index = Math.round(position);
    const atLimit = stopAt === null && record.atLimit.includes(index);
    if (section.classList.contains('at-limit') !== atLimit) {
      section.classList.toggle('at-limit', atLimit);
      jump.textContent = atLimit ? 'Back to approach' : 'Pause mid-vault';
    }
    canvas.parentElement.classList.toggle('show-hint',
      !rotated && phase === 0 && index === record.poster && stopAt === null);
    // At half speed each pose lasts 40 ms. Avoid redrawing it on every
    // display refresh unless the visitor or the camera is moving.
    if (!force && index === painted && phase === lastPhase && orbit === lastOrbit) return;
    if (index !== painted) {
      const step = record.first + index;
      const name = step < 158 ? 'Approach' : step < 177 ? 'Takeoff' : step < 203 ? 'Vault' : 'Landing';
      if (label.textContent !== name) label.textContent = name;
      scrub.value = index;
      scrub.style.setProperty('--progress', (100 * index / last) + '%');
      scrub.setAttribute('aria-valuetext', name + ', ' + (index * record.dt).toFixed(2) + ' seconds');
    }
    draw(index, phase, orbit * Math.PI / 180);
    painted = index;
    lastPhase = phase;
    lastOrbit = orbit;
  }
  function choose(next) {
    target = next;
    if (motion.matches) phase = target;
    views.forEach((view, index) => view.setAttribute('aria-pressed', String(index === target)));
    if (target === 0) {
      canvas.tabIndex = 0;
      canvas.removeAttribute('aria-hidden');
    } else {
      canvas.removeAttribute('tabindex');
      canvas.setAttribute('aria-hidden', 'true');
    }
    animate();
  }
  function playTo(end) {
    stopAt = end;
    const playing = stopAt !== null;
    button.setAttribute('aria-label', playing ? 'Pause vault' : 'Play vault at half speed');
    button.querySelector('use').setAttribute('href', playing ? '#pause' : '#play');
    if (playing) animate();
  }
  views.forEach((view, index) => view.addEventListener('click', () => {
    auto = false;
    choose(index);
  }));
  button.addEventListener('click', () => {
    auto = false;
    if (position >= last) position = 0;
    playTo(stopAt === null ? last : null);
    render();
  });
  jump.addEventListener('click', () => {
    auto = false;
    if (section.classList.contains('at-limit')) {
      position = record.poster;
    } else if (motion.matches || stopAt === freeze) {
      playTo(null);
      position = freeze;
    } else {
      if (position >= freeze) position = record.poster;
      playTo(freeze);
    }
    render();
  });
  scrub.max = last;
  scrub.addEventListener('input', () => {
    auto = false;
    playTo(null);
    position = Number(scrub.value);
    render();
  });
  setupOrbit(canvas, (degrees) => {
    rotated = true;
    orbit = degrees;
    animate();
  });
  motion.addEventListener('change', () => {
    if (auto) choose(0);
    auto = false;
    playTo(null);
    phase = target;
    render();
  });
  canvas.addEventListener('webglcontextlost', () => {
    playTo(null);
    canvas.hidden = true;
    section.classList.remove('ready', 'at-limit');
  });
  canvas.addEventListener('webglcontextrestored', () => {
    canvas.hidden = false;
    render(true);
    section.classList.add('ready');
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) playTo(null);
    else animate();
  });
  canvas.hidden = false;
  choose(target);
  render();
  section.classList.add('ready');
  new ResizeObserver(() => render(true)).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (!visible) {
      playTo(null);
      return;
    }
    if (auto && entry.intersectionRatio >= 0.6) {
      auto = false;
      choose(0);
    }
    animate();
  }, { threshold: [0, 0.6] }).observe(canvas);
}

function setupOrbit(canvas, move) {
  let degrees = 0, start;
  function turn(value) {
    degrees = Math.max(-60, Math.min(60, value));
    canvas.setAttribute('aria-valuenow', Math.round(degrees));
    canvas.setAttribute('aria-valuetext', Math.round(degrees) + ' degrees');
    move(degrees);
  }
  canvas.addEventListener('pointerdown', (event) => {
    if (canvas.tabIndex < 0 || !event.isPrimary || event.button !== 0) return;
    start = { x: event.clientX, degrees };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (start && canvas.tabIndex === 0 && canvas.hasPointerCapture(event.pointerId)) {
      turn(start.degrees + (start.x - event.clientX) * 140 / canvas.clientWidth);
    }
  });
  canvas.addEventListener('lostpointercapture', () => { start = null; });
  canvas.addEventListener('keydown', (event) => {
    const keys = {
      ArrowLeft: degrees - 5, ArrowRight: degrees + 5, ArrowDown: degrees - 5, ArrowUp: degrees + 5,
      Home: -60, End: 60, Escape: 0,
    };
    if (!(event.key in keys)) return;
    event.preventDefault();
    turn(keys[event.key]);
  });
  canvas.addEventListener('dblclick', () => turn(0));
}
