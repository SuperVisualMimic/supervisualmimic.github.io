// Gives the robot its direction commands the way a person steering it would:
// by the point of the reference's route the robot has reached, not by the
// clock. One robot's copy of supermimic/terrain/commander.py, which explains
// the rules.
export const STAND = 0, WALK = 1, RUN = 6;

const wrap = (angle) => Math.atan2(Math.sin(angle), Math.cos(angle));

// The clips with their routes as they are read: per frame `path` [x, y] in
// metres and `heading` in radians, from the steps in millimetres and in
// ten-thousandths of a radian that the file holds (tools/build_assets.py).
export function withRoutes(tables) {
  for (const course of tables.courses) {
    const steps = course.path_mm, count = steps.length / 2;
    course.path = new Array(count);
    let x = 0, y = 0, angle = 0;
    for (let f = 0; f < count; f++) {
      x += steps[2 * f];
      y += steps[2 * f + 1];
      course.path[f] = [x / 1000, y / 1000];
    }
    course.heading = course.heading_e4.map((step) => (angle += step) / 10000);
    delete course.path_mm;
    delete course.heading_e4;
  }
  return tables;
}

// The direction command of every frame of a clip.
export function commandsOf(course) {
  const commands = [];
  for (const [command, count] of course.commands) {
    for (let i = 0; i < count; i++) commands.push(command);
  }
  return commands;
}

// The frames of every stretch that stays `below` and holds a `low` frame.
function settles(low, below) {
  const after = (low, below) => {
    const out = new Array(low.length);
    let lastLow = -1, lastBreak = -1;
    for (let f = 0; f < low.length; f++) {
      if (low[f]) lastLow = f;
      if (!below[f]) lastBreak = f;
      out[f] = below[f] && lastLow > lastBreak;
    }
    return out;
  };
  const forward = after(low, below);
  const backward = after([...low].reverse(), [...below].reverse()).reverse();
  return forward.map((value, f) => value || backward[f]);
}

export class Commander {
  // tables: { commander: its settings, left_of, right_of }, turnRate: degrees
  // per second each command turns by, dt: seconds per control step.
  constructor(tables, turnRate, dt) {
    this.cfg = tables.commander;
    this.leftOf = tables.left_of;
    this.rightOf = tables.right_of;
    this.turnSign = turnRate.map(Math.sign);
    this.dt = dt;
    this.window = Math.round(this.cfg.window / dt);
  }

  // Put the robot at the start of the clip's route.
  reset(course) {
    const { cfg, dt } = this;
    const path = course.path, count = path.length;
    this.path = path;
    this.heading = course.heading;
    this.commands = commandsOf(course);
    this.last = count - 1;

    // The direction and speed of travel around each frame.
    const stride = Math.max(Math.round(cfg.stride / dt), 1);
    this.speed = new Array(count);
    this.tangent = new Array(count);
    for (let f = 0; f < count; f++) {
      const ahead = Math.min(f + stride, this.last), behind = Math.max(f - stride, 0);
      const dx = path[ahead][0] - path[behind][0], dy = path[ahead][1] - path[behind][1];
      this.speed[f] = Math.hypot(dx, dy) / (Math.max(ahead - behind, 1) * dt);
      this.tangent[f] = Math.atan2(dy, dx);
    }
    // Where the reference is going nowhere the point moves on with time.
    const settled = settles(this.speed.map((v) => v < cfg.slow), this.speed.map((v) => v < cfg.moving));
    this.timed = settled.map((value, f) => value || this.commands[f] === STAND);
    this.turn = this.commands.map((command, f) => (this.timed[f] ? 0 : this.turnSign[command]));

    const travelled = new Array(count).fill(0);
    this.travelled = travelled;
    for (let f = 1; f < count; f++) {
      travelled[f] = travelled[f - 1] +
        Math.hypot(path[f][0] - path[f - 1][0], path[f][1] - path[f - 1][1]);
    }
    const near = new Array(count).fill(false);
    for (const { first, last } of course.obstacles) {
      const from = travelled[first] - cfg.lead, to = travelled[last] + cfg.trail;
      for (let f = 0; f < count; f++) if (travelled[f] >= from && travelled[f] <= to) near[f] = true;
    }
    this.steers = this.commands.map(
      (command, f) => (command === WALK || command === RUN) && !this.timed[f] && !near[f]);

    this.frame = 0;
    this.error = 0;
    this.swap = 0;
  }

  get done() {
    return this.frame >= this.last;
  }

  // The command for a robot at (x, y) heading `yaw` radians; `frame` becomes
  // the point of the route it has reached.
  step(x, y, yaw) {
    const { cfg, path, last } = this;
    const here = this.frame;
    // Towards the nearest point of the route ahead.
    let nearest = here, best = Infinity;
    for (let offset = 0; offset <= this.window; offset++) {
      const f = Math.min(here + offset, last);
      const distance = Math.hypot(path[f][0] - x, path[f][1] - y);
      if (distance < best) { best = distance; nearest = f; }
    }
    nearest = Math.min(nearest, here + cfg.reach);
    const onward = Math.max(nearest, here + (this.timed[here] ? 1 : 0));
    // Through a turn the point waits for the robot to come round, and no longer.
    const turn = this.turn[here];
    const short = turn * wrap(this.heading[here] - yaw);
    const through = short > cfg.turned ? here : Math.max(nearest, here + 1);
    const frame = Math.min(turn !== 0 ? through : onward, last);
    this.frame = frame;

    // Head as the reference does, turned towards the route by how far off it.
    const tangent = this.tangent[frame];
    const dx = x - path[frame][0], dy = y - path[frame][1];
    const left = Math.cos(tangent) * dy - Math.sin(tangent) * dx;
    const speed = Math.max(this.speed[frame], cfg.slow);
    const back = Math.min(Math.max(Math.atan(cfg.gain * left / speed), -cfg.approach), cfg.approach);
    const steers = this.steers[frame];
    const blend = cfg.smooth <= 0 ? 1 : Math.min(this.dt / cfg.smooth, 1);
    let error = wrap(this.heading[frame] - back - yaw);
    error = this.error + blend * (error - this.error);
    this.error = error = steers ? error : 0;

    let swap = this.swap;
    if (error > cfg.engage) swap = 1;
    if (error < -cfg.engage) swap = -1;
    if (swap * error < cfg.release) swap = 0;
    this.swap = swap = steers ? swap : 0;

    const command = this.commands[frame];
    return swap > 0 ? this.leftOf[command] : swap < 0 ? this.rightOf[command] : command;
  }
}

// Yaw in radians of a (w, x, y, z) quaternion.
export function headingOf(q) {
  return Math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] * q[2] + q[3] * q[3]));
}
