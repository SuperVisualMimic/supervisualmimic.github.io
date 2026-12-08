// Keep the approach to the latest clearance, then collect its landing.
// The policy creates a fresh depth image each step, so retaining it is enough.
export class ObstacleReplay {
  constructor(dt) {
    this.leadFrames = Math.ceil(4 / dt);
    this.tailFrames = Math.ceil(0.8 / dt);
    this.reset();
  }

  reset() {
    this.history = [];
    this.seen = new Set();
    this.pending = null;
    this.clip = null;
  }

  capture(data, image, crossed, stopped) {
    if (!this.pending && this.seen.size === crossed.length) return;
    const frame = { pos: new Float32Array(data.xpos), mat: new Float32Array(data.xmat), image };
    this.history.push(frame);
    if (this.history.length > this.leadFrames) this.history.shift();
    if (this.pending) {
      this.pending.frames.push(frame);
      this.tailLeft--;
    }
    for (let i = 0; i < crossed.length; i++) {
      if (crossed[i] && !this.seen.has(i)) {
        this.seen.add(i);
        this.pending = { obstacle: i, frames: this.history.slice() };
        this.tailLeft = this.tailFrames;
      }
    }
    if (this.pending && (this.tailLeft === 0 || stopped)) {
      this.clip = this.pending;
      this.pending = null;
      if (this.seen.size === crossed.length) this.history = [];
    }
  }
}
