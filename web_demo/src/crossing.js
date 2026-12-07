// Which obstacles of its terrain the robot has crossed, by the rule the
// evaluation uses (supermimic/terrain/crossing.py): it was over the obstacle's
// boxes, is over them no longer, and is past the point where the reference left.
const KINDS = {
  lowstep: 'step', highstep: 'step at a run',
  lowclimb58: 'climb 58 cm', highclimb58: 'climb 58 cm at a run',
  lowclimb: 'climb 76 cm', highclimb: 'climb 76 cm at a run',
  lowclimb76: 'climb 76 cm', highclimb76: 'climb 76 cm at a run',
  lowclimb94: 'climb 94 cm', highclimb94: 'climb 94 cm at a run',
  lowroll78: 'roll off 78 cm', lowroll90: 'roll off 90 cm', highroll134: 'wall 134 cm',
  hurdle: 'hurdle', dashvault: 'dash vault', speedvault: 'speed vault',
  catvault: 'cat vault', jump35: 'gap jump',
};

export const ROLL_CLIMB_COURSE = 'course__269_lowroll90-highclimb-lowclimb58';

// A name for each obstacle of a terrain, from the name of its clip.
export function obstacleNames(course) {
  const [group, rest] = course.name.split('__');
  const keys = group === 'course' ? rest.replace(/^\d+_/, '').split('-') : [group.replaceAll('_', '')];
  const count = course.obstacles.length;
  // The live commander walks the middle climb on this course.
  if (course.name === ROLL_CLIMB_COURSE) return [KINDS.lowroll90, KINDS.lowclimb76, KINDS.lowclimb58];
  if (keys.length === count) return keys.map((key) => KINDS[key] ?? key);
  if (keys.length === 1) return course.obstacles.map(() => KINDS[keys[0]] ?? keys[0]);
  return course.obstacles.map((_, index) => `obstacle ${index + 1}`);
}

function over(x, y, box) {
  if (box[2] + 0.5 * box[9] <= 0) return false;
  const w = box[3], z = box[6];
  const cos = w * w - z * z, sin = 2 * w * z;
  const rx = x - box[0], ry = y - box[1];
  return Math.abs(cos * rx + sin * ry) <= 0.5 * box[7] && Math.abs(-sin * rx + cos * ry) <= 0.5 * box[8];
}

export class Crossings {
  constructor(course, beyond = 0.5) {
    this.course = course;
    this.beyond = beyond;
    this.on = course.obstacles.map(() => false);
    this.entered = course.obstacles.map(() => false);
    this.crossed = course.obstacles.map(() => false);
  }

  update(x, y, ordered = false) {
    const { course } = this;
    const next = ordered ? this.crossed.indexOf(false) : -1;
    course.obstacles.forEach((obstacle, m) => {
      if (ordered && m !== next) return;
      const on = obstacle.boxes.some((k) => over(x, y, course.boxes[k]));
      const past = (x - obstacle.exit[0]) * obstacle.heading[0] +
        (y - obstacle.exit[1]) * obstacle.heading[1] >= this.beyond;
      this.on[m] = on;
      if (on) this.entered[m] = true;
      if (this.entered[m] && !on && past) this.crossed[m] = true;
    });
  }

  get count() {
    return this.crossed.filter(Boolean).length;
  }
}
