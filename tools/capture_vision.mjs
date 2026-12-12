// Build with Node 22+ from the repository root. Nothing is installed on the site.
//   npm install --prefix /tmp/vision-tools meshoptimizer@0.25.0
//   NODE_PATH=/tmp/vision-tools/node_modules node tools/capture_vision.mjs
// Record the browser demo's policy once. Only body transforms are needed to
// reconstruct both the robot and its camera rays, without running ONNX again.
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { gunzipSync, gzipSync } from 'node:zlib';
import { commandsOf } from '../web_demo/src/commander.js';
import { Crossings } from '../web_demo/src/crossing.js';
import { DepthCamera } from '../web_demo/src/depth.js';
import { Policy } from '../web_demo/src/policy.js';
import { Robot } from '../web_demo/src/robot.js';
import { decodeRobot } from '../web_demo/src/robot-mesh.js';
import { Sim } from '../web_demo/src/sim.js';

const read = (path) => readFileSync(new URL('../web_demo/' + path, import.meta.url));
const unpack = (path) => gunzipSync(read(path + '.gz'));
const meta = JSON.parse(read('assets/meta.json'));
const { MeshoptSimplifier } = createRequire(import.meta.url)('meshoptimizer');
await MeshoptSimplifier.ready;

// The replay rarely draws a limb more than a few dozen pixels across.
// Simplify only its visual mesh. Camera, collisions and poses stay untouched.
const surfaces = [];
for (const part of decodeRobot(meta, unpack('assets/robot.bin'))) {
  const [indices] = MeshoptSimplifier.simplify(
    new Uint32Array(part.indices), part.positions, 3, 3 * 64, 0.0012, ['ErrorAbsolute', 'Prune'],
  );
  const [remap, count] = MeshoptSimplifier.compactMesh(indices);
  const positions = new Array(3 * count);
  remap.forEach((dest, source) => {
    if (dest >= count) return;
    for (let k = 0; k < 3; k++) positions[3 * dest + k] = +part.positions[3 * source + k].toFixed(5);
  });
  surfaces.push({ body: part.body, color: part.color, positions, indices: Array.from(indices) });
}
const { courses, variant } = JSON.parse(unpack('assets/courses.json'));
const course = courses.find((entry) => entry.name === 'dash_vault__run_forward_1.0s');
const sim = await Sim.load(unpack('assets/model.mjb'), meta, unpack('vendor/mujoco/mujoco.wasm'));
const policy = await Policy.load({
  graph: unpack('assets/policy.f32.onnx'),
  wasm: unpack('vendor/ort/ort-wasm-simd-threaded.wasm'),
}, meta);
const camera = new DepthCamera(meta);
// Seed only the choice between the camera's three- and four-step delays.
const lagSeed = 2;
let seed = lagSeed;
const random = () => ((seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296);
const robot = new Robot(sim, camera, policy, meta, random);
const commands = commandsOf(course);
const crossings = new Crossings(course);
sim.placeBoxes(course.boxes);
sim.setState(course.qpos, course.qvel);

const first = 128;
const last = 228;
const bodies = 1 + Math.max(...meta.capsules.bodies, ...meta.robot_mesh.map((part) => part.body));
const frames = [];
const saturated = [];
for (let step = 0; step < course.frames - 1; step++) {
  // Robot.step samples the camera from this pose, then applies an action
  // based on a delayed observation. Show the image at capture time.
  if (step >= first && step <= last) {
    frames.push({
      pos: Array.from(sim.data.xpos.subarray(0, 3 * bodies)),
      mat: Array.from(sim.data.xmat.subarray(0, 9 * bodies)),
    });
  }
  await robot.step(commands[step]);
  if (step >= first && step <= last && robot.images.at(-1).every((pixel) => pixel === 0.5)) {
    saturated.push(step);
  }
  crossings.update(sim.data.qpos[0], sim.data.qpos[1]);
}
const [x, y, z] = sim.data.qpos;
if (!crossings.count || Math.hypot(x - course.end[0], y - course.end[1]) > 1 || Math.abs(z - course.end[2]) > 0.25) {
  throw new Error('Recording did not finish the vault upright.');
}
if (saturated.length !== 6 || saturated.at(-1) - saturated[0] !== 5 || meta.control_dt !== 0.02) {
  throw new Error('The new run differs from the six-frame observation on the page.');
}

const record = {
  clip: course.name, variant, lagSeed, first, dt: meta.control_dt, boxes: course.boxes,
  poster: 0, atLimit: saturated.map((step) => step - first), frames, surfaces,
};
const bytes = gzipSync(JSON.stringify(record), { level: 9 });
writeFileSync(new URL('../media/vision-vault.json.gz', import.meta.url), bytes);
console.log(frames.length, 'poses,', bytes.length, 'bytes. All pixels at far limit on steps', saturated);
