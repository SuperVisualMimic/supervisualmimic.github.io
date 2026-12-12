// Replay the paper's recorded joint angles with the site's MuJoCo build.
// render.py maps these body frames to the visual meshes in the archive.
import { gunzipSync } from 'node:zlib';
import { readFileSync } from 'node:fs';
import { Sim } from '../../web_demo/src/sim.js';

const read = (file) => readFileSync(new URL('../../web_demo/' + file, import.meta.url));
const meta = JSON.parse(read('assets/meta.json'));
const sim = await Sim.load(
  gunzipSync(read('assets/model.mjb.gz')),
  meta,
  gunzipSync(read('vendor/mujoco/mujoco.wasm.gz')),
);

const data = JSON.parse(readFileSync(0, 'utf8'));
if (data.joints.join(',') !== meta.joint_names.join(',')) throw Error('Mismatched G1 joint order');
const rest = new Float64Array(sim.model.nv);
function pose(qpos) {
  sim.setState(qpos, rest);
  const { xmat, xpos } = sim.data;
  return meta.robot_mesh.map(({ body }) =>
    [0, 1, 2].map((row) => {
      const i = 9 * body + 3 * row;
      return [xmat[i], xmat[i + 1], xmat[i + 2], xpos[3 * body + row]];
    }),
  );
}
process.stdout.write(
  JSON.stringify({
    sim: data.sim.map(pose),
    check: [data.reference, data.fit, ...data.imagine].map(pose),
  }),
);
