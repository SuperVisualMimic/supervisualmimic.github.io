// Match the camera and telemetry timeline in tools/hardware/shots.py.
const folder = 'media/hardware/';
const fps = 60;
// The lab starts after the dimensions and the camera move, including the dissolve.
const realStart = 154;
const measuredPose = 1.3;
// The wide recordings start 80 frames before the side camera and the
// depth clock's origin. Only the wide edit includes the Blender setup.
const run = { sideStart: realStart + 80, hasSide: true, rate: 0.5 };
const takes = {
  dash: run,
  gap: run,
  step: run,
  climb: { sideStart: realStart, rate: 1 },
};
const cache = new Map();

async function fetchDepth(id) {
  const [metadata, pixels] = await Promise.all([
    fetch(folder + id + '.json'),
    fetch(folder + id + '.bin'),
  ]);
  if (!pixels.ok || !metadata.ok) throw Error('Missing depth capture');
  const times = await metadata.json();
  const values = new Uint8Array(await pixels.arrayBuffer());
  if (values.length !== times.length * 87 * 58) throw Error('Incomplete depth capture');
  return { times, values };
}

// Same 0.3 to 3 metre ramp as the simulated depth view.
function makeRamp() {
  const colors = [[255, 243, 174], [255, 148, 61], [255, 94, 129], [166, 115, 255], [66, 138, 255]];
  const ramp = new Uint8ClampedArray(256 * 4);
  for (let i = 0; i < 256; i++) {
    const u = (i / 255) * 4;
    const k = Math.min(3, Math.floor(u));
    for (let c = 0; c < 3; c++) {
      ramp[4 * i + c] = colors[k][c] + (colors[k + 1][c] - colors[k][c]) * (u - k);
    }
    ramp[4 * i + 3] = 255;
  }
  return ramp;
}

export function initializeHardware(section) {
  const find = (selector) => section.querySelector(selector);
  const viewer = find('.hw-viewer');
  const reel = find('.hw-reel');
  const frame = find('.hw-camera');
  const controls = viewer.querySelectorAll('.hw-viewer-head, .hw-source, .hw-transport, .hw-options, .hw-panel');
  const back = find('.hw-back');
  const grid = find('.hw-skills');
  const player = find('.hw-player');
  const camera = find('.hw-film');
  const source = find('.hw-source');
  const play = find('.hw-play');
  const speed = find('.hw-speed');
  const full = find('.hw-full');
  const slider = find('.stage-scrub');
  const clock = find('.hw-time');
  const duration = find('.hw-duration');
  const skills = [...section.querySelectorAll('[data-skill]')];
  const size = find('.hw-size');
  const panel = find('.hw-panel');
  const depth = find('.hw-depth');
  const angle = find('.hw-angle');
  const angleText = angle.querySelector('span');
  const toggle = find('.hw-toggle');
  const note = find('.hw-map-note');
  const ctx = find('.hw-map canvas').getContext('2d');
  const image = ctx.createImageData(87, 58);
  const ramp = makeRamp();
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let selected;
  let returning = false;
  let onScreen = false;
  let showDepth = true;
  let wanted = false;
  let manualRate = null;
  let resume = false;
  // All controls use the wide film's timeline, even on the shorter side clip.
  let offset = 0;
  let pending = null;
  let hold = null;
  let samples;
  let lastFrame = -1;
  let raf;

  function label(button, text) {
    button.title = text;
    button.setAttribute('aria-label', text);
  }

  function drawDepth(time) {
    if (depth.hidden || !samples) return;
    const { times, values } = samples;
    const ms = time * 1000;
    let index = 0;
    while (index + 1 < times.length && ms > (times[index] + times[index + 1]) / 2) index++;
    if (lastFrame === index) return;
    lastFrame = index;
    const offset = index * 87 * 58;
    for (let i = 0; i < 87 * 58; i++) {
      const color = values[offset + i] * 4;
      for (let c = 0; c < 4; c++) image.data[i * 4 + c] = ramp[color + c];
    }
    ctx.putImageData(image, 0, 0);
  }

  async function loadDepth(id) {
    note.hidden = false;
    note.textContent = 'Loading depth…';
    ctx.clearRect(0, 0, 87, 58);
    try {
      if (!cache.has(id)) cache.set(id, fetchDepth(id));
      const data = await cache.get(id);
      if (selected.dataset.skill !== id) return;
      samples = data;
      note.hidden = true;
      update();
    } catch {
      cache.delete(id);
      if (selected.dataset.skill === id) note.textContent = 'Depth unavailable';
    }
  }

  function filmTime() {
    return pending ?? (camera.currentTime + offset);
  }

  function updateAngle(take, seconds) {
    const hideAngle = !take.hasSide || seconds * fps < take.sideStart - 0.0001;
    const hidePanel = depth.hidden && hideAngle;
    if (angle.hidden !== hideAngle) angle.hidden = hideAngle;
    if (panel.hidden !== hidePanel) panel.hidden = hidePanel;
    if (hideAngle) return;
    const target = offset ? 'wide view' : 'side view';
    const text = (camera.ended ? 'Replay ' : 'Show ') + target;
    if (angleText.textContent !== text) angleText.textContent = text;
  }

  function update() {
    if (!selected) return;
    const seconds = filmTime();
    const take = takes[selected.dataset.skill];
    const approachFrame = seconds * fps - realStart;
    const studio = approachFrame < -0.0001;
    // Slow the run-up while the obstacle is still visible to the G1.
    const t = Math.min(1, Math.max(0, approachFrame / (0.8 * fps)));
    const rate = 1 + (take.rate - 1) * t * t * (3 - 2 * t);
    setRate(manualRate ?? Math.round(rate * 10) / 10);
    const tag = studio ? 'Rendered setup' : 'Hardware';
    if (source.textContent !== tag || source.hidden) {
      source.hidden = false;
      source.classList.toggle('studio', studio);
      source.textContent = tag;
    }
    // Fade the label through the cut on the film clock, including when seeking.
    source.style.opacity = reduced.matches ? 1 : Math.min(1, Math.abs(approachFrame) / 12);
    const hideDepth = studio || !showDepth;
    if (depth.hidden !== hideDepth) depth.hidden = hideDepth;
    updateAngle(take, seconds);
    if (!slider.disabled) {
      const frame = Math.round(seconds * fps);
      slider.value = frame;
      slider.style.setProperty('--progress', (100 * slider.value / slider.max) + '%');
      slider.setAttribute('aria-valuetext', seconds.toFixed(2) + ' seconds');
      clock.textContent = seconds.toFixed(2);
    }
    // A seek can end on the last frame's timestamp, while uninterrupted
    // playback ends one frame later. Both display the same camera image.
    drawDepth(Math.min(seconds, slider.max / fps) - take.sideStart / fps);
    if (!viewer.hidden && !returning) compose(camera);
  }

  function tick() {
    update();
    if (!camera.paused) raf = requestAnimationFrame(tick);
  }
  function playback() {
    cancelAnimationFrame(raf);
    player.classList.toggle('hw-finished', camera.ended);
    label(play, camera.ended ? 'Replay demo' : camera.paused ? 'Play recording' : 'Pause recording');
    play.querySelector('use').setAttribute('href', camera.ended ? '#hw-replay' : camera.paused ? '#play' : '#pause');
    tick();
  }
  function sync() {
    if (viewer.hidden || returning || !onScreen || document.hidden || !wanted || document.querySelector('dialog[open]')) {
      camera.pause();
    } else {
      camera.play().catch(() => playback());
    }
  }
  function setRate(rate) {
    if (camera.playbackRate !== rate) camera.playbackRate = rate;
    if (speed.textContent === rate + '×') return;
    speed.textContent = rate + '×';
    label(speed, rate < 0.75 ? 'Play at full speed' : 'Play at half speed');
  }
  function seek(seconds) {
    // An explicit seek to the approach or the rendered setup needs the wide film.
    if (seconds < offset) return switchView(false, seconds);
    if (camera.readyState < 1) {
      pending = seconds;
    } else {
      pending = null;
      camera.currentTime = Math.min(seconds - offset, Math.max(0, camera.duration - 1 / fps));
    }
    update();
  }

  function clearHold() {
    hold?.remove();
    hold = null;
    angle.disabled = false;
  }

  function switchView(side, seconds) {
    // Keep the current picture visible until the new source has actually
    // decoded the matching frame. Only one camera plays or drives depth.
    if (!hold && camera.readyState >= 2) {
      hold = document.createElement('canvas');
      hold.className = 'hw-hold';
      hold.width = camera.videoWidth;
      hold.height = camera.videoHeight;
      hold.setAttribute('aria-hidden', 'true');
      hold.getContext('2d').drawImage(camera, 0, 0);
      camera.after(hold);
    }
    const id = selected.dataset.skill;
    angle.disabled = true;
    offset = side ? takes[id].sideStart / fps : 0;
    pending = seconds;
    camera.src = side ? folder + id + '-side.mp4' : selected.href;
    update();
    sync();
  }

  angle.addEventListener('click', () => {
    const side = !offset;
    const start = side ? takes[selected.dataset.skill].sideStart : realStart;
    // After the landing, offer the other camera as a replay instead of
    // switching between two stationary final frames.
    const replay = camera.ended;
    if (replay) wanted = true;
    switchView(side, replay ? start / fps : filmTime());
  });

  function choose(button, autoplay = !reduced.matches) {
    clearHold();
    offset = 0;
    selected?.setAttribute('aria-expanded', 'false');
    selected = button;
    selected.setAttribute('aria-expanded', 'true');
    const title = button.querySelector('strong').textContent;
    const { skill } = button.dataset;
    panel.classList.toggle('has-side', !!takes[skill].hasSide);
    wanted = autoplay;
    resume = false;
    find('#hw-skill-title').textContent = title;
    size.querySelector('.hw-gap').hidden = skill !== 'gap';
    size.querySelector('.hw-size-label').textContent = skill === 'gap' ? 'Each platform' : 'Obstacle';
    size.querySelector('.hw-dimensions').textContent = button.dataset.size;
    camera.setAttribute('aria-label', title + ' on the Unitree G1');
    manualRate = null;
    samples = null;
    lastFrame = -1;
    find('.hw-error').hidden = true;
    camera.preload = 'auto';
    if (camera.src !== button.href || camera.error) camera.src = button.href;
    seek(autoplay ? 0 : measuredPose);
    if (camera.readyState < 1) {
      slider.disabled = true;
      slider.value = 0;
      slider.style.setProperty('--progress', '0%');
      clock.textContent = duration.textContent = '–';
    }
    if (camera.readyState >= 2 && !camera.seeking) showPlayer();
    loadDepth(skill);
    sync();
  }

  camera.addEventListener('loadedmetadata', () => {
    const end = camera.duration + offset;
    slider.max = Math.max(1, Math.round(end * fps) - 1);
    slider.disabled = false;
    duration.textContent = end.toFixed(2) + ' s';
    if (pending !== null) seek(pending);
    update();
  });
  camera.addEventListener('play', playback);
  camera.addEventListener('pause', playback);
  camera.addEventListener('seeked', () => { playback(); showPlayer(); });
  camera.addEventListener('error', () => {
    if (offset) {
      switchView(false, filmTime());
      return;
    }
    clearHold();
    find('.hw-error').hidden = false;
    showPlayer();
  });
  camera.addEventListener('ended', () => {
    wanted = false;
    playback();
  });

  function restart() {
    wanted = true;
    seek(offset);
    sync();
  }
  function togglePlay() {
    if (camera.paused && camera.duration - camera.currentTime <= 1.01 / fps) return restart();
    wanted = camera.paused;
    sync();
  }
  play.addEventListener('click', togglePlay);
  camera.addEventListener('click', togglePlay);
  speed.addEventListener('click', () => {
    manualRate = camera.playbackRate < 0.75 ? 1 : 0.5;
    setRate(manualRate);
  });
  slider.addEventListener('pointerdown', () => {
    resume = !camera.paused;
    camera.pause();
  });
  slider.addEventListener('input', () => {
    camera.pause();
    wanted = false;
    seek(Number(slider.value) / fps);
  });
  function finishSeek() {
    if (!resume) return;
    resume = false;
    if (slider.value === slider.max) return;
    wanted = true;
    sync();
  }
  slider.addEventListener('pointerup', finishSeek);
  slider.addEventListener('pointercancel', finishSeek);
  toggle.addEventListener('click', () => {
    showDepth = !showDepth;
    toggle.setAttribute('aria-pressed', String(showDepth));
    update();
  });
  find('.hw-intro').addEventListener('click', restart);
  full.hidden = !document.fullscreenEnabled && !camera.webkitEnterFullscreen;
  full.addEventListener('click', () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (document.fullscreenEnabled) player.requestFullscreen().catch(() => {});
    else camera.webkitEnterFullscreen();
  });
  document.addEventListener('fullscreenchange', () => {
    label(full, document.fullscreenElement === player ? 'Exit full screen' : 'Full screen');
  });
  reduced.addEventListener('change', () => {
    if (reduced.matches) {
      skills.forEach(freeze);
      stopMotion();
      if (returning) finishReturn();
      wanted = false;
      update();
      sync();
    }
  });
  document.addEventListener('visibilitychange', sync);
  camera.controls = false;
  find('.hw-transport').hidden = find('.hw-options').hidden = false;

  // Reveal the player from the chosen photo once its first frame is ready.
  const light = find('.hw-light').getContext('2d');
  function compose(video) {
    if (video.readyState >= 2) light.drawImage(video, 0, 0, 48, 27);
  }
  // A snapshot keeps the exact hover frame as the square thumbnail
  // expands. Only the crop changes shape, so the robot stays proportional.
  const photo = document.createElement('canvas');
  photo.width = photo.height = 810;
  photo.className = 'hw-lift';
  photo.setAttribute('aria-hidden', 'true');
  function capture(button, hover) {
    const clip = hover && button.querySelector('video');
    const still = button.querySelector('img');
    const source = clip?.readyState >= 2 ? clip : still;
    const brush = photo.getContext('2d');
    brush.clearRect(0, 0, photo.width, photo.height);
    if (source !== still || still.naturalWidth) brush.drawImage(source, 0, 0, photo.width, photo.height);
  }

  let motion = [];
  function stopMotion() {
    for (const effect of motion) effect.cancel();
    motion = [];
    photo.remove();
  }

  function moveCard(closing) {
    stopMotion();
    const shot = selected.querySelector('.hw-shot').getBoundingClientRect();
    const bounds = reel.getBoundingClientRect();
    const top = frame.offsetTop;
    const height = frame.offsetHeight;
    const side = (viewer.offsetWidth - height) / 2;
    const scale = shot.width / height;
    const x = shot.left - bounds.left - side * scale;
    const y = shot.top - bounds.top - top * scale;
    const clip = `inset(${top}px ${side}px ${viewer.offsetHeight - top - height}px)`;
    const timing = {
      duration: closing ? 420 : 540,
      easing: closing ? 'cubic-bezier(.35,0,.2,1)' : 'cubic-bezier(.22,.65,.22,1)',
      fill: 'both',
    };
    function animate(element, frames) {
      motion.push(element.animate(closing ? frames.reverse() : frames, timing));
    }
    photo.style.top = top + 'px';
    photo.style.height = height + 'px';
    frame.parentElement.append(photo);
    animate(viewer, [
      { transform: `translate(${x}px,${y}px) scale(${scale})`, clipPath: clip },
      { transform: 'translate(0,0) scale(1)', clipPath: 'inset(0px)' },
    ]);
    // Grow the photo with the widening crop, keeping its edges outside
    // the player throughout the crossfade.
    animate(photo, [
      { opacity: 1, transform: 'scale(1)' },
      { opacity: 0, transform: `scale(${1 + side / height})` },
      { opacity: 0, transform: `scale(${viewer.offsetWidth / height})` },
    ]);
    animate(grid, [{ opacity: 1 }, { opacity: .25 }, { opacity: 0 }]);
    animate(reel, [{ height: grid.offsetHeight + 'px' }, { height: viewer.offsetHeight + 'px' }]);
    for (const control of controls) {
      animate(control, [{ opacity: 0 }, { opacity: 0 }, { opacity: 0 }, { opacity: 1 }]);
    }
    motion[0].onfinish = () => {
      stopMotion();
      if (closing) finishReturn();
    };
  }

  function showPlayer() {
    if (viewer.hidden || returning || camera.seeking) return;
    if (angle.disabled && pending === null && camera.readyState >= 2) {
      const previous = hold;
      hold = null;
      angle.disabled = false;
      if (previous) {
        const fade = previous.animate([{ opacity: 1 }, { opacity: 0 }],
          { duration: reduced.matches ? 0 : 160, fill: 'forwards' });
        fade.onfinish = () => previous.remove();
      }
    }
    compose(camera);
    if (reel.classList.contains('is-ready')) return;
    reel.classList.add('is-ready');
    if (!reduced.matches) moveCard(false);
  }
  camera.addEventListener('loadeddata', showPlayer);
  camera.addEventListener('playing', showPlayer);

  const canHover = matchMedia('(hover: hover) and (prefers-reduced-motion: no-preference)');
  function freeze(button) {
    button.classList.remove('playing');
    button.querySelector('video')?.pause();
  }
  function preview(button) {
    if (!canHover.matches || !viewer.hidden) return;
    let clip = button.querySelector('video');
    if (!clip) {
      clip = document.createElement('video');
      clip.className = 'hw-preview';
      clip.muted = clip.playsInline = true;
      clip.setAttribute('aria-hidden', 'true');
      clip.src = folder + button.dataset.skill + '-hover.mp4';
      clip.addEventListener('playing', () => {
        if (!clip.paused && viewer.hidden) button.classList.add('playing');
      });
      button.querySelector('.hw-shot').append(clip);
    }
    clip.currentTime = 0;
    clip.play().catch(() => freeze(button));
  }
  let restoreHeading = false;
  function scrollToStage() {
    const bounds = reel.getBoundingClientRect();
    const nav = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
    // Measure the final layout before opening, including the depth row on
    // phones. No further scrolling is needed when the camera takes over.
    panel.hidden = false;
    depth.hidden = !showDepth;
    angle.hidden = !takes[selected.dataset.skill].hasSide;
    const height = viewer.offsetHeight;
    update();
    restoreHeading = false;
    if (bounds.top < nav || bounds.top + height > innerHeight) {
      restoreHeading = bounds.top > nav;
      reel.scrollIntoView({ block: 'start', behavior: reduced.matches ? 'instant' : 'smooth' });
    }
  }
  for (const button of skills) {
    button.setAttribute('role', 'button');
    button.setAttribute('aria-controls', viewer.id);
    button.setAttribute('aria-expanded', 'false');
    button.addEventListener('keydown', (event) => {
      if (event.key === ' ') {
        event.preventDefault();
        if (!event.repeat) button.click();
      }
    });
    button.addEventListener('pointerenter', () => preview(button));
    button.addEventListener('pointerleave', () => freeze(button));
    button.addEventListener('focus', () => {
      if (button.matches(':focus-visible')) preview(button);
    });
    button.addEventListener('blur', () => freeze(button));
    button.addEventListener('click', (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (!reduced.matches) capture(button, button.classList.contains('playing'));
      skills.forEach(freeze);
      viewer.hidden = false;
      grid.inert = true;
      onScreen = true;
      choose(button);
      back.focus({ preventScroll: true });
      scrollToStage();
    });
  }
  const [backward, forward] = viewer.querySelectorAll('.hw-switch button');
  function switchSkill(step) {
    const button = skills[(skills.indexOf(selected) + step + skills.length) % skills.length];
    choose(button);
  }
  backward.addEventListener('click', () => switchSkill(-1));
  forward.addEventListener('click', () => switchSkill(1));

  function finishReturn() {
    returning = false;
    clearHold();
    viewer.hidden = true;
    reel.classList.remove('is-ready', 'returning');
    selected.setAttribute('aria-expanded', 'false');
    grid.inert = false;
    selected.focus({ preventScroll: true });
    if (restoreHeading && onScreen && reel.getBoundingClientRect().top > 0) {
      section.scrollIntoView({ block: 'start', behavior: reduced.matches ? 'instant' : 'smooth' });
    }
  }

  function allSkills() {
    if (viewer.hidden || returning) return;
    if (document.fullscreenElement === player) document.exitFullscreen();
    wanted = false;
    camera.pause();
    if (reduced.matches || motion.length || !reel.classList.contains('is-ready')) {
      stopMotion();
      finishReturn();
      return;
    }
    returning = true;
    reel.classList.add('returning');
    capture(selected, false);
    moveCard(true);
  }
  back.addEventListener('click', allSkills);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && onScreen && !document.fullscreenElement && !document.querySelector('dialog[open]')) {
      allSkills();
    }
  });
  new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    if (!onScreen) skills.forEach(freeze);
    if (!viewer.hidden) sync();
  }).observe(reel);
  for (const dialog of document.querySelectorAll('dialog')) {
    dialog.addEventListener('toggle', sync);
  }
}
