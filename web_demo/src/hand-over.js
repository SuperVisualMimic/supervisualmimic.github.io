// Taking the keys in the middle of an obstacle: the route keeps the commands
// until the robot is over it and on its feet. Told to stand halfway through a
// vault or a climb, the robot would have nothing to stand on.
const BEFORE = 0.6, AFTER = 0.5;  // metres along the route ahead of an obstacle and behind it
const LONGEST = 10;  // seconds after which the keys have the commands in any case

export class HandOver {
  constructor(course, commander, dt) {
    const { travelled } = commander;
    this.commander = commander;
    this.spans = course.obstacles.map(({ first, last }) => [travelled[first] - BEFORE, travelled[last] + AFTER]);
    this.steps = Math.round(LONGEST / dt);
    this.begun = false;
  }

  // Does the route still have the commands, with the robot at `qpos`?
  busy(qpos) {
    const { commander } = this;
    if (this.steps-- <= 0 || commander.done) return false;
    const at = commander.travelled[commander.frame];
    if (this.spans.some(([from, to]) => at >= from && at <= to)) return this.begun = true;
    // Past an obstacle it left with a roll the robot has yet to get up.
    return this.begun && 1 - 2 * (qpos[4] ** 2 + qpos[5] ** 2) < 0.8;
  }
}
