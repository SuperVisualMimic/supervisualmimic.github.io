// The exported network, (history, depth, command) -> action, on the CPU.
import * as ort from '../vendor/ort/ort.wasm.min.mjs';

ort.env.wasm.wasmPaths = new URL('../vendor/ort/', import.meta.url).href;
ort.env.wasm.numThreads = 1;

export class Policy {
  static async load({ graph, wasm }, meta) {
    ort.env.wasm.wasmBinary = wasm;
    const session = await ort.InferenceSession.create(graph, { executionProviders: ['wasm'] });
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
