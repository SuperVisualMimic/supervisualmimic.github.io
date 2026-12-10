import { createSheets } from './sheets.js';

const clamp = (value) => Math.max(0, Math.min(1, value));

function tag(labels, kind, html) {
  const element = document.createElement('div');
  element.className = 'stage-tag ' + kind;
  element.innerHTML = html;
  labels.append(element);
  return element;
}
function place(element, point, show) {
  const inside = point && point[0] > 30 && point[0] < 970 && point[1] > 70 && point[1] < 965;
  element.classList.toggle('on', Boolean(show && inside));
  if (!inside) return;
  element.style.left = point[0] / 10 + '%';
  element.style.top = point[1] / 10 + '%';
}

// What each stage writes over its picture. A labeler builds its tags once and
// returns the function that places them for a painted frame. The text comes
// from the sequence's own metadata.
const labelers = {
  // The course: obstacle names, the two new transitions, start and finish.
  course(spec, layout, labels) {
    const boxes = spec.familiar.map((item) =>
      tag(labels, 'obstacle', `<b>${item.name}</b><span>in ${item.trainingCourses} training courses</span>`),
    );
    const pairs = spec.transitions.map(() => tag(labels, 'pair', '<b>New transition</b>'));
    const start = tag(labels, 'mark', '<b>Start</b>');
    const finish = tag(labels, 'mark end', '<b>Finish</b>');
    const anchors = spec.anchors;
    const tops = layout === 'tall' ? anchors.sides : anchors.boxes;
    return (f) => {
      const wide = spec.overview[f] > 72;
      const intro = f < spec.introFrames;
      const detail = spec.lineupShot[f] > 50;
      boxes.forEach((element, k) => {
        element.classList.toggle('detail', detail);
        place(element, tops[f][k], intro || wide);
      });
      pairs.forEach((element, k) => place(element, anchors.pairs[f][k], wide && f >= spec.landing[k + 1] + 3));
      place(start, anchors.start[f], wide && spec.route[f] > 4);
      place(finish, anchors.finish[f], wide && spec.route[f] >= 100);
    };
  },
  // The probes: what the close view measures, and how many probes read a surface.
  probes(spec, layout, labels) {
    const cm = (metres) => String(Math.round(metres * 1000) / 10);
    // Each symbol of the paper's figure, with what it stands for.
    const reach = tag(labels, 'measure reach', `<i>ρ</i><span>reach</span><b>${cm(spec.reachMeters)} cm</b>`);
    const gap = tag(
      labels,
      'measure gap',
      `<i>d<sub>p</sub></i><span>clearance</span><b>${cm(spec.selected.clearanceMeters)} cm</b>`,
    );
    const normal = tag(labels, 'measure normal', '<i class="vector">n<sub>p</sub></i><span>surface normal</span>');
    const count = tag(labels, 'count', '');
    const anchors = spec.anchors;
    return (f) => {
      const [, around, clearance, arrow] = spec.parts[f];
      place(reach, anchors.reach[f], around > 45);
      place(gap, anchors.gap[f], clearance > 45);
      place(normal, anchors.normal[f], arrow > 45);
      const counting = spec.shown[f] > 90 && spec.close[f] < 20;
      if (counting) count.innerHTML = `<b>${spec.active[f]}</b> of ${spec.probes} in reach`;
      place(count, anchors.head[f], counting);
    };
  },
  // The simulators: each render's name over its part of the picture, and
  // which of them carries the robot.
  transfer(spec, layout, labels) {
    const names = spec.simulators.map((name) => tag(labels, 'sim', `<b>${name}</b>`));
    return (f) =>
      names.forEach((element, k) => {
        element.classList.toggle('now', spec.band[f] === k);
        place(element, spec.anchors.bands[f][k], true);
      });
  },
};

export function initializeStages() {
  for (const track of document.querySelectorAll('.stage-track')) initializeStage(track);
}

// A pinned picture whose timeline is the scroll position. The sequence's
// metadata says which frame each stretch of the scroll ends on.
function initializeStage(track) {
  const name = track.dataset.stage;
  const pin = track.querySelector('.stage-pin');
  const canvas = track.querySelector('.stage-canvas');
  const labels = track.querySelector('.stage-labels');
  const line = track.querySelector('.stage-line');
  const controls = track.querySelector('.stage-controls');
  const button = track.querySelector('.stage-play');
  const slider = track.querySelector('.stage-scrub');
  const chapterBar = track.querySelector('.film-chapters');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const portrait = matchMedia('(max-aspect-ratio: 19/25)');
  const sheets = createSheets(canvas, {
    ahead: 3,
    warm: 24,
    retries: 3,
    onReady: (index) => spec && Math.floor(frame / spec.framesPerSheet) === index && paint(),
    onError: (index) => spec && Math.floor(frame / spec.framesPerSheet) === index && fallback(),
  });
  let spec, layout, last, chapters, label;
  let frame = -1,
    painted = -1,
    position = 0,
    target = 0;
  // Play moves the page itself so that the scroll position stays the timeline.
  // With reduced motion the scene is not pinned and Play runs it in place.
  let playing = false,
    playAt = 0,
    drivenY = 0,
    lastTime = 0;
  let scrollRequest = 0,
    chaseRequest = 0,
    playRequest = 0;
  let near = false,
    caption = '';

  function setButton(active) {
    button.setAttribute('aria-label', active ? 'Pause' : 'Play');
    button.querySelector('use').setAttribute('href', active ? '#pause' : '#play');
  }
  function stop() {
    cancelAnimationFrame(playRequest);
    playRequest = 0;
    playing = false;
    lastTime = 0;
    setButton(false);
  }
  function fallback() {
    stop();
    sheets.clear();
    canvas.hidden = true;
    controls.hidden = true;
    labels.hidden = true;
  }

  function buildLabels() {
    labels.textContent = '';
    labels.classList.toggle('beside', layout === 'tall');
    label = labelers[name](spec, layout, labels);
  }
  function buildChapters() {
    chapterBar.textContent = '';
    chapters = spec.chapters.map((chapter) => {
      const element = document.createElement('button');
      element.type = 'button';
      element.textContent = chapter.name;
      element.addEventListener('click', () => play(chapter.frame));
      chapterBar.append(element);
      return { ...chapter, element };
    });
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
    slider.setAttribute('aria-valuetext', `${current.name}, frame ${frame + 1} of ${spec.frameCount}`);
  }
  function paint(direction = 1, request = true) {
    if (!spec || frame < 0) return;
    if (!sheets.draw(frame, direction, request)) return;
    canvas.hidden = false;
    canvas.dataset.frame = frame;
    painted = frame;
    labels.hidden = false;
    // Labels belong to the picture, so they follow the frame that is painted.
    label(painted);
  }
  function show(value, request = true) {
    if (!spec) return;
    const next = Math.round(Math.max(0, Math.min(last, value)));
    const direction = next >= frame ? 1 : -1;
    position = Math.max(0, Math.min(last, value));
    if (next !== frame) {
      frame = next;
      annotate();
    }
    paint(direction, request);
  }

  // Scroll position and frame, each from the other.
  function span() {
    const top = parseFloat(getComputedStyle(pin).top) || 0;
    const rect = track.getBoundingClientRect();
    return { start: rect.top + scrollY - top, length: Math.max(1, rect.height - pin.offsetHeight) };
  }
  function frameAt(y) {
    const { start, length } = span();
    const total = spec.scroll.reduce((sum, [, share]) => sum + share, 0);
    let rest = clamp((y - start) / length) * total;
    let from = 0;
    for (const [to, share] of spec.scroll) {
      if (rest <= share) return from + (to - from) * (rest / share);
      rest -= share;
      from = to;
    }
    return last;
  }
  function scrollFor(value) {
    const { start, length } = span();
    const total = spec.scroll.reduce((sum, [, share]) => sum + share, 0);
    let before = 0;
    let from = 0;
    for (const [to, share] of spec.scroll) {
      if (to > from && value <= to) {
        before += share * ((value - from) / (to - from));
        break;
      }
      before += share;
      from = to;
    }
    return start + (before / total) * length;
  }
  function scrollToFrame(value) {
    drivenY = scrollFor(value);
    window.scrollTo({ top: drivenY, behavior: 'instant' });
  }

  function tick(now) {
    playRequest = 0;
    if (!playing) return;
    const pinned = !reduced.matches;
    // The reader's own scrolling takes the timeline back.
    if (pinned && Math.abs(scrollY - drivenY) > 6) return stop();
    const elapsed = lastTime ? Math.min(now - lastTime, 64) : 0;
    lastTime = now;
    const next = Math.min(last, playAt + (elapsed * spec.fps) / 1000);
    // A frame that has not arrived is waited for, never skipped.
    if (sheets.ready(Math.round(next))) playAt = next;
    if (pinned) scrollToFrame(playAt);
    show(playAt);
    if (playAt >= last) return stop();
    playRequest = requestAnimationFrame(tick);
  }
  function play(from) {
    if (!spec) return;
    stop();
    cancelAnimationFrame(chaseRequest);
    chaseRequest = 0;
    playing = true;
    playAt = from >= last ? 0 : from;
    setButton(true);
    if (!reduced.matches) scrollToFrame(playAt);
    show(playAt);
    playRequest = requestAnimationFrame(tick);
  }
  // The picture eases toward the scroll position, so a wheel notch reads as motion.
  function chase() {
    if (chaseRequest) return;
    const step = () => {
      chaseRequest = 0;
      if (playing || !spec) return;
      const gap = target - position;
      const next = Math.abs(gap) < 0.4 ? target : position + gap * 0.3;
      // Sheets flown past in a fast scrub are not asked for.
      show(next, Math.abs(next - position) <= 6);
      if (position !== target) chaseRequest = requestAnimationFrame(step);
    };
    chaseRequest = requestAnimationFrame(step);
  }
  // The first picture, chosen once the scene is within reach of the viewport.
  function settle() {
    if (!spec || !near || frame >= 0) return;
    target = reduced.matches ? spec.posterFrame : frameAt(scrollY);
    sheets.fetchAhead(Math.max(0, target - 24), target + 104);
    show(target);
  }
  function update() {
    scrollRequest = 0;
    if (!spec || !near || reduced.matches) return;
    if (frame < 0) return settle();
    if (playing) return;
    target = frameAt(scrollY);
    chase();
  }
  function scheduleScroll() {
    if (!scrollRequest) scrollRequest = requestAnimationFrame(update);
  }

  async function selectLayout() {
    const next = portrait.matches ? 'tall' : 'wide';
    if (layout === next) return;
    layout = next;
    stop();
    spec = null;
    sheets.use(null);
    canvas.hidden = true;
    controls.hidden = true;
    labels.hidden = true;
    if (!sheets.supported) return;
    try {
      const response = await fetch(`media/${name}-${next}-sequence.json`, { cache: 'no-cache' });
      if (!response.ok) throw new Error('Unavailable sequence');
      const loaded = await response.json();
      if (layout !== next) return;
      spec = loaded;
      last = spec.frameCount - 1;
      sheets.use(spec);
      slider.max = last;
      const held = reduced.matches ? frame : -1;
      frame = painted = -1;
      caption = '';
      buildLabels();
      buildChapters();
      controls.hidden = false;
      if (held >= 0) show(held);
      else settle();
    } catch {
      if (layout === next) fallback();
    }
  }

  button.addEventListener('click', () => {
    if (!spec) return;
    if (playing) stop();
    else play(position);
  });
  slider.addEventListener('input', () => {
    if (!spec) return;
    stop();
    const value = Number(slider.value);
    if (!reduced.matches) scrollToFrame(value);
    target = value;
    show(value);
  });
  for (const type of ['wheel', 'touchstart'])
    window.addEventListener(type, () => playing && !reduced.matches && stop(), { passive: true });
  new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) return;
    if (playing) stop();
    sheets.clear();
  }).observe(pin);
  // Nothing is fetched until the scene is about a screen away.
  new IntersectionObserver(
    ([entry]) => {
      near = entry.isIntersecting;
      if (near) settle();
    },
    { rootMargin: '120% 0px' },
  ).observe(track);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && playing) stop();
  });
  window.addEventListener('scroll', scheduleScroll, { passive: true });
  window.addEventListener('resize', scheduleScroll);
  portrait.addEventListener('change', selectLayout);
  reduced.addEventListener('change', () => {
    if (!spec) return;
    stop();
    if (reduced.matches) show(spec.posterFrame);
    else scheduleScroll();
  });
  selectLayout();
}
