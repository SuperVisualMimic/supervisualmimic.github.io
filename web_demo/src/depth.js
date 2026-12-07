// The policy's depth camera: rays from a camera on the torso against the boxes,
// the ground and the capsules that stand in for the robot's limbs, in closed
// form. It follows cast_rays / cast_rays_at_capsules of scripts/sim2sim.py.
const NO_HIT = 1.0e3;

export class DepthCamera {
  constructor(meta) {
    const camera = meta.camera;
    this.camera = camera;
    this.height = camera.height;
    this.width = camera.width;
    this.numPixels = camera.height * camera.width;
    const [fx, fy] = camera.focal, [cx, cy] = camera.center;
    const c = Math.cos(camera.pitch), s = Math.sin(camera.pitch);
    // Unit pixel rays in the frame of the body the camera rides on: the camera
    // looks along x pitched down, with y to the left and z up.
    this.rays = new Float64Array(3 * this.numPixels);
    this.rayCos = new Float64Array(this.numPixels);
    for (let v = 0; v < camera.height; v++) {
      for (let u = 0; u < camera.width; u++) {
        const i = v * camera.width + u;
        const x = 1.0, y = -(u + 0.5 - cx) / fx, z = -(v + 0.5 - cy) / fy;
        const inv = 1.0 / Math.hypot(x, y, z);
        this.rayCos[i] = inv;
        this.rays[3 * i] = (c * x + s * z) * inv;
        this.rays[3 * i + 1] = y * inv;
        this.rays[3 * i + 2] = (-s * x + c * z) * inv;
      }
    }
    this.capsules = meta.capsules;
    // Of the last image: where the camera was, and each ray's direction and
    // the distance at which it met something.
    this.origin = new Float64Array(3);
    this.directions = new Float64Array(3 * this.numPixels);
    this.distance = new Float64Array(this.numPixels);
    this.seesRobot = meta.capsules !== null;
  }

  // The image (Float32Array, row-major from the top-left pixel) in the camera's
  // scale: depth along the optical axis, clipped to its range, in [-0.5, 0.5].
  render(sim, out) {
    const { camera, numPixels, rays, directions, distance } = this;
    const xpos = sim.data.xpos, xmat = sim.data.xmat;
    const b = camera.body;
    const R = xmat.subarray(9 * b, 9 * b + 9);
    const p = camera.pos;
    const ox = xpos[3 * b] + R[0] * p[0] + R[1] * p[1] + R[2] * p[2];
    const oy = xpos[3 * b + 1] + R[3] * p[0] + R[4] * p[1] + R[5] * p[2];
    const oz = xpos[3 * b + 2] + R[6] * p[0] + R[7] * p[1] + R[8] * p[2];
    this.origin[0] = ox; this.origin[1] = oy; this.origin[2] = oz;
    for (let i = 0; i < numPixels; i++) {
      const x = rays[3 * i], y = rays[3 * i + 1], z = rays[3 * i + 2];
      const dx = R[0] * x + R[1] * y + R[2] * z;
      const dy = R[3] * x + R[4] * y + R[5] * z;
      const dz = R[6] * x + R[7] * y + R[8] * z;
      directions[3 * i] = dx; directions[3 * i + 1] = dy; directions[3 * i + 2] = dz;
      distance[i] = dz < -1e-6 ? Math.max(-oz / dz, 0.0) : NO_HIT;
    }
    for (const box of sim.boxes) this._castAtBox(ox, oy, oz, box);
    if (this.seesRobot) this._castAtCapsules(ox, oy, oz, xpos, xmat);
    const near = camera.near, far = camera.far, span = far - near;
    for (let i = 0; i < numPixels; i++) {
      const metres = Math.min(Math.max(distance[i] * this.rayCos[i], near), far);
      out[i] = (metres - near) / span - 0.5;
    }
    return out;
  }

  _castAtBox(ox, oy, oz, box) {
    const { numPixels, directions, distance } = this;
    const w = box[3], z = box[6];
    const cos = w * w - z * z, sin = 2.0 * w * z;
    const rx = ox - box[0], ry = oy - box[1], rz = oz - box[2];
    const lx = cos * rx + sin * ry, ly = -sin * rx + cos * ry, lz = rz;
    const hx = 0.5 * box[7], hy = 0.5 * box[8], hz = 0.5 * box[9];
    for (let i = 0; i < numPixels; i++) {
      const wx = directions[3 * i], wy = directions[3 * i + 1];
      let d = cos * wx + sin * wy;
      let inv = 1.0 / (Math.abs(d) < 1e-9 ? 1e-9 : d);
      let t1 = (-hx - lx) * inv, t2 = (hx - lx) * inv;
      let enter = Math.min(t1, t2), leave = Math.max(t1, t2);
      d = -sin * wx + cos * wy;
      inv = 1.0 / (Math.abs(d) < 1e-9 ? 1e-9 : d);
      t1 = (-hy - ly) * inv; t2 = (hy - ly) * inv;
      enter = Math.max(enter, Math.min(t1, t2)); leave = Math.min(leave, Math.max(t1, t2));
      d = directions[3 * i + 2];
      inv = 1.0 / (Math.abs(d) < 1e-9 ? 1e-9 : d);
      t1 = (-hz - lz) * inv; t2 = (hz - lz) * inv;
      enter = Math.max(enter, Math.min(t1, t2), 0.0); leave = Math.min(leave, Math.max(t1, t2));
      if (leave >= enter && enter < distance[i]) distance[i] = enter;
    }
  }

  _castAtCapsules(ox, oy, oz, xpos, xmat) {
    const { numPixels, directions, distance, capsules } = this;
    for (let c = 0; c < capsules.bodies.length; c++) {
      const b = capsules.bodies[c];
      const R = xmat.subarray(9 * b, 9 * b + 9);
      const s = capsules.start[c], e = capsules.end[c], radius = capsules.radius[c];
      const sx = xpos[3 * b] + R[0] * s[0] + R[1] * s[1] + R[2] * s[2];
      const sy = xpos[3 * b + 1] + R[3] * s[0] + R[4] * s[1] + R[5] * s[2];
      const sz = xpos[3 * b + 2] + R[6] * s[0] + R[7] * s[1] + R[8] * s[2];
      const ax = xpos[3 * b] + R[0] * e[0] + R[1] * e[1] + R[2] * e[2] - sx;
      const ay = xpos[3 * b + 1] + R[3] * e[0] + R[4] * e[1] + R[5] * e[2] - sy;
      const az = xpos[3 * b + 2] + R[6] * e[0] + R[7] * e[1] + R[8] * e[2] - sz;
      const rx = ox - sx, ry = oy - sy, rz = oz - sz;
      const radiusSq = radius * radius;
      const axisSq = ax * ax + ay * ay + az * az;
      const axisOrigin = ax * rx + ay * ry + az * rz;
      const originSq = rx * rx + ry * ry + rz * rz;
      // A sphere around the whole capsule: most rays miss it.
      const mx = rx - 0.5 * ax, my = ry - 0.5 * ay, mz = rz - 0.5 * az;
      const reach = 0.5 * Math.sqrt(axisSq) + radius;
      const boundC = mx * mx + my * my + mz * mz - reach * reach;
      for (let i = 0; i < numPixels; i++) {
        const dx = directions[3 * i], dy = directions[3 * i + 1], dz = directions[3 * i + 2];
        const boundB = mx * dx + my * dy + mz * dz;
        if (boundC > 0.0 && (boundB > 0.0 || boundB * boundB < boundC)) continue;
        const axisDir = ax * dx + ay * dy + az * dz;
        const originDir = rx * dx + ry * dy + rz * dz;
        let nearest = NO_HIT;
        // The cylinder between the two ends.
        const a = axisSq - axisDir * axisDir;
        const bb = axisSq * originDir - axisOrigin * axisDir;
        const cc = axisSq * originSq - axisOrigin * axisOrigin - radiusSq * axisSq;
        let h = bb * bb - a * cc;
        if (h >= 0.0 && a > 1e-6 * axisSq) {
          const t = (-bb - Math.sqrt(h)) / Math.max(a, 1e-12);
          const along = axisOrigin + t * axisDir;
          if (t > 0.0 && along > 0.0 && along < axisSq) nearest = t;
        }
        // The spheres that close it; a ray that starts inside one meets it at once.
        h = originDir * originDir - (originSq - radiusSq);
        if (h >= 0.0) {
          const root = Math.sqrt(h);
          if (root >= originDir) nearest = Math.min(nearest, Math.max(-originDir - root, 0.0));
        }
        const endDir = originDir - axisDir;
        h = endDir * endDir - (originSq - 2.0 * axisOrigin + axisSq - radiusSq);
        if (h >= 0.0) {
          const root = Math.sqrt(h);
          if (root >= endDir) nearest = Math.min(nearest, Math.max(-endDir - root, 0.0));
        }
        if (nearest < distance[i]) distance[i] = nearest;
      }
    }
  }
}
