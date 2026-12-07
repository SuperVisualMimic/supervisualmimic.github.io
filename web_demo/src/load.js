// What the page downloads: every file is asked for at once, the large ones by
// the page's head before this module is even fetched, and the files that are
// gzip are unzipped here, so that the page loads the same from any static host.

async function unzipped(bytes) {
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) return bytes;  // not gzip, or the host unzipped it
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

export class Downloads {
  // onProgress(bytes received, bytes expected) over all files asked for so far.
  constructor(onProgress = null) {
    this.onProgress = onProgress;
    this.files = [];
  }

  get received() {
    return this.files.reduce((sum, file) => sum + file.received, 0);
  }

  // Whether every file asked for so far has come in full.
  get finished() {
    return this.files.every((file) => file.done);
  }

  // The file's bytes, unzipped.
  async bytes(url) {
    const file = { received: 0, total: 0, done: false };
    this.files.push(file);
    const early = window.early?.[url];
    if (early) delete window.early[url];
    const response = await (early ?? fetch(url));
    if (!response.ok) throw new Error(`${url}: ${response.status}`);
    file.total = Number(response.headers.get('Content-Length')) || 0;
    const reader = response.body.getReader();
    const chunks = [];
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      file.received += value.length;
      this._report();
    }
    file.total = file.received;
    file.done = true;
    this._report();
    const bytes = new Uint8Array(file.received);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.length;
    }
    return unzipped(bytes);
  }

  async json(url) {
    return JSON.parse(new TextDecoder().decode(await this.bytes(url)));
  }

  _report() {
    if (!this.onProgress) return;
    const expected = this.files.reduce((sum, file) => sum + Math.max(file.total, file.received), 0);
    this.onProgress(this.received, expected);
  }
}
