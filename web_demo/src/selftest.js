// Checks the page's simulator, camera, policy and commander against plain
// MuJoCo and the training code (assets/parity.json), then plays a few clips.
// Results appear in the browser console and on the self-test page.
import { Commander, commandsOf, RUN, WALK, STAND } from './commander.js';
import { appendPlacement, compileCourse, exampleLayout, obstacleLibrary } from './course-builder.js';
import { CourseRun, recordedCourseCommands } from './course-run.js';
import { Crossings, ROLL_CLIMB_COURSE } from './crossing.js';
import { Robot } from './robot.js?v=9';

export async function report(line) {
  console.log(line);
}

function maxAbs(a, b, count) {
  let worst = 0;
  for (let i = 0; i < count; i++) worst = Math.max(worst, Math.abs(a[i] - b[i]));
  return worst;
}

export async function parity({ sim, camera, policy }, cases) {
  const worst = { proprio: 0, depth: 0, depthTraining: 0, action: 0, physics: 0 };
  let offPixels = 0, pixels = 0;
  const obs = new Float64Array(sim.obsDim);
  const image = new Float32Array(camera.numPixels);
  const sensed = 6 + 2 * sim.numActions;
  for (const c of cases) {
    sim.placeBoxes(c.boxes);
    sim.setState(c.qpos, c.qvel);
    sim.proprioception(obs);
    worst.proprio = Math.max(worst.proprio, maxAbs(obs, c.obs, sensed));
    camera.render(sim, image);
    worst.depth = Math.max(worst.depth, maxAbs(image, c.depth, image.length));
    for (let i = 0; i < image.length; i++) {
      pixels++;
      if (Math.abs(image[i] - c.depth_training[i]) > 0.01) offPixels++;
    }
    const action = await policy.act(
      Float32Array.from(c.history.flat()), Float32Array.from(c.depth_seen), c.command);
    worst.action = Math.max(worst.action, maxAbs(action, c.action, action.length));
    sim.apply(Float64Array.from(c.action));
    worst.physics = Math.max(worst.physics, maxAbs(sim.data.qpos, c.next_qpos, c.next_qpos.length));
  }
  await report(`parity over ${cases.length} states: proprioception ${worst.proprio.toExponential(2)}, ` +
    `depth vs plain MuJoCo ${worst.depth.toExponential(2)}, ` +
    `depth pixels off the training simulator's by >0.01: ${(100 * offPixels / pixels).toFixed(2)}%, ` +
    `action ${worst.action.toExponential(2)}, one control step of physics ${worst.physics.toExponential(2)}`);
  return worst;
}

// The page's commander against the training code's on the same robot path.
export async function steering(courses, tables, meta, cases) {
  for (const c of cases) {
    const course = courses.find((candidate) => candidate.name === c.name);
    const commander = new Commander(tables, meta.command_turn_rate, meta.control_dt);
    commander.reset(course);
    let same = 0;
    c.robot.forEach(([x, y, yaw], step) => {
      const command = commander.step(x, y, yaw);
      if (commander.frame === c.answers[step][0] && command === c.answers[step][1]) same++;
    });
    await report(`commander on ${c.name}: ${same} of ${c.robot.length} steps give the ` +
      `training code's route point and command`);
  }
}

// Play a clip to its end, with its commands by the clock or from `commander`.
export async function playthrough({ sim, robot }, course, commander = null) {
  sim.placeBoxes(course.boxes);
  sim.setState(course.qpos, course.qvel);
  robot.reset();
  const commands = commandsOf(course);
  const crossings = new Crossings(course);
  const checkRoll = commander && course.name === ROLL_CLIMB_COURSE;
  let inverted = false, recovered = false;
  let routeCommand;
  let steps = course.frames - 1, lowest = Infinity, taken = 0;
  if (commander) {
    commander.reset(course);
    routeCommand = recordedCourseCommands(course, commander, crossings);
    steps = Math.ceil(commander.cfg.time_limit * course.frames);
  }
  const start = performance.now();
  for (let step = 0; step < steps; step++) {
    const qpos = sim.data.qpos;
    const command = routeCommand ? routeCommand(qpos) : commands[step];
    if (commander && commander.done) break;
    await robot.step(command);
    const pose = sim.data.qpos;
    if (commander) crossings.update(pose[0], pose[1]);
    if (checkRoll && crossings.entered[0] && !crossings.entered[1]) {
      const upright = 1 - 2 * (pose[4] ** 2 + pose[5] ** 2);
      if (command === 11 && upright < 0 && pose[2] < 0.7) inverted = true;
      if (inverted && upright > 0.78 && pose[2] > 0.6) recovered = true;
    }
    taken++;
    lowest = Math.min(lowest, pose[2]);
  }
  const elapsed = performance.now() - start;
  const qpos = sim.data.qpos;
  const distance = Math.hypot(qpos[0] - course.end[0], qpos[1] - course.end[1]);
  const height = Math.abs(qpos[2] - course.end[2]);
  const cleared = crossings.count === course.obstacles.length;
  const ok = distance < 1.0 && height < 0.25 && (!checkRoll || (recovered && cleared));
  if (checkRoll) {
    await report(`course 269 roll recovered: ${recovered}, ${crossings.count} of ${course.obstacles.length} crossed`);
  }
  await report(`${ok ? 'ok  ' : 'MISS'} ${commander ? 'commander' : 'clock    '} ${course.name}: ` +
    `ends ${distance.toFixed(2)} m from the reference's end after ${(taken * sim.meta.control_dt).toFixed(1)} s ` +
    `of ${(course.frames * sim.meta.control_dt).toFixed(1)} s, pelvis ${qpos[2].toFixed(2)} m ` +
    `(lowest ${lowest.toFixed(2)}), ${(elapsed / Math.max(taken, 1)).toFixed(1)} ms per control step`);
  return ok;
}


// Repeat the two authored layouts with reproducible samples of the camera lag.
export async function builderTrials({sim, camera, policy}, courses, commander) {
  const library = obstacleLibrary(courses);
  // Append every shape to a rotated approach. Every component of the
  // adjustable climb must reach the requested height in the compiled terrain.
  for (const [kind, template] of library) {
    const layout = exampleLayout(true);
    const { item, finish } = appendPlacement(layout, library, kind);
    if (kind === 'climb') item.heightCm = 83;
    layout.obstacles.push(item);
    layout.finish = finish;
    const result = compileCourse(layout, library, sim.meta);
    if (result.issues.length) throw new Error(template.label + ' append: ' + result.issues[0].message);
    const parts = result.obstacles.at(-1).boxes;
    if (parts.length !== template.boxes.length) throw new Error(template.label + ' is missing terrain.');
    if (kind === 'climb' && parts.some(i => Math.abs(result.boxes[i][2] + result.boxes[i][9] / 2 - 0.83) > 1e-6)) {
      throw new Error('Custom climb height did not reach the terrain.');
    }
  }
  // With no obstacles, the whole route is also the final leg. It should
  // accept running and live gait changes until the robot nears the finish.
  const flat = compileCourse({start: [0, 0], finish: [10, 0], obstacles: []}, library, sim.meta);
  commander.reset(flat);
  const flatRun = new CourseRun(flat, commander);
  const pose = Float64Array.from(flat.qpos);
  if (flatRun.command(pose) !== RUN) throw new Error('The open-ground course must start running.');
  flatRun.travelGait = WALK;
  if (flatRun.command(pose) !== WALK) throw new Error('The open-ground gait did not switch to walking.');
  flatRun.travelGait = RUN;
  pose[0] = 9;
  if (flatRun.command(pose) !== WALK) throw new Error('The robot must slow down at the finish.');
  pose[0] = 10;
  if (flatRun.command(pose) !== STAND) throw new Error('The robot must stand in the finish zone.');
  await report('Custom course gait checks passed');
  const trials = 8;
  for (const bent of [false, true]) {
    const course = compileCourse(exampleLayout(bent), library, sim.meta);
    if (course.issues.length) throw new Error(course.issues[0].message);
    let completed = 0;
    const layout = bent ? '30° turn' : 'straight';
    for (let seed = 1; seed <= trials; seed++) {
      let state = seed;
      const random = () => {
        state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
        return state / 2 ** 32;
      };
      const robot = new Robot(sim, camera, policy, sim.meta, random);
      sim.placeBoxes(course.boxes);
      sim.setState(course.qpos, course.qvel);
      commander.reset(course);
      const run = new CourseRun(course, commander);
      while (!run.result) {
        await robot.step(run.command(sim.data.qpos));
        run.observe(sim.data.qpos, sim.data.qvel, sim.meta.control_dt);
      }
      if (run.result === 'Course complete') completed++;
      await report(layout + ', seed ' + seed + ' · ' + run.result + ' · ' + run.crossings.count + ' crossed');
    }
    await report(layout + ' completed ' + completed + '/' + trials + ' trials');
  }
}
