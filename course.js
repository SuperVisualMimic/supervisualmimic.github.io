import { createSheets } from './sheets.js';

const clamp = (value) => Math.max(0, Math.min(1, value));
// Share of the pinned scroll that assembles the course. Past it the rollout
// plays in real time and further scrolling only leaves the scene.
const BUILD = 0.6;

export function initializeCourse() {
  const track = document.querySelector('.course-track');
  if (!track) return;
  const pin = track.querySelector('.course-pin');
  const canvas = document.querySelector('#course-canvas');
  const labels = track.querySelector('.course-labels');
  const line = document.querySelector('#course-line');
  const controls = track.querySelector('.course-controls');
  const button = document.querySelector('#course-play');
  const slider = document.querySelector('#course-scrub');
  const chapterBar = track.querySelector('.film-chapters');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const portrait = matchMedia('(max-aspect-ratio: 19/25)');
  const sheets = createSheets(canvas, {
    ahead: 2,
    warm: 12,
    retries: 3,
    onReady: (index) => spec && Math.floor(frame / spec.framesPerSheet) === index && paint(),
    onError: (index) => spec && Math.floor(frame / spec.framesPerSheet) === index && fallback(),
  });
  let spec, layout, last, tags, chapters;
  let frame = -1,
    painted = -1,
    position = 0,
    target = 0;
  // 'scroll': the frame follows the page. 'play': it follows the clock. 'hold': it waits.
  let mode = 'hold';
  let scrollRequest = 0,
    chaseRequest = 0,
    playRequest = 0,
    lastTime = 0;
  let visible = false,
    near = false,
    resume = false,
    heldAt = null,
    caption = '';

  function setButton(playing) {
    button.setAttribute('aria-label', playing ? 'Pause the course' : 'Play the course');
    button.querySelector('use').setAttribute('href', playing ? '#pause' : '#play');
  }
  function halt() {
    cancelAnimationFrame(playRequest);
    cancelAnimationFrame(chaseRequest);
    playRequest = chaseRequest = 0;
    lastTime = 0;
    resume = false;
    setButton(false);
  }
  function fallback() {
    halt();
    mode = 'hold';
    sheets.clear();
    canvas.hidden = true;
    controls.hidden = true;
    labels.hidden = true;
    track.classList.remove('live');
  }

  function buildLabels() {
    const tag = (kind, title, detail) => {
      const element = document.createElement('div');
      element.className = 'course-tag ' + kind;
      const name = document.createElement('b');
      name.textContent = title;
      element.append(name);
      if (detail) {
        const more = document.createElement('span');
        more.textContent = detail;
        element.append(more);
      }
      labels.append(element);
      return element;
    };
    labels.textContent = '';
    labels.classList.toggle('beside', layout === 'tall');
    tags = {
      boxes: spec.familiar.map((item, k) => {
        const element = tag('obstacle', item.name, `in ${item.trainingCourses} training courses`);
        element.style.setProperty('--dot', spec.colors[k]);
        return element;
      }),
      pairs: spec.transitions.map(() => tag('pair', 'New transition')),
      start: tag('mark', 'Start'),
      finish: tag('mark end', 'Finish'),
    };
  }
  function buildChapters() {
    chapterBar.textContent = '';
    chapters = spec.chapters.map((chapter) => {
      const element = document.createElement('button');
      element.type = 'button';
      element.textContent = chapter.name;
      element.addEventListener('click', () => {
        heldAt = scrollY;
        play(chapter.frame);
      });
      chapterBar.append(element);
      return { ...chapter, element };
    });
  }
  function place(element, point, show) {
    const inside = point && point[0] > 30 && point[0] < 970 && point[1] > 70 && point[1] < 965;
    element.classList.toggle('on', Boolean(show && inside));
    if (!inside) return;
    element.style.left = point[0] / 10 + '%';
    element.style.top = point[1] / 10 + '%';
  }
  // Labels belong to the picture, so they follow the frame that is painted.
  function placeLabels() {
    const f = painted;
    const anchors = spec.anchors;
    const wide = spec.overview[f] > 72;
    const intro = f < spec.introFrames;
    const detail = spec.lineupShot[f] > 50;
    const boxes = layout === 'tall' ? anchors.sides : anchors.boxes;
    tags.boxes.forEach((element, k) => {
      element.classList.toggle('detail', detail);
      place(element, boxes[f][k], intro || wide);
    });
    tags.pairs.forEach((element, k) => {
      place(element, anchors.pairs[f][k], wide && f >= spec.landing[k + 1] + 3);
    });
    place(tags.start, anchors.start[f], wide && spec.route[f] > 4);
    place(tags.finish, anchors.finish[f], wide && spec.route[f] >= 100);
  }
  function annotate() {
    slider.value = frame;
    slider.style.setProperty('--progress', (frame / last) * 100 + '%');
    const text = spec.captions.findLast(([first]) => frame >= first)?.[1] ?? '';
    if (text !== caption) {
      caption = text;
      line.textContent = text;
      line.classList.remove('fresh');
      void line.offsetWidth;
      line.classList.add('fresh');
    }
    const current = chapters.findLast((chapter) => frame >= chapter.frame);
    for (const chapter of chapters) {
      if (chapter === current) chapter.element.setAttribute('aria-current', 'step');
      else chapter.element.removeAttribute('aria-current');
    }
    const seconds = Math.max(0, (frame - spec.introFrames) / spec.fps);
    slider.setAttribute(
      'aria-valuetext',
      frame < spec.introFrames
        ? `Building the course, frame ${frame + 1} of ${spec.introFrames}`
        : `${current.name}, ${seconds.toFixed(1)} seconds into the rollout`,
    );
  }
  function paint(direction = 1) {
    if (!spec || frame < 0) return;
    if (!sheets.draw(frame, direction)) return;
    canvas.hidden = false;
    canvas.dataset.frame = frame;
    painted = frame;
    labels.hidden = false;
    placeLabels();
  }
  function show(value) {
    if (!spec) return;
    const next = Math.round(Math.max(0, Math.min(last, value)));
    const direction = next >= frame ? 1 : -1;
    position = Math.max(0, Math.min(last, value));
    if (next !== frame) {
      frame = next;
      annotate();
    }
    paint(direction);
  }

  function tick(now) {
    playRequest = 0;
    if (mode !== 'play') return;
    const elapsed = lastTime ? Math.min(now - lastTime, 64) : 0;
    lastTime = now;
    const next = Math.min(last, position + (elapsed * spec.fps) / 1000);
    // A frame that has not arrived is waited for, never skipped.
    if (sheets.ready(Math.round(next))) show(next);
    else paint();
    if (position >= last) {
      halt();
      mode = 'hold';
      return;
    }
    playRequest = requestAnimationFrame(tick);
  }
  function play(from) {
    if (!spec) return;
    halt();
    mode = 'play';
    setButton(true);
    show(from >= last ? 0 : from);
    playRequest = requestAnimationFrame(tick);
  }
  function pause() {
    halt();
    mode = 'hold';
  }
  // Scrubbing eases toward the scroll position, so a wheel notch reads as motion.
  function chase() {
    if (chaseRequest) return;
    const step = () => {
      chaseRequest = 0;
      if (mode !== 'scroll') return;
      const gap = target - position;
      show(Math.abs(gap) < 0.4 ? target : position + gap * 0.24);
      if (position !== target) chaseRequest = requestAnimationFrame(step);
    };
    chaseRequest = requestAnimationFrame(step);
  }
  function progress() {
    const rect = track.getBoundingClientRect();
    const top = parseFloat(getComputedStyle(pin).top) || 0;
    return clamp((top - rect.top) / Math.max(1, rect.height - pin.offsetHeight));
  }
  // The first picture, chosen once the scene is within reach of the viewport.
  function settle() {
    if (!spec || !near || frame >= 0) return;
    sheets.fetchAhead(0, spec.introFrames + 24);
    if (reduced.matches) show(spec.posterFrame);
    else if (progress() < BUILD) {
      mode = 'scroll';
      target = (progress() / BUILD) * (spec.introFrames - 1);
      show(target);
    } else show(last);
  }
  function update() {
    scrollRequest = 0;
    if (!spec || !near || reduced.matches) return;
    if (frame < 0) return settle();
    const p = progress();
    if (p < BUILD) {
      // A press on a control holds until the reader scrolls on.
      if (mode !== 'scroll' && heldAt !== null && Math.abs(scrollY - heldAt) < 40) return;
      heldAt = null;
      target = (p / BUILD) * (spec.introFrames - 1);
      if (mode !== 'scroll') {
        halt();
        mode = 'scroll';
        show(target);
      } else chase();
    } else if (mode === 'scroll') {
      // The course is built: run it once from where the build stands.
      if (visible) play(Math.max(position, 0));
      else {
        halt();
        mode = 'hold';
        resume = true;
        show(spec.introFrames - 1);
      }
    }
  }
  function scheduleScroll() {
    if (!scrollRequest) scrollRequest = requestAnimationFrame(update);
  }

  async function selectLayout() {
    const next = portrait.matches ? 'tall' : 'wide';
    if (layout === next) return;
    layout = next;
    const oldFrame = frame;
    halt();
    mode = 'hold';
    spec = null;
    sheets.use(null);
    canvas.hidden = true;
    controls.hidden = true;
    labels.hidden = true;
    track.classList.remove('live');
    if (!sheets.supported) return;
    try {
      const response = await fetch('media/course-' + next + '-sequence.json');
      if (!response.ok) throw new Error('Unavailable course sequence');
      const loaded = await response.json();
      if (layout !== next) return;
      spec = loaded;
      last = spec.frameCount - 1;
      sheets.use(spec);
      slider.max = last;
      frame = painted = -1;
      caption = '';
      buildLabels();
      buildChapters();
      controls.hidden = false;
      track.classList.add('live');
      if (oldFrame >= 0) show(oldFrame);
      else settle();
    } catch {
      if (layout === next) fallback();
    }
  }

  button.addEventListener('click', () => {
    if (!spec) return;
    heldAt = scrollY;
    if (mode === 'play') pause();
    else play(position);
  });
  slider.addEventListener('input', () => {
    if (!spec) return;
    heldAt = scrollY;
    halt();
    mode = 'hold';
    show(Number(slider.value));
  });
  new IntersectionObserver(
    ([entry]) => {
      visible = entry.intersectionRatio >= 0.4;
      if (!spec) return;
      if (!visible && mode === 'play') {
        halt();
        mode = 'hold';
        resume = true;
      } else if (visible && resume && !document.hidden) {
        play(position);
      }
      if (!entry.isIntersecting) sheets.clear();
    },
    { threshold: [0, 0.4] },
  ).observe(pin);
  // Nothing is fetched until the scene is about a screen away.
  new IntersectionObserver(
    ([entry]) => {
      near = entry.isIntersecting;
      if (near) settle();
    },
    { rootMargin: '120% 0px' },
  ).observe(track);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && mode === 'play') {
      halt();
      mode = 'hold';
      resume = true;
    } else if (!document.hidden && resume && visible) play(position);
  });
  window.addEventListener('scroll', scheduleScroll, { passive: true });
  window.addEventListener('resize', scheduleScroll);
  portrait.addEventListener('change', selectLayout);
  reduced.addEventListener('change', () => {
    if (!spec) return;
    halt();
    mode = 'hold';
    if (reduced.matches) show(spec.posterFrame);
    else scheduleScroll();
  });
  selectLayout();
}
