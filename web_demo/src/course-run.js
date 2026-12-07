// Runs until the robot has physically crossed each obstacle in order and
// settled at the finish. The reference frame alone cannot establish either.
import { Crossings } from './crossing.js';
import { headingOf, RUN, WALK, STAND } from './commander.js';

function steerToward(target, qpos, yaw, gait) {
  const angle = Math.atan2(target[1] - qpos[1], target[0] - qpos[0]) - yaw;
  const turn = Math.atan2(Math.sin(angle), Math.cos(angle));
  if (Math.abs(turn) > 0.65) return gait + (turn > 0 ? 2 : 4);
  if (Math.abs(turn) > 0.14) return gait + (turn > 0 ? 1 : 3);
  return gait;
}

export class CourseRun {
  constructor(course, commander) {
    this.course = course;
    this.commander = commander;
    this.travelGait = course.travelGait ?? RUN;
    this.crossings = new Crossings(course);
    this.settled = this.fallen = this.idle = this.time = 0;
    this.furthest = 0;
    this.result = '';
  }

  command(qpos) {
    const { course, commander } = this;
    const yaw = headingOf(qpos.subarray(3, 7));
    const cmd = commander.step(qpos[0], qpos[1], yaw);
    const cleared = this.crossings.count;
    // The pelvis clears a ledge before the reference has finished its roll.
    if (course.obstacles[cleared - 1]?.roll && commander.frame < course.legs[cleared - 1].last) return cmd;
    if (this.crossings.count === course.obstacles.length) {
      const dx = course.end[0] - qpos[0], dy = course.end[1] - qpos[1];
      const remaining = Math.hypot(dx, dy);
      if (remaining < course.finishRadius * 0.7) return STAND;
      if (remaining < 1.8 || commander.done) {
        return steerToward(course.end, qpos, yaw, WALK);
      }
    }
    // Look ahead in metres. A running approach needs an earlier correction,
    // and its lateral error matters even inside the clip commander's quiet zone.
    const frame = commander.frame;
    const leavingObstacle = cleared > 0 && frame <= course.legs[cleared - 1].last;
    const next = course.obstacles[cleared];
    const { entry, tightTurn } = course.legs[cleared];
    let gait = this.travelGait;
    if (leavingObstacle) {
      if (course.obstacles[cleared - 1].kind !== 'step') gait = WALK;
    } else if (next && next.kind !== 'step') {
      if (frame >= entry) gait = commander.commands[frame];
      else if (commander.commands[entry] === WALK) {
        const approach = course.path[entry];
        if (Math.hypot(approach[0] - qpos[0], approach[1] - qpos[1]) < 1) gait = WALK;
      }
    }
    // Walk a tight turn between obstacles, then accelerate into the next
    // approach once the robot is within 0.3 seconds of its straight section.
    if (next && cleared > 0 && tightTurn && frame < entry - Math.round(0.3 / commander.dt)) gait = WALK;
    // Hold the crossing gait through takeoff and landing. Once the exit has
    // actually been crossed, steer again even if the route frame lags behind.
    if (next && frame >= next.first - 14 && frame <= next.last + 12) return gait;
    if (gait !== WALK && gait !== RUN) return cmd;
    const here = course.path[frame], look = gait === RUN ? 1.35 : 0.8;
    let ahead = frame;
    while (ahead < commander.last && Math.hypot(course.path[ahead][0] - here[0], course.path[ahead][1] - here[1]) < look) ahead++;
    return steerToward(course.path[ahead], qpos, yaw, gait);
  }

  observe(qpos, qvel, dt, automatic = true) {
    const { course, commander, crossings } = this;
    crossings.update(qpos[0], qpos[1], true);
    this.time += dt;
    const upright = 1 - 2 * (qpos[4] ** 2 + qpos[5] ** 2);
    this.fallen = qpos[2] < 0.38 || (qpos[2] < 0.58 && upright < 0.35) ? this.fallen + dt : 0;
    const arrived = Math.hypot(qpos[0] - course.end[0], qpos[1] - course.end[1]) <= course.finishRadius;
    const standing = arrived && crossings.count === course.obstacles.length && upright > 0.75 &&
      qpos[2] > 0.62 && Math.hypot(qvel[0], qvel[1]) < 0.25;
    this.settled = standing ? this.settled + dt : 0;
    const next = crossings.count;
    const obstacle = course.obstacles[next];
    const label = obstacle && 'obstacle ' + (next + 1) + ' (' + obstacle.label + ')';
    let where = obstacle ? 'on approach to ' + label : 'on the way to the finish';
    if (obstacle && commander.frame >= course.legs[next].entry) where = 'at ' + label;
    if (next > 0 && commander.frame <= course.legs[next - 1].last) {
      where = 'after obstacle ' + next + ' (' + course.obstacles[next - 1].label + ')';
    }
    if (commander.frame > this.furthest + 2) {
      this.furthest = commander.frame;
      this.idle = 0;
    } else if (automatic) this.idle += dt;
    else this.idle = 0;
    const rolling = [next - 1, next].some(i => {
      const ledge = course.obstacles[i];
      return ledge?.roll && commander.frame >= ledge.first && commander.frame <= course.legs[i].last &&
        Math.hypot(qpos[0] - ledge.exit[0], qpos[1] - ledge.exit[1]) < 3.3;
    });
    if (this.fallen >= (rolling ? 1.6 : 0.4)) this.result = 'Fell ' + where;
    else if (this.settled >= 0.5) this.result = 'Course complete';
    else if (obstacle && commander.frame > course.legs[next].last + 10) this.result = 'Missed ' + label;
    else if (automatic && (this.idle > 6 || this.time > 10 + course.frames * dt * 3)) this.result = 'Stalled ' + where;
    return this.result;
  }
}
