import { Downloads } from './load.js';
import { Sim } from './sim.js?v=9';
import { DepthCamera } from './depth.js';
import { Policy } from './policy.js';
import { Robot } from './robot.js?v=9';
import { Viewer, depthColor } from './viewer.js';
import { Commander, commandsOf, headingOf, withRoutes, RUN, WALK } from './commander.js';
import { Crossings, obstacleNames, ROLL_CLIMB_COURSE } from './crossing.js';
import { exampleLayout, obstacleLibrary } from './course-builder.js';
import { setupCourseEditor } from './course-editor.js?v=7';
import { CourseRun, recordedCourseCommands } from './course-run.js';
import { HandOver } from './hand-over.js?v=9';
import { ObstacleReplay } from './obstacle-replay.js';
import { report } from './selftest.js';
import { showPanel } from '../mobile.js?v=7';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const embedded = window.parent !== window && params.get('embed') === '1';
let embedVisible = !embedded;
if (embedded) document.documentElement.dataset.embedded = 'true';

// The commands that light each key of the pad: at a walk and at a run. A and D
// light for the route's sharp turns as well as for the gentle ones they give.
const PAD = { KeyW: [1, 6], KeyA: [2, 7, 3, 8], KeyD: [4, 9, 5, 10], Space: [11] };
// The jump: the cue the policy was given to roll off a platform; the longest it
// is held once the robot has left the top, and in all (control steps: the
// recorded courses hold it for about 175); and how high a box has to be for it
// (metres).
const LEAP = 11, LEAP_STEPS = 150, LEAP_LIMIT = 450, LEDGE = 0.6;
const CAMERAS = ['follow', 'chase', 'side', 'free', 'director'];
const SPEEDS = [1, 0.5, 0.25];

const state = {
  course: null,
  commands: [],
  crossings: null,
  step: 0,
  // Who gives the direction commands: 'commander' by where the robot is on the
  // clip's route, 'clip' the clip's recording by the clock, 'keys' the keyboard.
  source: 'commander',
  chosen: 'commander',  // what the menu was last set to; a restart goes back to it
  run: false,
  paused: false,
  busy: false,
  keys: new Set(),
  leap: null,  // the jump under way: how many steps it has been cued, and whether the robot has gone over
  handOver: null,  // the obstacle the route still sees the robot over, after the keys were taken in the middle of it
  command: 0,
  clock: 0,
  debt: 0,
  speed: 1,
  stepMs: 0,
};

function remembered(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch (error) {
    return fallback;
  }
}

function remember(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch (error) { /* a private window keeps nothing */ }
}

function setStatus(text, share) {
  $('status').textContent = text;
  if (share !== undefined) $('bar').firstElementChild.style.width = `${Math.round(100 * share)}%`;
}

// The direction command the pressed keys ask for.
function keyCommand(gait) {
  const { keys } = state;
  if (keys.has('KeyA')) return gait + 1;
  if (keys.has('KeyD')) return gait + 3;
  if (keys.has('KeyW')) return gait;
  return 0;
}

const DEPTH_COLORS = Array.from({ length: 256 }, (_, i) => depthColor(i / 255).map((v) => Math.round(255 * v)));

function drawDepth(image, camera, canvas = $('depth')) {
  const context = canvas.getContext('2d');
  const pixels = context.createImageData(camera.width, camera.height);
  for (let i = 0; i < image.length; i++) {
    const [r, g, b] = DEPTH_COLORS[Math.round(255 * Math.min(Math.max(image[i] + 0.5, 0), 1))];
    pixels.data[4 * i] = r;
    pixels.data[4 * i + 1] = g;
    pixels.data[4 * i + 2] = b;
    pixels.data[4 * i + 3] = 255;
  }
  context.putImageData(pixels, 0, 0);
}

// Formats a browser can record its own tab in, best first. A tab changes size,
// when the window does or the browser puts its sharing bar above the page, and
// MP4 only survives that as "avc3", which carries the picture's size in the
// stream; as "avc1" the video plays as a still from there on.
const VIDEO_TYPES = [
  ['video/mp4;codecs=avc3.64002A', 'mp4'], ['video/mp4;codecs=avc3.42E02A', 'mp4'],
  ['video/webm;codecs=vp9', 'webm'], ['video/webm;codecs=vp8', 'webm'], ['video/webm', 'webm'],
];

function toast(html, seconds = 7) {
  const element = $('toast');
  element.innerHTML = html;
  element.classList.add('shown');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.classList.remove('shown'), 1000 * seconds);
}

async function main() {
  const theme = params.get('theme') ?? remembered('theme', 'dark');
  document.documentElement.dataset.theme = theme;
  setStatus('loading…', 0);
  // Everything is asked for at once (index.html has already asked for most of
  // it), and the simulator and the network start as soon as their files are in.
  // The scene is shown first while the policy download finishes.
  const megabytes = (bytes) => (bytes / 1e6).toFixed(1);
  let sceneShown = false;
  const downloads = new Downloads((received, expected) => setStatus(
    downloads.finished ? 'starting the policy…'
      : sceneShown ? `policy network: ${megabytes(expected - received)} MB to go`
        : `downloading: ${megabytes(received)} of ${megabytes(expected)} MB`,
    received / expected));
  const metaFile = downloads.json('assets/meta.json?v=9');
  const simReady = Promise.all([
    metaFile, downloads.bytes('assets/model.mjb.gz'), downloads.bytes('vendor/mujoco/mujoco.wasm.gz'),
  ]).then(([meta, model, wasm]) => Sim.load(model, meta, wasm));
  const policyReady = Promise.all([
    metaFile, downloads.bytes('assets/policy.f32.onnx.gz?v=9'),
    downloads.bytes('vendor/ort/ort-wasm-simd-threaded.wasm.gz'),
  ]).then(([meta, graph, wasm]) => Policy.load({ graph, wasm }, meta));
  policyReady.catch(() => {});  // reported where it is awaited, below
  const [meta, sim, robotMesh, tables] = await Promise.all([
    metaFile, simReady, downloads.bytes('assets/robot.bin.gz'), downloads.json('assets/courses.json.gz'),
  ]);
  const camera = new DepthCamera(meta);
  const robot = new Robot(sim, camera, null, meta);
  const viewer = new Viewer($('view'), sim, camera, theme, robotMesh, $('run-hud'));
  const courses = withRoutes(tables).courses;
  const dt = meta.control_dt;
  const commander = new Commander(tables, meta.command_turn_rate, dt);
  const replay = new ObstacleReplay(dt);
  const replayDialog = $('replay');
  let replayTime = 0, playingClip = null;
  $('replay-last').onclick = () => {
    if (!replay.clip) return;
    playingClip = replay.clip;
    replayTime = 0;
    last = performance.now();
    state.keys.clear();
    $('replay-title').textContent = viewer.names[playingClip.obstacle];
    replayDialog.showModal();
  };
  $('back-to-run').onclick = () => replayDialog.close();
  replayDialog.addEventListener('close', () => {
    if (!replayDialog.open) playingClip = null;
  });

  // The terrains, grouped by what they hold.
  const select = $('course');
  const initialTerrain = params.get('terrain') ?? params.get('clip') ?? ROLL_CLIMB_COURSE;
  const groups = { 'One obstacle': [], 'Courses of several obstacles': [] };
  for (const course of courses) {
    if (course.name.startsWith('locomotion__')) {
      // An old direct link can still show its current clip in the closed picker.
      if (course.name === initialTerrain) {
        const linked = new Option(course.name.replaceAll('_', ' '), course.name);
        linked.hidden = true;
        select.append(linked);
      }
      continue;
    }
    const kind = course.name.startsWith('course__') ? 'Courses of several obstacles' : 'One obstacle';
    groups[kind].push(course);
  }
  for (const [label, members] of Object.entries(groups)) {
    const group = document.createElement('optgroup');
    group.label = label;
    for (const course of members) {
      const option = document.createElement('option');
      option.value = course.name;
      const [skill, route] = course.name.split('__');
      const name = skill === 'course'
        ? obstacleNames(course).join(', ') + ' (' + route.split('_')[0] + ')'
        : skill.replaceAll('_', ' ') + ' · ' + route.replaceAll('_', ' ');
      option.textContent = name[0].toUpperCase() + name.slice(1);
      group.appendChild(option);
    }
    select.appendChild(group);
  }

  let routeCommand;
  let customCourse = null, customRun = null, wasPaused = false;
  const customOption = new Option('Your scene', 'custom');
  const library = obstacleLibrary(courses);
  // The scene builder's button: its own on the standalone page, a pill of the stack in the embed.
  const builders = document.querySelectorAll('[data-build]');
  const starter = exampleLayout(params.get('layout') === 'turn');
  const openEditor = library.size && setupCourseEditor(library, meta, starter, course => {
    customCourse = course;
    if (!customOption.isConnected) {
      select.prepend(customOption);
      for (const button of builders) button.textContent = 'Edit your scene';
      if (embedded) parent.postMessage({channel: 'svm-demo', state: 'scene-created'}, location.origin);
    }
    state.chosen = 'commander';
    reset('custom');
    state.paused = false;
  }, () => { state.paused = wasPaused; });
  for (const button of builders) button.disabled = !openEditor;
  function openScene() {
    if (!openEditor || $('builder').open) return;
    if (replayDialog.open) replayDialog.close();
    showPanel(null);
    if (embedded) parent.postMessage({channel:'svm-demo', state:'editing'}, location.origin);
    wasPaused = state.paused;
    state.paused = true;
    state.keys.clear();
    openEditor();
  }
  for (const button of builders) button.onclick = openScene;

  // `byHand`: the person took the keys (a key, the pill, the menu), as against
  // being handed them when a route has run out.
  function setSource(source, byHand = true) {
    state.source = source;
    state.handOver = null;
    $('source').value = source;
    // The embed's "Control it yourself" pill shows whether the keys have the commands.
    $('compact-menu').dataset.source = source;
    // Under the keys there is no route to complete, so its bar goes.
    document.documentElement.dataset.driving = String(source === 'keys' && byHand);
  }

  // The person asks for the keys before pressing one. In the middle of an
  // obstacle the route first sees the robot over it, unless a key is pressed.
  function takeKeys() {
    const onRoute = state.source === 'commander' && !customRun?.result;
    setSource('keys');
    if (onRoute) state.handOver = new HandOver(state.course, commander, dt);
  }

  function reset(name) {
    if (replayDialog.open) replayDialog.close();
    replay.reset();
    $('replay-last').hidden = true;
    const course = (name === 'custom' ? customCourse : courses.find((c) => c.name === name)) ?? state.course ?? courses[0];
    customRun = course === customCourse ? new CourseRun(course, commander) : null;
    if (customRun || $('run-result').textContent) state.paused = false;
    $('run-result').hidden = true;
    $('run-result').textContent = '';
    $('source').querySelector('[value="clip"]').disabled = !!customRun;
    if (customRun && state.chosen === 'clip') state.chosen = 'commander';
    state.keys.clear();
    state.leap = null;
    state.command = 0;
    state.course = course;
    state.commands = commandsOf(course);
    state.crossings = customRun?.crossings ?? new Crossings(course);
    state.step = 0;
    state.clock = 0;
    state.debt = 0;
    sim.placeBoxes(course.boxes);
    sim.setState(course.qpos, course.qvel);
    robot.reset();
    // What the camera sees from where the clip begins, for the panel and the scene.
    robot.image = camera.render(sim, new Float32Array(camera.numPixels));
    commander.reset(course);
    routeCommand = recordedCourseCommands(course, commander, state.crossings);
    const names = customRun ? course.obstacles.map(o => o.label) : obstacleNames(course);
    viewer.showCourse(course, names);
    const totalDistance = commander.travelled.at(-1);
    $('route-markers').replaceChildren(...course.obstacles.map((obstacle, index) => {
      const marker = document.createElement('span');
      marker.style.left = `${totalDistance ? 100 * commander.travelled[obstacle.last] / totalDistance : 0}%`;
      marker.title = `${index + 1} · ${names[index]}`;
      return marker;
    }));
    $('chips').replaceChildren(...names.map((text, index) => {
      const chip = document.createElement('div');
      chip.className = 'chip';
      chip.innerHTML = `<i>${index + 1}</i>`;
      chip.append(text);
      return chip;
    }));
    showRouteProgress();
    $('toast').classList.remove('shown');
    clearTimeout(film.closing);
    select.value = course.name;
    setSource(state.chosen);
  }

  // Recording of the whole tab, the scene and the panels as the browser shows
  // them. The browser asks which tab to share; nothing leaves the machine.
  const film = { recorder: null, chunks: [], started: 0, ticker: 0, closing: 0 };

  async function startRecording() {
    if (!navigator.mediaDevices?.getDisplayMedia || !window.MediaRecorder) {
      toast('This browser cannot record its own tab.');
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { width: { max: 1920 }, height: { max: 1080 }, frameRate: { ideal: 30, max: 30 } },
        audio: false, preferCurrentTab: true, selfBrowserSurface: 'include',
      });
    } catch (error) {
      toast('Nothing is being recorded: no tab or window was shared.');
      return;
    }
    // The sharing bar is on its way in and moves the page; film once it is still.
    $('record').lastElementChild.textContent = 'Starting…';
    await new Promise((resolve) => setTimeout(resolve, 1000));
    if (stream.getVideoTracks()[0].readyState !== 'live') {
      $('record').lastElementChild.textContent = 'Record';
      return;
    }
    const [type, extension] = VIDEO_TYPES.find(([candidate]) => MediaRecorder.isTypeSupported(candidate)) ?? ['', 'webm'];
    const recorder = film.recorder = new MediaRecorder(
      stream, { ...(type && { mimeType: type }), videoBitsPerSecond: 12e6 });
    film.chunks = [];
    recorder.addEventListener('dataavailable', (event) => event.data.size && film.chunks.push(event.data));
    recorder.addEventListener('stop', () => {
      stream.getTracks().forEach((track) => track.stop());
      clearInterval(film.ticker);
      clearTimeout(film.closing);
      film.recorder = null;
      $('record').classList.remove('recording');
      $('record').lastElementChild.textContent = 'Record';
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob(film.chunks, { type: recorder.mimeType }));
      const now = new Date(), two = (value) => String(value).padStart(2, '0');
      const stamp = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}_` +
        `${two(now.getHours())}-${two(now.getMinutes())}-${two(now.getSeconds())}`;
      link.download = `visual-parkour_${state.course.name}_${stamp}.${extension}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    });
    // Stopping the share from the browser's own bar ends the video as well.
    stream.getVideoTracks()[0].addEventListener('ended', stopRecording);
    recorder.start(1000);
    film.started = performance.now();
    $('record').classList.add('recording');
    const tick = () => {
      const seconds = Math.floor((performance.now() - film.started) / 1000);
      $('record').lastElementChild.textContent =
        `Stop ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
    };
    tick();
    film.ticker = setInterval(tick, 500);
    // The video begins where the run does.
    state.paused = false;
    reset();
  }

  function stopRecording() {
    if (film.recorder && film.recorder.state !== 'inactive') film.recorder.stop();
  }

  // The scripted commands have run out: say how it went, hand over the keys.
  function finish() {
    const { crossings, course } = state;
    const qpos = sim.data.qpos;
    const away = Math.hypot(qpos[0] - course.end[0], qpos[1] - course.end[1]);
    const total = course.obstacles.length;
    const crossed = total ? `<b>${crossings.count} of ${total}</b> obstacle${total > 1 ? 's' : ''} crossed · ` : '';
    toast(`${crossed}stopped ${away.toFixed(1)} m from the route's end · the keyboard is yours`);
    setSource('keys', false);
    // A video of a scripted run ends a moment after the run does.
    if (film.recorder) film.closing = setTimeout(stopRecording, 3000);
  }

  function setCamera(mode) {
    viewer.setCameraMode(CAMERAS.includes(mode) ? mode : 'follow');
    for (const button of $('cameras').children) {
      const selected = button.dataset.camera === viewer.mode;
      button.classList.toggle('active', selected);
      button.setAttribute('aria-pressed', String(selected));
    }
  }

  function setSpeed(speed) {
    state.speed = speed;
    for (const button of $('speeds').children) button.classList.toggle('active', Number(button.dataset.speed) === speed);
  }

  function setSight(shown) {
    viewer.setCameraView(shown);
    $('sight').setAttribute('aria-pressed', String(shown));
  }

  function setTheme(name) {
    document.documentElement.dataset.theme = name;
    viewer.setTheme(name);
    $('theme').textContent = name === 'dark' ? 'Light' : 'Dark';
    remember('theme', name);
  }

  select.addEventListener('change', () => { reset(select.value); select.blur(); });
  $('source').addEventListener('change', () => {
    state.chosen = $('source').value;
    if (state.chosen === 'keys') takeKeys();
    else setSource(state.chosen);
    $('source').blur();
  });
  // "Control it yourself" in the embed: opening it hands the commands to the
  // keys. Closing it hands them back to the route while some is left.
  document.addEventListener('svm-drive', (event) => {
    if (event.detail.open) return takeKeys();
    if (state.source !== 'keys' || state.chosen === 'keys') return;
    state.keys.clear();
    state.leap = null;
    const over = state.chosen === 'clip'
      ? state.step >= state.commands.length - 1
      : commander.done || state.step >= commander.cfg.time_limit * state.commands.length;
    // With the route run out the keys keep the commands, and the route's bar shows how it ended.
    if (customRun ? !customRun.result : !over) setSource(state.chosen);
    else setSource('keys', false);
  });
  $('reset').addEventListener('click', () => reset());
  $('pause').addEventListener('click', () => { state.paused = !state.paused; });
  $('cameras').addEventListener('click', (event) => event.target.dataset.camera && setCamera(event.target.dataset.camera));
  $('speeds').addEventListener('click', (event) => event.target.dataset.speed && setSpeed(Number(event.target.dataset.speed)));
  $('sight').addEventListener('click', () => setSight(!viewer.cameraView.visible));
  $('theme').addEventListener('click', () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
  function selectedGait() {
    return customRun?.travelGait ?? (state.run ? RUN : WALK);
  }
  function toggleGait() {
    if (customRun) customRun.travelGait = selectedGait() === RUN ? WALK : RUN;
    else state.run = !state.run;
  }
  $('gait').addEventListener('click', toggleGait);
  $('record').addEventListener('click', () => {
    if (film.recorder) stopRecording();
    else if ($('record').lastElementChild.textContent === 'Record') startRecording();
  });

  // Is the robot standing on top of a box high enough to jump from? The jump's
  // cue was only ever given there, so that is the only place its key works.
  function onBox() {
    const qpos = sim.data.qpos, x = qpos[0], y = qpos[1], height = qpos[2];
    if (1 - 2 * (qpos[4] ** 2 + qpos[5] ** 2) < 0.75) return false;
    return state.course.boxes.some((box) => {
      const top = box[2] + box[9] / 2;
      if (top < LEDGE || height < top + 0.5 || height > top + 1.1) return false;
      const yaw = headingOf(box.slice(3, 7)), dx = x - box[0], dy = y - box[1];
      const along = Math.cos(yaw) * dx + Math.sin(yaw) * dy, across = Math.cos(yaw) * dy - Math.sin(yaw) * dx;
      return Math.abs(along) <= box[7] / 2 + 0.1 && Math.abs(across) <= box[8] / 2 + 0.1;
    });
  }
  function startLeap() {
    if (state.leap || state.paused || !robot.policy || customRun?.result || !onBox()) return;
    setSource('keys');
    state.leap = { steps: 0, total: 0, over: false };
  }
  // Once begun the jump is seen through: the cue is held while the robot walks
  // to the edge, goes over, rolls and gets up again, as the route's own
  // commands hold it. The count starts when it leaves the top of the box.
  function leapCommand() {
    const qpos = sim.data.qpos, leap = state.leap;
    const upright = 1 - 2 * (qpos[4] ** 2 + qpos[5] ** 2);
    if (upright < 0 && qpos[2] < 0.7) leap.over = true;
    if (leap.steps || !onBox()) leap.steps++;
    if ((leap.over && upright > 0.78 && qpos[2] > 0.6) || leap.steps > LEAP_STEPS || ++leap.total > LEAP_LIMIT) {
      state.leap = null;
      return keyCommand(selectedGait());
    }
    return LEAP;
  }

  // The pad's keys can be held with the pointer as well as on the keyboard.
  for (const button of document.querySelectorAll('.key[data-key]')) {
    const release = () => state.keys.delete(button.dataset.key);
    button.addEventListener('pointerdown', (event) => {
      event.preventDefault();
      if (button.dataset.key === 'Space') return startLeap();
      state.keys.add(button.dataset.key);
      setSource('keys');
    });
    button.addEventListener('pointerup', release);
    button.addEventListener('pointerleave', release);
    button.addEventListener('pointercancel', release);
  }
  window.addEventListener('keydown', (event) => {
    if ($('builder').open || replayDialog.open || event.target.tagName === 'SELECT' || event.metaKey || event.ctrlKey) return;
    if (event.code === 'Space') {
      // On a control that has the focus, Space is that control's own key.
      const focused = event.target.closest?.('button, a, input, summary');
      if (focused && !focused.matches('.key[data-key]')) return;
      startLeap();
    } else if (event.code in PAD) {
      state.keys.add(event.code);
      setSource('keys');
    } else if (event.repeat) {
      // Held keys only matter for driving.
    } else if (event.code === 'KeyR') {
      toggleGait();
    } else if (event.code === 'KeyP') {
      if (!customRun?.result) state.paused = !state.paused;
    } else if (event.code === 'Backspace') {
      reset();
    } else if (event.code === 'KeyC') {
      setCamera(CAMERAS[(CAMERAS.indexOf(viewer.mode) + 1) % CAMERAS.length]);
    } else if (event.code === 'KeyT') {
      setSpeed(SPEEDS[(SPEEDS.indexOf(state.speed) + 1) % SPEEDS.length]);
    } else if (event.code === 'KeyV') {
      setSight(!viewer.cameraView.visible);
    } else {
      return;
    }
    event.preventDefault();
  });
  window.addEventListener('keyup', (event) => state.keys.delete(event.code));
  // A button pressed with the pointer does not keep the keyboard: the next Space is the jump, not that button again.
  document.addEventListener('click', (event) => {
    if (event.detail) event.target.closest?.('button')?.blur();
  });
  window.addEventListener('blur', () => state.keys.clear());

  async function controlStep() {
    const started = performance.now();
    if (customRun) {
      state.command = customRun.command(sim.data.qpos);
    } else if (state.source === 'commander') {
      state.command = routeCommand(sim.data.qpos);
      // At the end of the route, or out of time, the keyboard takes over.
      if (commander.done || state.step >= commander.cfg.time_limit * state.commands.length) finish();
    } else if (state.source === 'clip') {
      state.command = state.commands[state.step];
      if (state.step >= state.commands.length - 1) finish();
    }
    if (state.source !== 'keys') {
      state.leap = null;
    } else if (state.handOver?.busy(sim.data.qpos)) {
      if (!customRun) state.command = routeCommand(sim.data.qpos);
    } else {
      state.handOver = null;
      state.command = state.leap ? leapCommand() : keyCommand(selectedGait());
    }
    if (!await robot.step(state.command)) return;
    if (customRun) {
      const result = customRun.observe(sim.data.qpos, sim.data.qvel, dt, state.source === 'commander');
      if (result) {
        state.paused = true;
        $('run-result').textContent = result + ' · ' + state.crossings.count + ' of ' + state.course.obstacles.length + ' crossed';
        $('run-result').dataset.complete = String(result === 'Course complete');
        $('run-result').hidden = false;
        if (film.recorder) stopRecording();
      }
    } else state.crossings.update(sim.data.qpos[0], sim.data.qpos[1]);
    state.crossings.updateProgress(sim.data.qpos[0], sim.data.qpos[1], commander.travelled,
      customRun ? customRun.result === 'Course complete' : undefined);
    replay.capture(sim.data, robot.image, state.crossings.crossed, Boolean(customRun?.result));
    if (replay.clip && $('replay-last').hidden) $('replay-last').hidden = false;
    state.step++;
    state.clock += dt;
    state.stepMs += 0.1 * (performance.now() - started - state.stepMs);
  }

  function showRouteProgress() {
    const { percent, crossed, on } = state.crossings;
    const bar = $('route-progress');
    if (bar.value !== percent) {
      bar.value = percent;
      $('route-percent').textContent = percent + '%';
    }
    const chips = $('chips').children, markers = $('route-markers').children;
    crossed.forEach((done, i) => {
      markers[i].classList.toggle('crossed', done);
      chips[i].classList.toggle('crossed', done);
      chips[i].classList.toggle('on', on[i] && !done);
    });
    let summary = percent + '%';
    if (crossed.length) {
      const noun = crossed.length === 1 ? 'obstacle' : 'obstacles';
      summary += `, ${state.crossings.count} of ${crossed.length} ${noun} cleared`;
    }
    if (bar.getAttribute('aria-valuetext') !== summary) bar.setAttribute('aria-valuetext', summary);
    viewer.updateRoute(state.crossings, state.clock);
  }

  function readout() {
    const qpos = sim.data.qpos;
    const { course, command } = state;
    const toEnd = Math.hypot(qpos[0] - course.end[0], qpos[1] - course.end[1]);
    $('time').textContent = `${state.clock.toFixed(1)} s` +
      (state.source === 'clip' ? ` of ${(dt * state.commands.length).toFixed(1)} s` : '');
    $('distance').textContent = `${toEnd.toFixed(1)} m`;
    $('speed').textContent = `${state.stepMs.toFixed(1)} ms`;
    $('pause').textContent = customRun?.result ? 'Stopped' : state.paused ? 'Resume' : 'Pause';
    $('pause').disabled = !!customRun?.result;
    // The pad shows the command the policy is given, whoever gives it.
    for (const button of document.querySelectorAll('.key[data-key]')) {
      button.classList.toggle('active', PAD[button.dataset.key].includes(command));
    }
    // The jump's key is lit where it can be used, and while the jump is under way.
    const ready = Boolean(state.leap) || (Boolean(robot.policy) && onBox());
    $('leap').classList.toggle('ready', ready);
    $('leap').querySelector('.key').setAttribute('aria-disabled', String(!ready));
    const moving = command >= 1 && command <= 10;
    for (const pill of document.querySelectorAll('.gait')) {
      const run = pill.dataset.gait === 'run';
      pill.classList.toggle('active', moving && run === (command >= RUN));
      pill.classList.toggle('armed', (customRun || state.source === 'keys') && run === (selectedGait() === RUN));
    }
    showRouteProgress();
  }

  let last = performance.now(), drawAgain = 0;
  document.addEventListener('visibilitychange', () => { last = performance.now(); });
  async function frame(now) {
    requestAnimationFrame(frame);
    if (state.busy) return;
    if (!embedVisible || $('builder').open || (replayDialog.open && document.hidden)) {
      state.debt = 0;
      last = now;
      return;
    }
    state.busy = true;
    try {
      if (replayDialog.open && playingClip) {
        state.debt = 0;
        replayTime += 0.5 * Math.max(0, (now - last) / 1000);
        last = now;
        const sample = playingClip.frames[Math.floor(replayTime / dt)];
        if (!sample) {
          replayDialog.close();
        } else {
          viewer.renderReplay(sample, state.course.obstacles[playingClip.obstacle]);
          if ($('replay-depth-panel').open) drawDepth(sample.image, camera, $('replay-depth'));
        }
        return;
      }
      state.debt = Math.min(state.debt + state.speed * (now - last) / 1000, 3 * dt);
      last = now;
      // Until its network has come the robot stands where the clip begins.
      while (!state.paused && !replayDialog.open && !customRun?.result && robot.policy && state.debt >= dt) {
        await controlStep();
        state.debt -= dt;
      }
      if (state.paused || !robot.policy) state.debt = 0;
      // While the network is being set up nothing moves, and the scene is
      // drawn at most ten times a second and for at most a fifth of the time:
      // the rest of the processor is the network's.
      if (robot.policy || now >= drawAgain) {
        drawDepth(robot.image, camera);
        readout();
        viewer.render();
        drawAgain = now + Math.max(100, 5 * (performance.now() - now));
      }
    } finally {
      state.busy = false;
    }
  }

  if (params.has('commands')) state.chosen = params.get('commands');
  setCamera(params.get('camera') ?? 'follow');
  setSpeed(Number(params.get('speed') ?? 1));
  setSight(params.get('sight') !== '0');
  setTheme(theme);
  reset(initialTerrain);
  if (params.get('mode') === 'builder') openScene();
  $('loading').classList.add('over');
  sceneShown = true;
  requestAnimationFrame(frame);
  const seconds = [performance.now()];
  robot.policy = await policyReady;
  if (embedded) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) state.paused = true;
    viewer.controls.enableZoom = false;
    window.addEventListener('message', event => {
      if (event.origin !== location.origin || event.source !== parent || event.data?.channel !== 'svm-host') return;
      const { visible, terrain, builder } = event.data;
      if (typeof visible === 'boolean') {
        if (embedVisible !== visible) last = performance.now();
        embedVisible = visible;
        if (!visible) state.keys.clear();
      }
      if (terrain && courses.some(course => course.name === terrain)) {
        if ($('builder').open) $('close-builder').click();
        state.chosen = 'commander';
        reset(terrain);
        state.paused = false;
      }
      if (builder) openScene();
    });
    parent.postMessage({channel: 'svm-demo', state: 'ready'}, location.origin);
  }
  seconds.push(performance.now());
  $('loading').remove();
  console.info(`scene after ${(seconds[0] / 1000).toFixed(1)} s, policy after ` +
    `${(seconds[1] / 1000).toFixed(1)} s, ${megabytes(downloads.received)} MB of files`);
}

main().catch(async (error) => {
  if (embedded) parent.postMessage({channel:'svm-demo', state:'failed'}, location.origin);
  setStatus(`Could not start: ${error?.message ?? error}`);
  await report(`page FAILED: ${error?.stack ?? error}`);
});
