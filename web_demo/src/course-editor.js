import { appendPlacement, CLIMB_HEIGHT, compileCourse } from './course-builder.js';
import { RUN, WALK } from './commander.js';
import { motionMedia } from './motion-media.js';

const $ = id => document.getElementById(id);
const snap = value => Math.round(value * 10) / 10;
const MAP_LIMIT = 200;
const limit = value => Math.max(-MAP_LIMIT, Math.min(MAP_LIMIT, snap(value)));

export function setupCourseEditor(library, meta, layout, onRun, onClose) {
  const dialog = $('builder'), canvas = $('course-map'), ctx = canvas.getContext('2d');
  $('travel-gait').value = layout.travelGait === WALK ? 'walk' : 'run';
  $('travel-gait').onchange = () => {
    layout.travelGait = $('travel-gait').value === 'walk' ? WALK : RUN;
    update();
  };
  layout.obstacles = layout.obstacles.filter(o => library.has(o.kind));
  let selected = 'start', tool = '', drag = null, course, scale = 36, center = [6, 0];
  let committed = false;
  let choice = library.has('climb') ? 'climb' : library.keys().next().value;
  let heightCm = CLIMB_HEIGHT.initial;
  const video = $('motion-preview'), motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
  let playPreview = !motionPreference.matches;
  for (const id of ['new-height', 'item-height']) {
    Object.assign($(id), { min: CLIMB_HEIGHT.min, max: CLIMB_HEIGHT.max, step: 1 });
  }
  $('new-height').value = heightCm;
  function refreshPreview() {
    const label = library.get(choice).label;
    if (video.dataset.kind !== choice) {
      video.dataset.kind = choice;
      const media = motionMedia(choice);
      video.poster = media.poster;
      video.src = media.preview;
      video.setAttribute('aria-label', 'G1 performing ' + label);
      $('preview-name').textContent = label;
      $('preview-caption').textContent = choice === 'climb' ? 'Policy rollout · 76 cm box' : 'Policy rollout';
    }
    if (dialog.open && playPreview) video.play().catch(showPlaybackState);
    else video.pause();
  }
  function showPlaybackState() {
    const action = video.paused ? 'Play' : 'Pause';
    $('preview-toggle').textContent = action;
    $('preview-toggle').setAttribute('aria-label', action + ' preview');
  }
  video.onplay = video.onpause = video.onemptied = showPlaybackState;
  $('preview-toggle').onclick = () => { playPreview = video.paused; refreshPreview(); };
  motionPreference.onchange = () => { playPreview = !motionPreference.matches; if (dialog.open) refreshPreview(); };
  const obstacle = () => layout.obstacles[selected];
  const position = () => obstacle() ? [obstacle().x, obstacle().y] : layout[selected];
  const markers = () => [['start', layout.start], ...layout.obstacles.map((o, i) => [i, [o.x, o.y]]), ['finish', layout.finish]];
  const screen = ([x, y]) => [canvas.clientWidth / 2 + (x-center[0])*scale, canvas.clientHeight / 2 - (y-center[1])*scale];
  function world(event) {
    const r = canvas.getBoundingClientRect();
    return [center[0] + (event.clientX-r.left-r.width/2)/scale, center[1] - (event.clientY-r.top-r.height/2)/scale];
  }
  function move(p) {
    const [x, y] = p.map(limit);
    if (obstacle()) Object.assign(obstacle(), {x, y});
    else layout[selected] = [x, y];
  }

  function fit() {
    if (!dialog.open) return;
    const positions = markers().map(([, p]) => p);
    const xs = positions.map(p => p[0]), ys = positions.map(p => p[1]);
    const x = [Math.min(...xs), Math.max(...xs)], y = [Math.min(...ys), Math.max(...ys)];
    center = [(x[0]+x[1])/2, (y[0]+y[1])/2];
    scale = Math.max(2, Math.min(84, canvas.clientWidth/(x[1]-x[0]+5), canvas.clientHeight/(y[1]-y[0]+5)));
    draw();
  }

  function draw() {
    if (!dialog.open || !course) return;
    const width = canvas.clientWidth, height = canvas.clientHeight, ratio = devicePixelRatio || 1;
    if (canvas.width !== Math.round(width*ratio) || canvas.height !== Math.round(height*ratio)) {
      canvas.width = Math.round(width*ratio);
      canvas.height = Math.round(height*ratio);
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    const style = getComputedStyle(dialog), color = key => style.getPropertyValue(key).trim();
    ctx.fillStyle = color('--bg');
    ctx.fillRect(0, 0, width, height);
    const [ox, oy] = screen([0, 0]), grid = scale * (scale < 12 ? 5 : 1);
    ctx.beginPath();
    for (let x = ox % grid; x < width; x += grid) { ctx.moveTo(x, 0); ctx.lineTo(x, height); }
    for (let y = oy % grid; y < height; y += grid) { ctx.moveTo(0, y); ctx.lineTo(width, y); }
    ctx.strokeStyle = color('--line');
    ctx.lineWidth = 1;
    ctx.stroke();

    for (const box of course.boxes) {
      ctx.save();
      ctx.translate(...screen(box));
      ctx.rotate(-2 * Math.atan2(box[6], box[3]));
      const w = box[7]*scale, h = box[8]*scale;
      ctx.fillStyle = 'rgba(85, 175, 217, .35)';
      ctx.fillRect(-w/2, -h/2, w, h);
      ctx.strokeStyle = '#61b5d6';
      ctx.strokeRect(-w/2, -h/2, w, h);
      ctx.restore();
    }
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 4]);
    course.legs.forEach(({first, last}, i) => {
      ctx.beginPath();
      for (let k = first; k <= last; k++) {
        const p = screen(course.path[k]);
        if (k === first) ctx.moveTo(...p);
        else ctx.lineTo(...p);
      }
      ctx.strokeStyle = color(course.issues.some(issue => issue.leg === i) ? '--warn' : '--accent');
      ctx.stroke();
    });
    ctx.setLineDash([]);
    for (const [key, p] of markers()) {
      const [x, y] = screen(p), o = layout.obstacles[key];
      if (o) {
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(-o.yaw);
        ctx.strokeStyle = color('--ink');
        ctx.beginPath();
        ctx.moveTo(10, 0); ctx.lineTo(25, 0); ctx.lineTo(20, -4); ctx.moveTo(25, 0); ctx.lineTo(20, 4);
        ctx.stroke();
        ctx.restore();
      }
      if (key === 'finish') {
        ctx.strokeStyle = color('--accent');
        ctx.beginPath();
        ctx.arc(x, y, course.finishRadius*scale, 0, 2*Math.PI);
        ctx.stroke();
      }
      ctx.beginPath();
      ctx.arc(x, y, 10, 0, 2*Math.PI);
      ctx.fillStyle = color(key === selected ? '--accent' : '--bg');
      ctx.fill();
      ctx.strokeStyle = color('--accent');
      ctx.stroke();
      ctx.fillStyle = color(key === selected ? '--accent-ink' : '--ink');
      ctx.textAlign = 'center';
      ctx.font = '600 12px system-ui';
      ctx.fillText(o ? String(key + 1) : key === 'start' ? 'S' : 'F', x, y + 4);
    }
    const unit = scale < 15 ? 5 : 1;
    $('map-scale').textContent = unit + ' m';
    $('map-scale').style.width = unit * scale + 'px';
  }

  function update(notice = '') {
    course = compileCourse(layout, library, meta);
    const o = obstacle(), p = position();
    $('item-x').value = snap(p[0]); $('item-y').value = snap(p[1]);
    $('angle-field').hidden = $('item-actions').hidden = !o;
    $('item-height-field').hidden = o?.kind !== 'climb';
    if (o?.kind === 'climb') $('item-height').value = o.heightCm ?? CLIMB_HEIGHT.initial;
    if (o) $('item-angle').value = Math.round(o.yaw * 180 / Math.PI);
    $('earlier').disabled = selected === 0;
    $('later').disabled = selected === layout.obstacles.length - 1;
    $('course-order').replaceChildren(...markers().map(([key]) => {
      const button = document.createElement('button');
      button.textContent = key === 'start' ? 'Start' : key === 'finish' ? 'Finish' : (key+1) + ' · ' + course.obstacles[key].label;
      button.setAttribute('aria-pressed', key === selected);
      button.onclick = () => { selected = key; tool = ''; update(); $('course-order').querySelector('[aria-pressed="true"]').focus(); };
      return button;
    }));
    for (const button of $('palette').children) {
      button.setAttribute('aria-pressed', choice === button.dataset.kind);
    }
    const cost = library.get(choice).boxes.length, remaining = meta.boxes.mocap.length - course.boxes.length;
    $('append-obstacle').disabled = $('place-obstacle').disabled = cost > remaining;
    $('place-obstacle').setAttribute('aria-pressed', tool === choice);
    $('new-height-field').hidden = choice !== 'climb';
    $('new-height-value').value = heightCm + ' cm';
    $('new-height').setAttribute('aria-valuetext', heightCm + ' centimetres');
    canvas.classList.toggle('placing', !!tool);
    $('placement-tip').textContent = cost > remaining ? 'Uses ' + cost + ' terrain boxes. ' + remaining + ' available.' :
      tool ? 'Click the map to place it, or press Enter on the map.' :
      notice || 'Add to course leaves room for the approach and landing. Drag markers to move them; Delete removes the selected obstacle.';
    const count = layout.obstacles.length;
    $('course-summary').textContent = count + (count === 1 ? ' obstacle' : ' obstacles') + ' · ' + course.boxes.length + ' / ' + meta.boxes.mocap.length + ' terrain boxes';
    $('course-issues').innerText = course.issues.map(i => i.message).join('\n');
    $('run-course').disabled = course.issues.length > 0;
    draw();
  }

  function add(kind, p = null) {
    const template = library.get(kind);
    if (!template || course.boxes.length + template.boxes.length > meta.boxes.mocap.length) return;
    const { item, finish } = appendPlacement(layout, library, kind);
    if (p) [item.x, item.y] = p.map(limit);
    else if ([item.x, item.y, ...finish].some(n => Math.abs(n) > MAP_LIMIT)) {
      update('The course reaches the edge of the map. Use Place on map to continue.');
      return;
    }
    if (kind === 'climb') item.heightCm = heightCm;
    const extended = !p && finish !== layout.finish;
    if (!p) layout.finish = finish;
    selected = layout.obstacles.push(item) - 1;
    tool = '';
    update(template.label + ' added.' + (extended ? ' Finish moved beyond its landing.' : ''));
    if (!p) fit();
    if (!motionPreference.matches) {
      const ring = $('placement-ring'), [x, y] = screen([item.x, item.y]);
      Object.assign(ring.style, { left: x + 'px', top: y + 'px' });
      ring.animate([{ opacity: 1, transform: 'scale(1)' }, { opacity: 0, transform: 'scale(2.6)' }],
        { duration: 480, easing: 'ease-out' });
    }
  }
  for (const [kind, template] of library) {
    const button = document.createElement('button');
    button.textContent = template.label;
    button.dataset.kind = kind;
    button.draggable = true;
    button.onclick = () => { choice = kind; tool = ''; refreshPreview(); update(); };
    button.ondragstart = e => { button.click(); e.dataTransfer.setData('text/plain', kind); };
    $('palette').append(button);
  }
  $('append-obstacle').onclick = () => add(choice);
  $('place-obstacle').onclick = () => { tool = tool ? '' : choice; update(); if (tool) canvas.focus(); };
  $('new-height').oninput = () => { heightCm = $('new-height').valueAsNumber; update(); };
  $('item-height').onchange = () => {
    const value = $('item-height').valueAsNumber;
    if (obstacle()?.kind === 'climb' && Number.isFinite(value)) {
      obstacle().heightCm = Math.max(CLIMB_HEIGHT.min, Math.min(CLIMB_HEIGHT.max, Math.round(value)));
    }
    update();
  };
  canvas.tabIndex = 0;
  canvas.ondragover = e => e.preventDefault();
  canvas.ondrop = e => { e.preventDefault(); add(e.dataTransfer.getData('text/plain'), world(e)); };
  canvas.onkeydown = e => {
    if (tool && e.key === 'Enter') { e.preventDefault(); add(tool, center); }
  };
  canvas.onpointerdown = e => {
    if (drag || e.button !== 0) return;
    const p = world(e);
    if (tool) { add(tool, p); return; }
    const hits = markers().map(([id, xy]) => ({id, d: Math.hypot(xy[0]-p[0], xy[1]-p[1])*scale}));
    const hit = hits.sort((a,b) => a.d-b.d)[0];
    const pan = hit.d > 17;
    if (!pan) selected = hit.id;
    drag = { pan, id: e.pointerId, x: e.clientX, y: e.clientY, origin: pan ? [...center] : position() };
    canvas.setPointerCapture(e.pointerId);
    update();
  };
  canvas.onpointermove = e => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = (e.clientX-drag.x)/scale, dy = (drag.y-e.clientY)/scale;
    if (drag.pan) { center = [drag.origin[0]-dx, drag.origin[1]-dy]; draw(); }
    else { move([drag.origin[0]+dx, drag.origin[1]+dy]); update(); }
  };
  canvas.onlostpointercapture = () => { drag = null; };
  new ResizeObserver(fit).observe(canvas);
  $('fit-map').onclick = fit;
  for (const [id, factor] of [['zoom-in', 1.35], ['zoom-out', 1/1.35]]) {
    $(id).onclick = () => { scale = Math.max(2, Math.min(140, scale*factor)); draw(); };
  }
  for (const [i, id] of ['item-x', 'item-y', 'item-angle'].entries()) {
    $(id).onchange = () => {
      const val = $(id).valueAsNumber;
      if (Number.isFinite(val)) {
        if (i === 2) obstacle().yaw = (val % 360) * Math.PI / 180;
        else { const p = [...position()]; p[i] = val; move(p); }
      }
      update();
    };
  }
  for (const [id, delta] of [['earlier', -1], ['later', 1]]) {
    $(id).onclick = () => {
      const [o] = layout.obstacles.splice(selected, 1);
      selected += delta;
      layout.obstacles.splice(selected, 0, o);
      update();
    };
  }
  // Take the selected obstacle out. From the button the finish is selected
  // next; from the keyboard the obstacle that takes its place is, so that a
  // run of them can be cleared with one key.
  function remove(thenNext = false) {
    if (!obstacle()) return;
    const label = course.obstacles[selected].label;
    layout.obstacles.splice(selected, 1);
    const left = layout.obstacles.length;
    selected = thenNext && left ? Math.min(selected, left - 1) : 'finish';
    update(label + ' removed.');
  }
  $('remove-item').onclick = () => remove();
  // Delete removes the selected obstacle (a Mac's delete key is Backspace).
  // In a field the key edits the number, as it always does.
  window.addEventListener('keydown', e => {
    if (!dialog.open || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
    if ((e.key !== 'Delete' && e.key !== 'Backspace') || e.target.closest?.('input, select, textarea') || !obstacle()) return;
    e.preventDefault();
    const fromOrder = $('course-order').contains(document.activeElement);
    remove(true);
    // The list of the course's items is drawn afresh: put the focus back in it.
    if (fromOrder) $('course-order').querySelector('[aria-pressed="true"]')?.focus();
  });
  function closeEditor() { video.pause(); dialog.close(); }
  $('close-builder').onclick = closeEditor;
  $('run-course').onclick = () => {
    if (course.issues.length) return;
    committed = true;
    closeEditor();
    onRun(course);
  };
  dialog.onclose = () => { video.pause(); if (!committed) onClose(); };
  return () => {
    committed = false; tool = ''; dialog.showModal(); refreshPreview(); showPlaybackState(); update(); fit();
  };
}
