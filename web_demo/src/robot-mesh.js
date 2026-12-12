import * as THREE from '../vendor/three/three.module.js';

// The robot: each mesh rides on its body. The file is 16-bit words, their low
// bytes first and then their high bytes. Per mesh: its vertices on a 16-bit
// grid over its bounding box, each as the step from the vertex before with
// the sign in the lowest bit; then its triangles, each corner as 0 for the
// next vertex not yet used or as how far back from it (tools/build_assets.py).
export function* decodeRobot(meta, bytes) {
  const count = bytes.length >> 1;
  let at = 0;
  const word = () => bytes[at] | (bytes[count + at++] << 8);
  for (const part of meta.robot_mesh) {
    const positions = new Float32Array(3 * part.vertices);
    const scale = part.low.map((low, axis) => (part.high[axis] - low) / 65535);
    const grid = [0, 0, 0];
    for (let v = 0; v < part.vertices; v++) {
      for (let axis = 0; axis < 3; axis++) {
        const step = word();
        grid[axis] = (grid[axis] + ((step >>> 1) ^ -(step & 1))) & 0xffff;
        positions[3 * v + axis] = part.low[axis] + scale[axis] * grid[axis];
      }
    }
    const indices = new Uint16Array(3 * part.faces);
    let unused = 0;
    for (let i = 0; i < indices.length; i++) {
      const back = word();
      indices[i] = back === 0 ? unused++ : unused - back;
    }
    yield { body: part.body, color: part.color, positions, indices };
  }
}

// The simulator supplies full-resolution typed arrays. The camera replay
// carries a lighter copy of the same surfaces with the same body indices.
export function addRobot(scene, surfaces) {
  const parts = [];
  for (const { body, color, positions, indices } of surfaces) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(
      positions instanceof Float32Array ? positions : new Float32Array(positions), 3));
    geometry.setIndex(new THREE.BufferAttribute(
      indices instanceof Uint16Array ? indices : new Uint16Array(indices), 1));
    geometry.computeVertexNormals();
    const [r, g, b] = color;
    // The robot's shell is painted metal, its joints and soles dark rubber.
    const bright = 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4;
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
      color: new THREE.Color().setRGB(r, g, b, THREE.SRGBColorSpace),
      roughness: bright ? 0.38 : 0.62, metalness: bright ? 0.45 : 0.15,
    }));
    mesh.receiveShadow = true;
    mesh.castShadow = true;
    mesh.matrixAutoUpdate = false;
    scene.add(mesh);
    parts.push({ body, mesh });
  }

  return function poseRobot(pos, mat) {
    for (const { body, mesh } of parts) {
      const p = 3 * body, r = 9 * body;
      mesh.matrix.set(
        mat[r], mat[r + 1], mat[r + 2], pos[p],
        mat[r + 3], mat[r + 4], mat[r + 5], pos[p + 1],
        mat[r + 6], mat[r + 7], mat[r + 8], pos[p + 2],
        0, 0, 0, 1);
      mesh.matrixWorldNeedsUpdate = true;
    }
  };
}
