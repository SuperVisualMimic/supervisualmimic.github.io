// The deployment loop around the policy: what it is given each control step
// and what becomes of its answer. It follows Player.act of scripts/sim2sim.py.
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
    this.history = new Float32Array(this.frames * this.obsDim);
    this.obs = new Float64Array(this.obsDim);
    this.images = [];
    this.image = new Float32Array(camera.numPixels);
    this.reset();
  }

  reset() {
    this.generation = (this.generation ?? 0) + 1;
    this.fresh = true;
    this.images = [];
  }

  // One control step under a direction command.
  async step(command) {
    const { sim, camera, frames, obsDim, history } = this;
    sim.proprioception(this.obs);
    if (this.fresh) {
      // A fresh window repeats the first frame, as in training.
      for (let f = 0; f < frames; f++) history.set(this.obs, f * obsDim);
    } else {
      history.copyWithin(0, obsDim);
      history.set(this.obs, (frames - 1) * obsDim);
    }
    // The camera reports late: the image is of the state some steps ago.
    const [low, high] = this.lag;
    const image = camera.render(sim, new Float32Array(camera.numPixels));
    if (this.fresh) this.images = Array(high + 1).fill(image);
    else this.images = [...this.images.slice(1), image];
    this.fresh = false;
    const lag = low + Math.floor(this.random() * (high - low + 1));
    this.image = this.images[high - lag];
    const generation = this.generation;
    const action = await this.policy.act(history, this.image, command);
    if (this.generation !== generation) return null; // The user restarted during inference.
    sim.apply(action);
    return action;
  }
}
