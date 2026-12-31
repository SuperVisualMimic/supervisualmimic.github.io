// The robot and its boxes in MuJoCo compiled to WebAssembly: the same engine
// and version as the plain-MuJoCo runner (scripts/sim2sim.py), which this file
// follows step for step.
import loadMujoco from '../vendor/mujoco/mujoco.js';

// Rotation matrix (row-major, 9) of a (w, x, y, z) quaternion.
export function quatToMat(q, out) {
  const [w, x, y, z] = q;
  out[0] = 1 - 2 * (y * y + z * z); out[1] = 2 * (x * y - w * z); out[2] = 2 * (x * z + w * y);
  out[3] = 2 * (x * y + w * z); out[4] = 1 - 2 * (x * x + z * z); out[5] = 2 * (y * z - w * x);
  out[6] = 2 * (x * z - w * y); out[7] = 2 * (y * z + w * x); out[8] = 1 - 2 * (x * x + y * y);
  return out;
}

export class Sim {
  // modelBytes: the compiled model; wasm: the engine's binary, which it would
  // otherwise fetch itself.
  static async load(modelBytes, meta, wasm) {
    const mujoco = await loadMujoco({ wasmBinary: wasm });
    const vfs = new mujoco.MjVFS();
    vfs.addBuffer('model.mjb', modelBytes);
    const model = mujoco.MjModel.from_binary_path('model.mjb', vfs);
    vfs.delete();
    return new Sim(mujoco, model, meta);
  }

  constructor(mujoco, model, meta) {
    this.mujoco = mujoco;
    this.model = model;
    this.data = new mujoco.MjData(model);
    this.meta = meta;
    this.numActions = meta.default_joint_pos.length;
    this.obsDim = meta.obs_dim;
    this.lastAction = new Float64Array(this.numActions);
    this.boxes = [];
    this._mat = new Float64Array(9);
  }

  // Give the pool the boxes (each [x, y, z, qw, qx, qy, qz, sx, sy, sz]); the
  // rest of the pool is parked underground.
  placeBoxes(boxes) {
    const { model, data, meta } = this;
    const slots = meta.boxes;
    const size = model.geom_size, rbound = model.geom_rbound, aabb = model.geom_aabb;
    const bvh = model.bvh_aabb, bvhadr = model.body_bvhadr;
    const mocapPos = data.mocap_pos, mocapQuat = data.mocap_quat;
    this.boxes = [];
    for (let slot = 0; slot < slots.mocap.length; slot++) {
      const box = slot < boxes.length ? boxes[slot] : slots.parked;
      const geom = slots.geoms[slot], mocap = slots.mocap[slot], body = slots.bodies[slot];
      const half = [0.5 * box[7], 0.5 * box[8], 0.5 * box[9]];
      size.set(half, 3 * geom);
      rbound[geom] = Math.hypot(half[0], half[1], half[2]);
      aabb.set([0, 0, 0, ...half], 6 * geom);
      // The engine's tree over a body's geoms was built for the boxes as compiled.
      const node = bvhadr[body];
      if (node >= 0) bvh.set([0, 0, 0, ...half], 6 * node);
      mocapPos.set(box.slice(0, 3), 3 * mocap);
      mocapQuat.set(box.slice(3, 7), 4 * mocap);
      if (slot < boxes.length) this.boxes.push(Float64Array.from(box));
    }
  }

  setState(qpos, qvel) {
    this.mujoco.mj_resetData(this.model, this.data);
    this.placeBoxes(this.boxes.map((box) => Array.from(box)));
    this.data.qpos.set(qpos);
    this.data.qvel.set(qvel);
    this.mujoco.mj_forward(this.model, this.data);
    this.lastAction.fill(0);
  }

  // [projected gravity, angular velocity, joint positions, joint velocities,
  // last action], as the policy expects them.
  proprioception(out) {
    const { data, meta } = this;
    const qpos = data.qpos, qvel = data.qvel, sensor = data.sensordata;
    const m = quatToMat(qpos.subarray(3, 7), this._mat);
    out[0] = -m[6]; out[1] = -m[7]; out[2] = -m[8];
    for (let i = 0; i < 3; i++) out[3 + i] = sensor[meta.gyro_adr + i];
    const n = this.numActions;
    for (let j = 0; j < n; j++) {
      out[6 + j] = qpos[meta.joint_qpos_adr[j]] - meta.default_joint_pos[j];
      out[6 + n + j] = qvel[meta.joint_dof_adr[j]];
      out[6 + 2 * n + j] = this.lastAction[j];
    }
    return out;
  }

  // Hold the action for one control step of the simulator. `beforeEach` runs
  // ahead of every physics step, for a camera that keeps its own time.
  apply(action, beforeEach = null) {
    const { mujoco, model, data, meta } = this;
    const ctrl = data.ctrl;
    for (let j = 0; j < this.numActions; j++) {
      ctrl[meta.joint_actuator[j]] = meta.default_joint_pos[j] + meta.action_scale[j] * action[j];
    }
    for (let i = 0; i < meta.decimation; i++) {
      beforeEach?.();
      mujoco.mj_step(model, data);
    }
    // Sensors and kinematics of the state the step ended in.
    mujoco.mj_forward(model, data);
    this.lastAction.set(action);
  }
}
