// The deployment loop around the policy: what it is given each control step
// and what becomes of its answer. It follows Player.act of scripts/sim2sim.py.
const LATENCY = 0.03;  // seconds from the camera taking a picture to the policy having it

export class Robot {
  // policy may be given later (robot.policy = ...), before the first step.
  constructor(sim, camera, policy, meta, random = Math.random) {
    this.sim = sim;
    this.random = random;
    this.camera = camera;
    this.policy = policy;
    this.frames = meta.history_length;
    this.obsDim = meta.obs_dim;
    this.lag = meta.camera.lag;
    // Pictures per second of a camera with a clock of its own; without it
    // there is a picture at every control step.
    this.captureHz = meta.camera.capture_hz ?? 0;
    this.imageAge = meta.camera.target_age_s ?? 0.07;
    this.history = new Float32Array(this.frames * this.obsDim);
    this.obs = new Float64Array(this.obsDim);
    this.images = [];
    this.captures = [];
    this.image = new Float32Array(camera.numPixels);
    this.captureIfDue = () => this._captureIfDue();
    this.reset();
  }

  reset() {
    this.generation = (this.generation ?? 0) + 1;
    this.fresh = true;
    this.images = [];
    this.captures = [];
  }

  _picture() {
    return this.camera.render(this.sim, new Float32Array(this.camera.numPixels));
  }

  // A picture at every control step, seen some steps late.
  _laggedImage() {
    const [low, high] = this.lag;
    const image = this._picture();
    if (this.fresh) this.images = Array(high + 1).fill(image);
    else this.images = [...this.images.slice(1), image];
    const lag = low + Math.floor(this.random() * (high - low + 1));
    return this.images[high - lag];
  }

  // Pictures at the camera's own rate: of those that have arrived, the one
  // whose age is closest to the one the policy expects.
  _periodicImage() {
    const now = this.sim.data.time;
    if (this.fresh) {
      // The camera is already running as the robot stands at its start.
      const period = 1 / this.captureHz, still = this._picture();
      this.nextCapture = now + this.random() * period;
      this.captures = Array.from({ length: 12 }, (_, i) => [this.nextCapture - (12 - i) * period, still]);
    }
    let seen, least = Infinity;
    for (const [time, image] of this.captures) {
      if (time + LATENCY > now) continue;
      const off = Math.round(1e4 * Math.abs(time - (now - this.imageAge)));
      if (off < least) {
        least = off;
        seen = image;
        this.imageTime = time;
      }
    }
    return seen;
  }

  // Between control steps, when the camera's clock ticks.
  _captureIfDue() {
    const { sim } = this;
    if (sim.data.time + 1e-9 < this.nextCapture) return;
    sim.mujoco.mj_kinematics(sim.model, sim.data);
    this.captures.push([sim.data.time, this._picture()]);
    if (this.captures.length > 16) this.captures.shift();
    this.nextCapture += 1 / this.captureHz;
  }

  // One control step under a direction command.
  async step(command) {
    const { sim, frames, obsDim, history } = this;
    sim.proprioception(this.obs);
    if (this.fresh) {
      // A fresh window repeats the first frame, as in training.
      for (let f = 0; f < frames; f++) history.set(this.obs, f * obsDim);
    } else {
      history.copyWithin(0, obsDim);
      history.set(this.obs, (frames - 1) * obsDim);
    }
    // The camera reports late: the image is of the state some steps ago.
    this.image = this.captureHz ? this._periodicImage() : this._laggedImage();
    this.fresh = false;
    const generation = this.generation;
    const action = await this.policy.act(history, this.image, command);
    if (this.generation !== generation) return null; // The user restarted during inference.
    sim.apply(action, this.captureHz ? this.captureIfDue : null);
    return action;
  }
}
