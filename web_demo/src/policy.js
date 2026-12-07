// The exported network, (history, depth, command) -> action, on the CPU.
import * as ort from '../vendor/ort/ort.wasm.min.mjs';

ort.env.wasm.wasmPaths = new URL('../vendor/ort/', import.meta.url).href;
ort.env.wasm.numThreads = 1;

// The name by which the graph asks for its weight matrices (tools/build_assets.py).
const WEIGHTS = 'policy.weights';

// The weight matrices as the graph reads them, one run of float32, from their
// half-precision copy: the low bytes of all the halves, then their high bytes.
function weightsOf(planes) {
  const float = new Float32Array(65536);
  for (let half = 0; half < 65536; half++) {
    const exponent = (half >> 10) & 31, fraction = half & 1023;
    const size = exponent === 0 ? fraction * 2 ** -24
      : exponent === 31 ? (fraction ? NaN : Infinity) : (1 + fraction / 1024) * 2 ** (exponent - 15);
    float[half] = half >> 15 ? -size : size;
  }
  const count = planes.length / 2;
  const weights = new Float32Array(count);
  for (let i = 0; i < count; i++) weights[i] = float[planes[i] | (planes[count + i] << 8)];
  return new Uint8Array(weights.buffer);
}

export class Policy {
  // graph: the network without its weight matrices; halves: those matrices in
  // half precision; wasm: the runtime's binary, which it would otherwise fetch.
  static async load({ graph, halves, wasm }, meta) {
    ort.env.wasm.wasmBinary = wasm;
    const session = await ort.InferenceSession.create(graph, {
      executionProviders: ['wasm'],
      externalData: [{ path: WEIGHTS, data: weightsOf(halves) }],
    });
    return new Policy(session, meta);
  }

  constructor(session, meta) {
    this.session = session;
    this.frames = meta.history_length;
    this.obsDim = meta.obs_dim;
    this.numCommands = meta.commands.length;
    this.command = new Float32Array(this.numCommands);
  }

  // history: Float32Array(frames * obsDim), oldest frame first.
  async act(history, depth, command) {
    this.command.fill(0);
    this.command[command] = 1;
    const feeds = {
      history: new ort.Tensor('float32', history, [1, this.frames, this.obsDim]),
      depth: new ort.Tensor('float32', depth, [1, depth.length]),
      command: new ort.Tensor('float32', this.command, [1, this.numCommands]),
    };
    const result = await this.session.run(feeds);
    return result.action.data;
  }
}
