// Frame sequences stored as sheets of frames and painted to a canvas. The sheet
// in view and the next few in the direction of travel are decoded; further
// ones can be fetched ahead without decoding them. A sheet that fails to load
// is tried again up to `retries` times before `onError` hears of it.
export function createSheets(
  canvas,
  { base = 'media/', ahead = 1, warm = 0, retries = 0, onReady, onError } = {},
) {
  const ctx = canvas.getContext('2d', { alpha: false });
  const cache = new Map();
  const fetched = new Map();
  const failures = new Map();
  let wanted = [];
  let spec = null;

  const sheetOf = (frame) => Math.floor(frame / spec.framesPerSheet);
  const inRange = (index) => index >= 0 && index < spec.sheets.length;

  function request(index) {
    let image = fetched.get(index);
    fetched.delete(index);
    // A fetch that already failed is started again.
    if (!image || (image.complete && !image.naturalWidth)) {
      image = new Image();
      image.src = base + spec.sheets[index];
    }
    return image;
  }
  function fetchAhead(first, last) {
    if (!spec) return;
    for (let index = Math.max(0, first); index <= last && index < spec.sheets.length; index++) {
      if (cache.has(index) || fetched.has(index)) continue;
      const image = new Image();
      image.src = base + spec.sheets[index];
      fetched.set(index, image);
    }
  }
  function load(index) {
    if (!spec || !inRange(index) || cache.has(index)) return;
    const image = request(index);
    const entry = { image, ready: false };
    cache.set(index, entry);
    image
      .decode()
      .then(() => {
        if (cache.get(index) !== entry) return;
        entry.ready = true;
        failures.delete(index);
        onReady?.(index);
      })
      .catch(() => {
        if (cache.get(index) !== entry) return;
        cache.delete(index);
        const count = (failures.get(index) ?? 0) + 1;
        failures.set(index, count);
        if (count > retries) {
          // Out of tries: report it, and let a later visit to this sheet start over.
          failures.delete(index);
          return onError?.(index);
        }
        const current = spec;
        setTimeout(() => spec === current && wanted.includes(index) && load(index), 500 * count);
      });
  }
  // Paints the frame if its sheet is decoded, and reports whether it did. With
  // `request` off nothing is loaded: a fast scrub passes sheets it will not show.
  function draw(frame, direction = 1, request = true) {
    const index = sheetOf(frame);
    if (request) {
      const keep = [index];
      for (let k = 1; k <= ahead; k++) keep.push(index + direction * k);
      for (const key of cache.keys()) if (!keep.includes(key)) cache.delete(key);
      wanted = keep;
      for (const key of keep) if (!failures.has(key)) load(key);
      if (warm) {
        const first = direction > 0 ? index + ahead + 1 : index - ahead - warm;
        const last = direction > 0 ? index + ahead + warm : index - ahead - 1;
        for (const key of fetched.keys())
          if (key < Math.min(first, index) - 16 || key > Math.max(last, index) + 16) fetched.delete(key);
        fetchAhead(first, last);
      }
    }
    const entry = cache.get(index);
    if (!entry?.ready) return false;
    const local = frame % spec.framesPerSheet;
    ctx.drawImage(
      entry.image,
      (local % spec.columns) * spec.width,
      Math.floor(local / spec.columns) * spec.height,
      spec.width,
      spec.height,
      0,
      0,
      spec.width,
      spec.height,
    );
    return true;
  }
  function clear() {
    cache.clear();
    fetched.clear();
    failures.clear();
    wanted = [];
  }
  return {
    supported: Boolean(ctx),
    use(next) {
      clear();
      spec = next;
      if (spec) {
        canvas.width = spec.width;
        canvas.height = spec.height;
      }
    },
    load: (frame) => spec && load(sheetOf(frame)),
    ready: (frame) => Boolean(spec && cache.get(sheetOf(frame))?.ready),
    fetchAhead: (firstFrame, lastFrame) => spec && fetchAhead(sheetOf(firstFrame), sheetOf(lastFrame)),
    draw,
    clear,
  };
}
