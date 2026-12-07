// Compile an ordered layout into the same route and box data as a bundled course.
// Only the local traverse of each obstacle comes from a clip.
import { commandsOf, headingOf, RUN } from './commander.js';
import catalog from './obstacles.json' with { type: 'json' };

export const CLIMB_HEIGHT = { min: 35, max: 110, initial: 76 };
export const FINISH_RADIUS = 0.8;
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const bearing = (a, b) => Math.atan2(b[1] - a[1], b[0] - a[0]);
const rotate = ([x, y], yaw) =>
  [Math.cos(yaw) * x - Math.sin(yaw) * y, Math.sin(yaw) * x + Math.cos(yaw) * y];
const along = (p, yaw, length) => [p[0] + length * Math.cos(yaw), p[1] + length * Math.sin(yaw)];

// Multiply the orientation on the left by a world-frame yaw (MuJoCo w,x,y,z).
function turnQuaternion([w, x, y, z], angle) {
  const c = Math.cos(angle / 2), s = Math.sin(angle / 2);
  return [c*w - s*z, c*x - s*y, c*y + s*x, c*z + s*w];
}

export function obstacleLibrary(courses) {
  const library = new Map();
  for (const spec of catalog) {
    const { kind, label, approach, landing, crossing: index = 0 } = spec;
    const clip = courses.find(c => c.name === spec.source);
    if (!clip) continue;
    const crossing = clip.obstacles[index];
    const min = (clip.obstacles[index - 1]?.last ?? -1) + 1;
    const max = (clip.obstacles[index + 1]?.first ?? clip.frames) - 1;
    const path = clip.path;
    let first = crossing.first, last = crossing.last;
    while (first > min && distance(path[first], path[crossing.first]) < approach) first--;
    while (last < max && distance(path[last], path[crossing.last]) < landing) last++;
    const boxes = crossing.boxes.map(k => clip.boxes[k]);
    const center = [0, 1].map(i => boxes.reduce((sum, b) => sum + b[i], 0) / boxes.length);
    const axis = bearing(path[first], path[last]);
    const local = p => rotate([p[0] - center[0], p[1] - center[1]], -axis);
    library.set(kind, {
      label, roll: !!spec.roll, clip, path: path.slice(first, last + 1).map(local),
      heading: clip.heading.slice(first, last + 1).map(a => a - axis),
      commands: commandsOf(clip).slice(first, last + 1),
      boxes: boxes.map(b => [...local(b), b[2], ...turnQuaternion(b.slice(3, 7), -axis), ...b.slice(7)]),
      first: crossing.first - first, last: crossing.last - first,
      exit: local(crossing.exit), direction: rotate(crossing.heading, -axis),
    });
  }
  return library;
}

export function exampleLayout(bend = false) {
  return {
    start: [0, 0], finish: bend ? along([10, 2.5], Math.PI / 6, 4) : [13, 0],
    obstacles: [{ kind: 'step', x: 3, y: 0, yaw: 0 },
      { kind: 'hurdle', x: bend ? 10 : 9, y: bend ? 2.5 : 0, yaw: bend ? Math.PI / 6 : 0 }],
  };
}

function obstacleLabel(item, template) {
  return item.kind === 'climb' ? template.label + ' · ' + (item.heightCm ?? CLIMB_HEIGHT.initial) + ' cm' : template.label;
}

function placeObstacle(item, template) {
  const world = p => {
    const [x, y] = rotate(p, item.yaw);
    return [x + item.x, y + item.y];
  };
  return {
    ...template, label: obstacleLabel(item, template), path: template.path.map(world), heading: template.heading.map(a => a + item.yaw),
    boxes: template.boxes.map(b => {
      // Raise the top of each component while keeping its base on the ground.
      const delta = item.kind === 'climb' ? (item.heightCm ?? CLIMB_HEIGHT.initial) / 100 - (b[2] + b[9] / 2) : 0;
      return [...world(b), b[2] + delta / 2, ...turnQuaternion(b.slice(3, 7), item.yaw), b[7], b[8], b[9] + delta];
    }),
    exit: world(template.exit), direction: rotate(template.direction, item.yaw), yaw: item.yaw,
  };
}

// Fit the local approach after the preceding landing, then leave room to stop.
export function appendPlacement(layout, library, kind) {
  const previous = layout.obstacles.at(-1);
  const yaw = previous?.yaw ?? bearing(layout.start, layout.finish);
  const from = previous ? placeObstacle(previous, library.get(previous.kind)).path.at(-1) : layout.start;
  const template = library.get(kind);
  const entry = along(from, yaw, 2);
  const offset = rotate(template.path[0], yaw);
  const item = { kind, x: entry[0] - offset[0], y: entry[1] - offset[1], yaw };
  const end = placeObstacle(item, template).path.at(-1);
  const toFinish = rotate([layout.finish[0] - end[0], layout.finish[1] - end[1]], -yaw);
  const keepFinish = toFinish[0] >= 2 && Math.abs(toFinish[1]) <= toFinish[0] * 0.35;
  return { item, finish: keepFinish ? layout.finish : along(end, yaw, 2.5) };
}

// Join the two crossing directions with a cubic.
// The commander advances this route by the robot's measured progress.
function connector(from, to, startYaw, endYaw, dt) {
  const length = distance(from, to), arm = length / 3;
  const a = along(from, startYaw, arm), b = along(to, endYaw, -arm);
  // Sample for a 2.2 m/s run so switching gait mid-course keeps the
  // robot within the commander's forward search window.
  const count = Math.max(1, Math.ceil(length / (2.2 * dt)));
  const points = [];
  for (let i = 1; i <= count; i++) {
    const t = i / count, u = 1 - t;
    const xy = [0, 1].map(k => u**3*from[k] + 3*u*u*t*a[k] + 3*u*t*t*b[k] + t**3*to[k]);
    const tangent = [0, 1].map(k => u*u*(a[k]-from[k]) + 2*u*t*(b[k]-a[k]) + t*t*(to[k]-b[k]));
    points.push({ xy, yaw: Math.atan2(tangent[1], tangent[0]) });
  }
  return points;
}

function nearBox(p, box) {
  const angle = 2 * Math.atan2(box[6], box[3]);
  const [x, y] = rotate([p[0] - box[0], p[1] - box[1]], -angle);
  return Math.abs(x) <= box[7] / 2 + 0.22 && Math.abs(y) <= box[8] / 2 + 0.22;
}

export function compileCourse(layout, library, meta) {
  const { start, finish } = layout;
  const travelGait = layout.travelGait ?? RUN;
  const pieces = layout.obstacles.map(item => placeObstacle(item, library.get(item.kind)));
  const dt = meta.control_dt, issues = [], path = [], heading = [], commands = [], obstacles = [], boxes = [];
  const legs = []; // Indices of each approach and crossing, also used by the editor.
  function append(xy, yaw, cmd) {
    path.push(xy);
    heading.push(yaw);
    const last = commands.at(-1);
    if (last && last[0] === cmd) last[1]++;
    else commands.push([cmd, 1]);
  }
  const startYaw = bearing(start, pieces[0]?.path[0] ?? finish);
  append(start, startYaw, travelGait);
  let from = start, fromYaw = startYaw;
  for (let i = 0; i <= pieces.length; i++) {
    const piece = pieces[i];
    const to = piece?.path[0] ?? finish;
    const angle = bearing(from, to), endYaw = piece?.yaw ?? angle;
    const alignment = Math.min(Math.cos(fromYaw - angle), Math.cos(endYaw - angle));
    const tightTurn = distance(from, to) < 6 &&
      Math.min(alignment, Math.cos(endYaw - fromYaw)) < Math.cos(Math.PI / 9);
    const segment = (i === 0 ? 'Start' : 'Obstacle ' + i) + ' → ' + (piece ? 'obstacle ' + (i + 1) : 'finish');
    const warn = message => issues.push({ leg: i, message: segment + ' · ' + message });
    if (distance(from, to) < 0.8 || alignment < 0.05) {
      warn('Leave more room along the crossing arrows.');
    }
    const first = path.length - 1;
    const join = connector(from, to, fromYaw, endYaw, dt);
    for (const [index, point] of join.entries()) {
      const atEntry = piece && index === join.length - 1;
      append(point.xy, point.yaw, atEntry ? piece.commands[0] : travelGait);
    }
    const entry = path.length - 1;
    if (piece) {
      // The connector already contributed the first point of the local path.
      for (let k = 1; k < piece.path.length; k++) append(piece.path[k], piece.heading[k], piece.commands[k]);
      const slots = piece.boxes.map(box => boxes.push(box) - 1);
      obstacles.push({ kind: layout.obstacles[i].kind, label: piece.label, roll: piece.roll, boxes: slots, first: entry + piece.first, last: entry + piece.last,
        exit: piece.exit, heading: piece.direction });
      from = piece.path.at(-1);
      fromYaw = piece.yaw;
    }
    legs.push({ first, entry, last: path.length - 1, tightTurn });
    if (pieces.some((other, j) => {
      const points = path.slice(first, j === i ? entry + 1 : path.length);
      return points.some(p => other.boxes.some(box => nearBox(p, box)));
    })) warn('The route clips an obstacle outside its crossing.');
  }
  if (boxes.length > meta.boxes.mocap.length) {
    issues.push({ leg: -1, message: 'This layout needs ' + boxes.length + ' of ' + meta.boxes.mocap.length + ' available boxes.' });
  }
  const standing = library.values().next().value.clip;
  const qpos = [...standing.qpos], qvel = [...standing.qvel];
  const yaw = startYaw - headingOf(qpos.slice(3, 7));
  qpos.splice(0, 2, ...start);
  qpos.splice(3, 4, ...turnQuaternion(qpos.slice(3, 7), yaw));
  qvel.splice(0, 2, ...rotate(qvel, yaw));
  return { name: 'custom', travelGait, path, heading, commands, frames: path.length, boxes, obstacles, qpos, qvel,
    end: [...finish, qpos[2]], legs, issues, finishRadius: FINISH_RADIUS };
}
