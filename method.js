// A silent film is the clock for both views. The map and notes also work if
// the film cannot play, and the static page has its own poster and summary.
export function initializeMethod(section, runInSimulator) {
  const video = section.querySelector('video');
  const play = section.querySelector('.method-play');
  const scrub = section.querySelector('input');
  const elapsed = section.querySelector('.method-time span');
  const views = section.querySelectorAll('[data-view]');
  const steps = [...section.querySelectorAll('article[data-start]')];
  const stages = section.querySelectorAll('.method-chapters button');
  const parts = section.querySelectorAll('.method-parts button');
  const map = section.querySelector('.method-map');
  const screen = section.querySelector('.method-screen');
  const nodes = section.querySelectorAll('[data-steps]');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const duration = Number(scrub.max);
  const autoPlay = () => !reduce.matches && !navigator.connection?.saveData;
  let chapter = -1;
  let visible = false;
  let playing = autoPlay();
  let available = true;
  let loading = false;
  let pending = 0;
  let stopAt = 0;
  let request;

  function mark(buttons, target) {
    for (const button of buttons) {
      if (Number(button.dataset.jump) === target) button.setAttribute('aria-current', 'step');
      else button.removeAttribute('aria-current');
    }
  }

  function select(index) {
    if (index === chapter) return;
    chapter = index;
    section.dataset.step = index;
    // The three views of Figure 2C explain one joint policy update.
    const stage = index >= 2 && index <= 4 ? 2 : index;
    section.dataset.stage = stage;
    mark(stages, stage);
    mark(parts, index);
    steps.forEach((step, i) => step.classList.toggle('current', i === index));
    map.setAttribute('aria-label', steps[index].dataset.name + ' diagram');
    for (const node of nodes) {
      node.classList.toggle('lit', node.dataset.steps.includes(String(index)));
    }
  }

  function render(time) {
    select(steps.findLastIndex((step) => time >= Number(step.dataset.start)));
    const clock = '0:' + String(Math.floor(time)).padStart(2, '0');
    scrub.value = time;
    scrub.style.setProperty('--progress', (100 * time) / duration + '%');
    if (elapsed.textContent !== clock || !scrub.hasAttribute('aria-valuetext')) {
      elapsed.textContent = clock;
      scrub.setAttribute(
        'aria-valuetext',
        steps[chapter].dataset.name + ', ' + clock + ' of 0:' + duration,
      );
    }
    // The 32 predicted steps each hold for four frames at 25 fps.
    if (chapter === 2) {
      const frame = (time - Number(steps[2].dataset.start)) * 25;
      const k = Math.max(0, Math.min(32, Math.floor((frame - 5) / 4)));
      section.style.setProperty('--rollout', (100 * k) / 32 + '%');
    }
  }

  function tick() {
    if (!video.seeking && stopAt && video.currentTime >= stopAt) {
      playing = false;
      const end = stopAt;
      stopAt = 0;
      sync();
      seek(end);
      return;
    }
    if (!video.seeking) render(video.currentTime);
    if (!video.paused) request = requestAnimationFrame(tick);
  }

  function fallback() {
    available = playing = false;
    sync();
    view('diagram');
    section.classList.add('unavailable');
  }

  async function load() {
    if (loading) return;
    loading = true;
    const url = 'media/method.mp4';
    try {
      // Static preview servers sometimes ignore Range. Chrome then considers
      // the stream unseekable. Use that one full response as a seekable blob.
      const response = await fetch(url, { headers: { Range: 'bytes=0-1' } });
      if (!response.ok) throw Error('Training film unavailable');
      video.preload = 'auto';
      video.src = response.status === 206 ? url : URL.createObjectURL(await response.blob());
    } catch {
      fallback();
    }
  }

  function sync() {
    const active = playing && available && visible && !document.hidden;
    const label = active ? 'Pause' : video.ended ? 'Replay' : 'Play';
    play.setAttribute('aria-label', label + ' training loop');
    play.querySelector('use').setAttribute('href', active ? '#pause' : '#play');
    if (!active) {
      video.pause();
    } else if (!video.readyState) {
      load();
    } else if (video.paused) {
      video.play().catch((error) => {
        // A pause or seek can interrupt a pending play request.
        if (error.name !== 'AbortError') {
          playing = false;
          sync();
        }
      });
    }
  }

  function seek(time) {
    render(time);
    pending = time;
    if (video.readyState) video.currentTime = time;
    else if (section.dataset.view === 'film') load();
  }

  function view(name) {
    section.dataset.view = name;
    if (name === 'film' && pending && !video.readyState) load();
    for (const button of views)
      button.setAttribute('aria-pressed', String(button.dataset.view === name));
  }
  views.forEach((button) => button.addEventListener('click', () => view(button.dataset.view)));
  section.querySelectorAll('[data-jump]').forEach((button) =>
    button.addEventListener('click', () => {
      const index = Number(button.dataset.jump);
      stopAt = 0;
      if (section.dataset.view === 'diagram') playing = false;
      if (button.matches('.method-link')) {
        // Let the comparison settle for reading. With reduced motion, go
        // straight to the annotated still unless replay was requested.
        playing =
          available &&
          section.dataset.view === 'film' &&
          (button.matches('.method-replay') || autoPlay());
        if (playing) stopAt = Number(steps[index + 1].dataset.start) - 0.45;
      }
      // Paused readers jump straight to an informative frame, past any fades.
      if (!available) select(index);
      else seek(Number(playing ? steps[index].dataset.start : steps[index].dataset.still));
      sync();
      if (button.matches('.method-link:not(.method-replay)')) {
        section.querySelector('.method-parts [aria-current]').focus({ preventScroll: true });
      }
      // On phones, a link below the explanation can be a full screen away
      // from the film. Keep the comparison and its legend in view together.
      const bounds = screen.getBoundingClientRect();
      if (
        bounds.top < 52 ||
        bounds.bottom > innerHeight ||
        (button.matches('.method-link') && section.offsetHeight > innerHeight)
      ) {
        screen.scrollIntoView({ block: 'start', behavior: 'instant' });
      }
    }),
  );
  play.addEventListener('click', () => {
    stopAt = 0;
    if (video.ended || video.currentTime >= duration) seek(0);
    playing = !playing;
    sync();
  });
  scrub.addEventListener('input', () => {
    stopAt = 0;
    playing = false;
    sync();
    seek(Number(scrub.value));
  });
  section.querySelector('.method-run').addEventListener('click', () => {
    runInSimulator({ terrain: 'dash_vault__run_forward_1.0s' });
  });
  section.querySelector('.method-copy').addEventListener('focusin', (event) => {
    if (!event.target.matches('a')) return;
    playing = false;
    sync();
  });
  video.addEventListener('loadedmetadata', () => {
    if (pending) video.currentTime = pending;
    sync();
  });
  video.addEventListener('loadeddata', () => section.classList.add('has-frame'));
  video.addEventListener('playing', () => {
    section.classList.add('playing');
    cancelAnimationFrame(request);
    tick();
  });
  video.addEventListener('pause', () => {
    cancelAnimationFrame(request);
    section.classList.remove('playing');
  });
  video.addEventListener('seeked', () => {
    render(video.currentTime);
    if (video.paused) sync();
  });
  video.addEventListener('ended', () => {
    playing = false;
    render(duration);
    sync();
  });
  video.addEventListener('error', fallback);
  reduce.addEventListener('change', () => {
    playing = false;
    sync();
  });
  document.addEventListener('visibilitychange', sync);
  new IntersectionObserver(
    ([entry]) => {
      visible = entry.intersectionRatio >= 0.4;
      sync();
    },
    { threshold: [0, 0.4] },
  ).observe(screen);

  view('film');
  render(0);
  section.classList.add('ready');
  video.muted = true;
  if (playing) load();
}
