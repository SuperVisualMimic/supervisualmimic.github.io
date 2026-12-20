// The setup ends on the first real camera frame in each clip (see pack.py).
const folder = 'media/hardware/';
const fps = 60;
const setupSeconds = 3.8;
const measuredPose = 2;
const depthReplayRates = { dash: 0.5, gap: 0.5, climb: 1 };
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
  const flyback = find('.hw-return');
  const back = find('.hw-back');
  const pan = find('.hw-pan');
  const paging = find('.hw-paging');
  const progress = find('.hw-progress');
  const [previous, next] = paging.querySelectorAll('button');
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
  const depth = find('.hw-depth');
  const toggle = find('.hw-toggle');
  const note = find('.hw-map-note');
  const ctx = find('.hw-map canvas').getContext('2d');
  const image = ctx.createImageData(87, 58);
  const ramp = makeRamp();
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let selected;
  let returning = false;
  let onScreen = false;
  let showDepth = false;
  let autoReplay = false;
  let wanted = false;
  let slow = false;
  let resume = false;
  let pending = null;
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

  function update() {
    const seconds = pending ?? camera.currentTime;
    const studio = seconds < setupSeconds - 0.001;
    const tag = studio ? 'Rendered setup' : 'Hardware';
    if (source.textContent !== tag || source.hidden) {
      source.hidden = false;
      source.classList.toggle('studio', studio);
      source.textContent = tag;
    }
    // Depth belongs only to the recording, including when scrubbing backwards.
    const hideDepth = studio || !showDepth;
    if (depth.hidden !== hideDepth) {
      depth.hidden = hideDepth;
      toggle.setAttribute('aria-expanded', String(!hideDepth));
      toggle.querySelector('span').textContent = hideDepth ? 'Show depth' : 'Hide depth';
    }
    if (!slider.disabled) {
      const frame = Math.round(seconds * fps);
      slider.value = frame;
      slider.style.setProperty('--progress', (100 * slider.value / slider.max) + '%');
      slider.setAttribute('aria-valuetext', seconds.toFixed(2) + ' seconds');
      clock.textContent = seconds.toFixed(2);
    }
    drawDepth(seconds - setupSeconds);
    if (!viewer.hidden && !returning) compose(camera, reduced.matches || camera.error ? 1 : seconds);
  }

  function tick() {
    update();
    if (!camera.paused) raf = requestAnimationFrame(tick);
  }
  function playback() {
    cancelAnimationFrame(raf);
    reel.classList.toggle('is-paused', camera.paused);
    label(play, camera.paused ? 'Play recording' : 'Pause recording');
    play.querySelector('use').setAttribute('href', camera.paused ? '#play' : '#pause');
    tick();
  }
  function sync() {
    if (viewer.hidden || returning || !onScreen || document.hidden || !wanted || document.querySelector('dialog[open]')) {
      camera.pause();
    } else {
      camera.play().catch(() => playback());
    }
  }
  function setRate(value) {
    slow = value;
    camera.playbackRate = slow ? 0.5 : 1;
    speed.textContent = slow ? '0.5×' : '1×';
    label(speed, slow ? 'Play at full speed' : 'Play at half speed');
  }
  function seek(seconds) {
    if (camera.readyState < 1) {
      pending = seconds;
    } else {
      pending = null;
      camera.currentTime = Math.min(seconds, Math.max(0, camera.duration - 1 / fps));
    }
    update();
  }

  function choose(button, autoplay = !reduced.matches) {
    selected = button;
    const { skill } = button.dataset;
    frame.dataset.recording = skill;
    wanted = autoplay;
    resume = false;
    find('#hw-skill-title').textContent = button.textContent;
    size.querySelector('.hw-gap').hidden = skill !== 'gap';
    size.querySelector('.hw-size-label').textContent = skill === 'gap' ? 'Each platform' : 'Obstacle';
    size.querySelector('.hw-dimensions').textContent = button.dataset.size;
    camera.setAttribute('aria-label', button.textContent.trim() + ' on the Unitree G1');
    toggle.hidden = !Object.hasOwn(depthReplayRates, skill);
    showDepth = false;
    autoReplay = !toggle.hidden && !reduced.matches;
    samples = null;
    lastFrame = -1;
    find('.hw-error').hidden = true;
    if (camera.src !== button.href || camera.error) {
      camera.src = button.href;
      flyback.preload = 'auto';
      flyback.src = folder + skill + '-back.mp4';
    } else if (camera.readyState >= 2) {
      showPlayer();
    }
    if (camera.readyState < 1) {
      slider.disabled = true;
      slider.value = 0;
      slider.style.setProperty('--progress', '0%');
      clock.textContent = duration.textContent = '–';
    }
    camera.preload = 'auto';
    setRate(false);
    seek(autoplay ? 0 : measuredPose);
    if (!toggle.hidden) loadDepth(skill);
    sync();
  }

  camera.addEventListener('loadedmetadata', () => {
    slider.max = Math.max(1, Math.round(camera.duration * fps) - 1);
    slider.disabled = false;
    duration.textContent = camera.duration.toFixed(2) + ' s';
    if (pending !== null) seek(pending);
    setRate(slow);
    update();
  });
  camera.addEventListener('play', playback);
  camera.addEventListener('pause', playback);
  camera.addEventListener('seeked', update);
  camera.addEventListener('error', () => {
    find('.hw-error').hidden = false;
    showPlayer();
  });
  camera.addEventListener('ended', () => {
    if (reduced.matches) {
      wanted = false;
      return;
    }
    if (autoReplay) {
      // Show the same take with its own sensor stream on the second pass.
      autoReplay = false;
      showDepth = true;
      setRate(depthReplayRates[selected.dataset.skill] === 0.5);
    }
    seek(setupSeconds);
    sync();
  });

  function togglePlay() {
    wanted = camera.paused;
    if (camera.ended || camera.duration - camera.currentTime <= 1.01 / fps) seek(setupSeconds);
    sync();
  }
  play.addEventListener('click', togglePlay);
  camera.addEventListener('click', togglePlay);
  speed.addEventListener('click', () => {
    autoReplay = false;
    setRate(!slow);
  });
  slider.addEventListener('pointerdown', () => {
    resume = !camera.paused;
    camera.pause();
  });
  slider.addEventListener('input', () => {
    autoReplay = false;
    camera.pause();
    wanted = false;
    seek(Number(slider.value) / fps);
  });
  function finishSeek() {
    if (!resume) return;
    resume = false;
    wanted = true;
    sync();
  }
  slider.addEventListener('pointerup', finishSeek);
  slider.addEventListener('pointercancel', finishSeek);
  toggle.addEventListener('click', () => {
    autoReplay = false;
    showDepth = depth.hidden;
    if (showDepth && (pending ?? camera.currentTime) < setupSeconds) seek(setupSeconds);
    else update();
  });
  find('.hw-intro').addEventListener('click', () => choose(selected, true));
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
      if (returning) finishReturn();
      wanted = false;
      autoReplay = false;
      update();
      sync();
    }
  });
  document.addEventListener('visibilitychange', sync);
  camera.controls = false;
  find('.hw-transport').hidden = find('.hw-options').hidden = false;

  function updatePaging() {
    setCrop();
    const travel = pan.scrollWidth - pan.clientWidth;
    paging.hidden = travel < 1;
    previous.disabled = pan.scrollLeft <= 1;
    next.disabled = pan.scrollLeft >= travel - 1;
    progress.style.setProperty('--fraction', 100 * pan.clientWidth / pan.scrollWidth + '%');
    progress.style.setProperty('--start', 100 * pan.scrollLeft / pan.scrollWidth + '%');
  }
  function move(direction) {
    pan.scrollBy({ left: direction * skills[0].offsetWidth, behavior: reduced.matches ? 'instant' : 'smooth' });
  }
  previous.addEventListener('click', () => move(-1));
  next.addEventListener('click', () => move(1));
  pan.addEventListener('scroll', updatePaging, { passive: true });
  new ResizeObserver(updatePaging).observe(pan);

  // Keep the crop registered to the visible part of the panorama on phones.
  // Motion through the scene comes from the Blender cameras in the films.
  const light = find('.hw-light').getContext('2d');
  let lastOpen = -1;
  function compose(video, fraction) {
    const p = Math.min(1, Math.max(0, fraction));
    if (lastOpen !== p) {
      lastOpen = p;
      reel.style.setProperty('--open', p * p * (3 - 2 * p));
      frame.classList.toggle('in-flight', p < 1);
    }
    if (video.readyState >= 2) light.drawImage(video, 0, 0, 48, 27);
  }
  function setCrop() {
    const offset = (pan.scrollWidth - pan.clientWidth) / 2 - pan.scrollLeft;
    reel.style.setProperty('--offset', offset + 'px');
  }
  function showPlayer() {
    if (viewer.hidden || returning) return;
    reel.classList.add('is-ready');
    compose(camera, reduced.matches || camera.error ? 1 : camera.currentTime);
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
      button.prepend(clip);
    }
    clip.currentTime = 0;
    clip.play().catch(() => freeze(button));
  }
  let restoreHeading = false;
  function scrollToStage() {
    const bounds = reel.getBoundingClientRect();
    const nav = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
    const film = Math.min(innerWidth * 9/16, innerHeight - nav - 120);
    restoreHeading = false;
    if (bounds.top < nav || bounds.top + film + 120 > innerHeight) {
      restoreHeading = bounds.top > nav;
      reel.scrollIntoView({ block: 'start', behavior: reduced.matches ? 'instant' : 'smooth' });
    }
  }
  for (const button of skills) {
    button.addEventListener('pointerenter', () => preview(button));
    button.addEventListener('pointerleave', () => freeze(button));
    button.addEventListener('focus', () => {
      if (button.matches(':focus-visible')) preview(button);
    });
    button.addEventListener('blur', () => freeze(button));
    button.addEventListener('click', (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      skills.forEach(freeze);
      setCrop();
      viewer.hidden = false;
      reel.classList.add('is-open');
      pan.inert = true;
      onScreen = true;
      choose(button);
      back.focus({ preventScroll: true });
      scrollToStage();
    });
  }
  const [backward, forward] = viewer.querySelectorAll('.hw-switch button');
  function switchSkill(step) {
    const button = skills[(skills.indexOf(selected) + step + skills.length) % skills.length];
    const x = button.offsetLeft;
    if (x < pan.scrollLeft || x + button.offsetWidth > pan.scrollLeft + pan.clientWidth) {
      pan.scrollLeft = x;
    }
    setCrop();
    choose(button);
  }
  backward.addEventListener('click', () => switchSkill(-1));
  forward.addEventListener('click', () => switchSkill(1));

  let returnTimer;
  let returnFrame;
  function finishReturn() {
    clearTimeout(returnTimer);
    cancelAnimationFrame(returnFrame);
    returning = false;
    flyback.pause();
    flyback.hidden = true;
    viewer.hidden = true;
    reel.classList.remove('is-open', 'is-ready', 'returning');
    pan.inert = false;
    selected.focus({ preventScroll: true });
    if (restoreHeading && onScreen && reel.getBoundingClientRect().top > 0) {
      section.scrollIntoView({ block: 'start', behavior: reduced.matches ? 'instant' : 'smooth' });
    }
  }
  function pullBack() {
    if (!returning) return;
    compose(flyback, (flyback.duration - flyback.currentTime) / .55);
    returnFrame = requestAnimationFrame(pullBack);
  }
  function allSkills() {
    if (viewer.hidden) return;
    if (document.fullscreenElement === player) document.exitFullscreen();
    wanted = false;
    camera.pause();
    if (returning || reduced.matches || camera.error || camera.currentTime < .2) {
      finishReturn();
      return;
    }
    returning = true;
    reel.classList.add('returning');
    showDepth = false;
    update();
    // The return runs at double speed and skips the stationary measurements.
    // The climb camera keeps moving through the scan to follow the approach.
    const approachEnd = selected.dataset.skill === 'climb' ? setupSeconds : 196 / fps;
    const approach = Math.max(0, approachEnd - Math.max(148 / fps, camera.currentTime));
    const flight = Math.max(0, 72 / fps - camera.currentTime);
    flyback.currentTime = (approach + flight) / 2;
    returnTimer = setTimeout(finishReturn, 1800);
    flyback.play().then(() => {
      if (!returning) return;
      flyback.hidden = false;
      pullBack();
    }).catch(finishReturn);
  }
  flyback.addEventListener('ended', finishReturn);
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
