const byId = (id) => document.getElementById(id);
// Series colours for the dark chart tile, in a fixed order: SuperVisualMimic first. Neighbours were
// checked for separation under colour-vision deficiency, so reorder only with that check.
const colors = ['#e76624', '#338ced', '#00a888', '#9887ef', '#d28e05', '#e24d8b', '#0aac23'];
// Chart furniture. These match the tile and text colours in site.css.
const tone = { surface: '#161617', fg: '#f5f5f7', note: '#86868b', axis: '#6e6e73', grid: '#2c2c2e' };
const motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
const number = new Intl.NumberFormat('en', { maximumFractionDigits: 3 });
const fmt = (value) => number.format(value);

function svgNode(tag, attributes, parent, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, String(value));
  if (text !== undefined) node.textContent = text;
  parent.append(node);
  return node;
}

function scale(axis, start, end) {
  const project = axis.scale === 'log' ? Math.log : (value) => value;
  const lo = project(axis.domain[0]),
    hi = project(axis.domain[1]);
  return (value) => start + ((end - start) * (project(value) - lo)) / (hi - lo);
}

function tickLabel(axis, value) {
  return axis.labels?.[axis.ticks.indexOf(value)] ?? fmt(value);
}

function renderChart(panel, area, id, story) {
  const width = Math.max(245, Math.round(area.clientWidth));
  const height = width < 500 ? 258 : 310;
  const left = width < 500 ? 38 : 48,
    right = width - 13,
    top = story ? 57 : 30;
  const rotateLabels =
    !!panel.x.labels && width < 510 && panel.x.labels.some((label) => label.length > 5);
  const bottom = height - (rotateLabels ? 70 : 48);
  const px = scale(panel.x, left, right),
    py = scale(panel.y, bottom, top);
  area.replaceChildren();
  const svg = svgNode(
    'svg',
    { viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-labelledby': id + '-title' },
    area,
  );
  svgNode(
    'title',
    { id: id + '-title' },
    svg,
    `${panel.title}. ${panel.y.label} by ${panel.x.label}. Plotted values are available in the table below.`,
  );
  svgNode('text', { x: left, y: 15, class: 'chart-axis' }, svg, panel.y.label);
  for (const tick of panel.y.ticks) {
    const y = py(tick);
    svgNode(
      'line',
      {
        x1: left,
        x2: right,
        y1: y,
        y2: y,
        stroke: tone.grid,
        'stroke-dasharray': tick === 0 ? 'none' : '3 4',
      },
      svg,
    );
    svgNode(
      'text',
      { x: left - 7, y: y + 4, 'text-anchor': 'end', class: 'chart-tick' },
      svg,
      tickLabel(panel.y, tick),
    );
  }
  const xTicks = svgNode('g', {}, svg);
  let displayedMax = panel.x.domain[1],
    visibleHour = 0;
  let zoom = 1;
  const displayX = (x) => left + (x - left) * zoom;
  function setDomain(max) {
    displayedMax = max;
    zoom = (panel.x.domain[1] - panel.x.domain[0]) / (max - panel.x.domain[0]);
    const step = max <= 2.1 ? 0.5 : max <= 5 ? 1 : max <= 15 ? 2 : max <= 26 ? 5 : 10;
    const ticks = story?.zoom
      ? Array.from({ length: Math.floor(max / step) + 1 }, (_, i) => i * step)
      : panel.x.ticks;
    const signature = ticks.join(',');
    if (xTicks.dataset.ticks !== signature) {
      xTicks.replaceChildren();
      for (const tick of ticks) {
        const group = svgNode('g', {}, xTicks);
        svgNode('line', { x1: 0, x2: 0, y1: bottom, y2: bottom + 4, stroke: tone.axis }, group);
        svgNode(
          'text',
          {
            x: 0,
            y: bottom + 15,
            'text-anchor': rotateLabels ? 'end' : 'middle',
            class: 'chart-tick',
            transform: rotateLabels ? `rotate(-30 0 ${bottom + 15})` : '',
          },
          group,
          tickLabel(panel.x, tick),
        );
      }
      xTicks.dataset.ticks = signature;
    }
    ticks.forEach((tick, i) =>
      xTicks.children[i].setAttribute('transform', `translate(${displayX(px(tick))} 0)`),
    );
  }
  setDomain(displayedMax);
  svgNode('line', { x1: left, x2: right, y1: bottom, y2: bottom, stroke: tone.axis }, svg);
  svgNode(
    'text',
    { x: (left + right) / 2, y: height - 4, 'text-anchor': 'middle', class: 'chart-axis' },
    svg,
    panel.x.label,
  );

  const defs = svgNode('defs', {}, svg);
  const clip = svgNode('clipPath', { id }, defs);
  svgNode('rect', { x: left, y: top, width: right - left, height: bottom - top }, clip);
  const clipped = svgNode('g', { 'clip-path': `url(#${id})` }, svg);
  const marks = svgNode('g', {}, clipped);
  const annotations = svgNode('g', { class: 'chart-annotations', 'pointer-events': 'none' }, svg);
  let teacherLine, teacherCap, cursor;
  if (panel.vline) {
    // An event on the x axis, such as the moment a command changes.
    const x = px(panel.vline.x);
    svgNode('line', { x1: x, x2: x, y1: top, y2: bottom, stroke: tone.axis }, annotations);
    svgNode('text', { x: x + 6, y: top + 11, class: 'phase-label' }, annotations, panel.vline.label);
  }
  if (story?.teacherLabel) {
    teacherLine = svgNode(
      'line',
      { x1: left, y1: 41, y2: 41, stroke: tone.note, 'stroke-dasharray': '4 3' },
      annotations,
    );
    teacherCap = svgNode('path', { stroke: tone.note }, annotations);
    svgNode('text', { x: left, y: 34, class: 'phase-label' }, annotations, story.teacherLabel);
  }
  if (story) {
    cursor = svgNode(
      'line',
      { y1: top, y2: bottom, stroke: tone.fg, 'stroke-dasharray': '2 4', opacity: 0.38 },
      annotations,
    );
  }
  // Open circles on the curves: each seed's first perfect score, or where a mean first reaches a target.
  const hits = [
    ...(panel.firstPerfect || []).map(({ seed, hours }) => ({
      hours,
      score: 40,
      series: panel.series[0].name,
      title: `Seed ${seed} first scored 40/40 at ${hours} GPU-hours`,
    })),
    ...(panel.marks || []),
  ];
  const firstHits = hits.map(({ hours, score, series, title }) => {
    const color = colors[panel.series.findIndex((s) => s.name === series)];
    const dot = svgNode(
      'circle',
      { r: 3.2, cy: py(score), fill: tone.surface, stroke: color, 'stroke-width': 1.6 },
      annotations,
    );
    svgNode('title', {}, dot, title);
    return { dot, hours };
  });
  const tip = document.createElement('div');
  tip.className = 'chart-tip';
  tip.hidden = true;
  area.append(tip);
  const samples = [];
  const barGroups = [];
  const lines = [];
  const seriesShown = [];
  const scalePoints = (points, index) => points.map((p) => [px(p[0]), py(p[index])]);
  const coordinates = (pts) => pts.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(' ');

  if (panel.type === 'line') {
    for (const [i, series] of panel.series.entries()) {
      // A muted series is context, such as a command's nominal value, and takes no series colour.
      const color = series.muted ? tone.note : colors[i % colors.length],
        points = scalePoints(series.points, 1);
      const clipId = id + '-series-' + i;
      const clip = svgNode('clipPath', { id: clipId }, defs);
      const mask = svgNode('rect', { x: left - 4, y: top, width: 0, height: bottom - top }, clip);
      const trace = svgNode('g', { 'clip-path': `url(#${clipId})` }, marks);
      const intervals = series.points.filter((p) => p.length >= 4);
      if (intervals.length) {
        const envelope = scalePoints(intervals, 2).concat(scalePoints(intervals, 3).reverse());
        svgNode('polygon', { points: coordinates(envelope), fill: color, opacity: 0.18 }, trace);
      }
      svgNode(
        'polyline',
        {
          points: coordinates(points),
          fill: 'none',
          stroke: color,
          'stroke-width': series.muted ? 1.4 : i === 0 ? 2.9 : 2.15,
          'stroke-linejoin': 'round',
          'vector-effect': 'non-scaling-stroke',
          'stroke-linecap': 'round',
          'stroke-dasharray': series.dashed ? '6 4' : 'none',
        },
        trace,
      );
      if (points.length <= 8) {
        for (const [x, y] of points)
          svgNode('circle', { cx: x, cy: y, r: 2.7, fill: color }, trace);
      }
      const dot = svgNode(
        'circle',
        { r: 3.4, fill: color, stroke: tone.surface, 'stroke-width': 1.1, visibility: 'hidden' },
        clipped,
      );
      const shortName = story?.endLabels?.[series.name];
      const endLabel = shortName
        ? svgNode('text', { fill: color, class: 'end-label' }, annotations, shortName)
        : null;
      lines.push({ dot, points, mask, trace, endLabel });
      points.forEach(([x, y], j) =>
        samples.push({ x, y, data: series.points[j], series: series.name, index: i }),
      );
    }
  } else {
    const stacked = panel.type === 'stack',
      total = new Map();
    const slot = (right - left) / (panel.x.domain[1] - panel.x.domain[0]);
    const stride = Math.min(slot * 0.72, stacked ? 92 : 110) / (stacked ? 1 : panel.series.length);
    for (const [i, series] of panel.series.entries()) {
      for (const point of series.points) {
        const [x, y, low, high] = point;
        const base = stacked ? (total.get(x) ?? 0) : 0;
        const middle = px(x) + (stacked ? 0 : (i - (panel.series.length - 1) / 2) * stride);
        const topY = py(base + y);
        const group = svgNode('g', {}, marks);
        svgNode(
          'rect',
          {
            x: middle - stride * 0.46,
            y: topY,
            width: stride * 0.92,
            height: Math.max(0, py(base) - topY),
            fill: colors[i % colors.length],
          },
          group,
        );
        if (high !== undefined) {
          const a = py(high),
            b = py(low);
          svgNode(
            'path',
            {
              d: `M${middle},${a}V${b} M${middle - 3},${a}h6 M${middle - 3},${b}h6`,
              fill: 'none',
              stroke: tone.fg,
              'stroke-width': 1.3,
            },
            group,
          );
        }
        barGroups.push({ group, index: i, origin: py(base) });
        samples.push({
          x: middle,
          y: stacked ? (py(base) + topY) / 2 : topY,
          data: point,
          series: series.name,
          index: i,
        });
        total.set(x, base + y);
      }
    }
  }
  function showProgress(progress, hour, max = panel.x.domain[1]) {
    hideTip();
    if (story) {
      visibleHour = hour;
      if (displayedMax !== max) setDomain(max);
      marks.setAttribute(
        'transform',
        `translate(${left} 0) scale(${zoom} 1) translate(${-left} 0)`,
      );
      for (const hit of firstHits) {
        hit.dot.setAttribute('cx', displayX(px(hit.hours)));
        hit.dot.setAttribute('visibility', hour >= hit.hours ? 'visible' : 'hidden');
      }
      if (teacherLine) {
        const teacherEnd = Math.min(right, displayX(px(panel.phases[0].end)));
        teacherLine.setAttribute('x2', teacherEnd);
        teacherCap.setAttribute('d', panel.phases[0].end <= max ? `M${teacherEnd},38v6` : '');
      }
      const frontier = displayX(px(hour));
      cursor.setAttribute('x1', frontier);
      cursor.setAttribute('x2', frontier);
      cursor.setAttribute('visibility', progress > 0 && progress < 1 ? 'visible' : 'hidden');
    }
    panel.series.forEach((series, i) => {
      if (story) {
        const first = series.points[0][0],
          last = series.points.at(-1)[0];
        seriesShown[i] = limit((hour - first) / (last - first || 1));
      } else {
        const part = limit(progress * panel.series.length - i);
        seriesShown[i] = 1 - (1 - part) ** 1.45;
      }
    });
    lines.forEach(({ dot, points, mask, trace, endLabel }, i) => {
      const part = seriesShown[i];
      trace.setAttribute('visibility', part === 0 ? 'hidden' : 'visible');
      const first = Math.max(left, points[0][0]),
        last = Math.min(right, points.at(-1)[0]);
      const edge = story ? Math.min(last, px(hour)) : first + (last - first) * part;
      mask.setAttribute(
        'width',
        part === 0 ? 0 : Math.max(0, edge - left + 4 + (part === 1 ? 4 : 0)),
      );
      if (endLabel) {
        const [x, y] = points.at(-1);
        const screenX = displayX(x);
        endLabel.setAttribute('visibility', part === 1 && screenX <= right ? 'visible' : 'hidden');
        endLabel.setAttribute('text-anchor', 'end');
        endLabel.setAttribute('x', Math.min(right, screenX));
        endLabel.setAttribute('y', y + (panel.series[i].name === 'DAgger' ? 18 : -9));
      }
      if (part === 0 || part === 1 || progress === 1) {
        dot.setAttribute('visibility', 'hidden');
        return;
      }
      const next = points.findIndex((p) => p[0] >= edge);
      if (next < 0) return;
      const [x1, y1] = points[Math.max(0, next - 1)],
        [x2, y2] = points[next];
      dot.setAttribute('cx', displayX(edge));
      dot.setAttribute('cy', y1 + ((y2 - y1) * (edge - x1)) / (x2 - x1 || 1));
      dot.setAttribute('visibility', 'visible');
    });
    for (const { group, index, origin } of barGroups) {
      const part = seriesShown[index];
      group.setAttribute('visibility', part === 0 ? 'hidden' : 'visible');
      group.setAttribute('transform', `translate(0 ${origin * (1 - part)}) scale(1 ${part})`);
    }
  }
  const hover = svgNode(
    'circle',
    {
      r: 4.3,
      stroke: tone.surface,
      'stroke-width': 2,
      fill: tone.fg,
      visibility: 'hidden',
      'pointer-events': 'none',
    },
    clipped,
  );
  const hideTip = () => {
    tip.hidden = true;
    hover.setAttribute('visibility', 'hidden');
  };
  svg.addEventListener('pointerleave', hideTip);
  svg.addEventListener('pointermove', (e) => {
    const bounds = svg.getBoundingClientRect();
    const x = e.clientX - bounds.left,
      y = e.clientY - bounds.top;
    if (x < left - 5 || x > right + 5 || y < top || y > bottom + 5) return hideTip();
    let closest = null,
      distance = Infinity;
    for (const s of samples) {
      const sx = displayX(s.x);
      if (
        (story ? s.data[0] > visibleHour : seriesShown[s.index] < 1) ||
        sx < left ||
        sx > right ||
        s.y < top ||
        s.y > bottom
      )
        continue;
      const d = Math.hypot(sx - x, s.y - y);
      if (d < distance) {
        closest = s;
        distance = d;
      }
    }
    if (!closest || distance > Math.max(42, (right - left) / 10)) return hideTip();
    hover.setAttribute('cx', displayX(closest.x));
    hover.setAttribute('cy', closest.y);
    hover.setAttribute('visibility', 'visible');
    const [value, result, low, high] = closest.data;
    tip.replaceChildren();
    const name = document.createElement('strong');
    name.textContent = closest.series;
    tip.append(
      name,
      `${tickLabel(panel.x, value)} · ${fmt(result)}${high === undefined ? '' : ` (${fmt(low)}–${fmt(high)})`}`,
    );
    tip.hidden = false;
    tip.style.left = `${Math.max(0, Math.min(x + 10, width - tip.offsetWidth))}px`;
    tip.style.top = `${Math.max(0, y - tip.offsetHeight - 8)}px`;
  });
  showProgress(0, 0);
  return showProgress;
}

function fillTable(panel, container) {
  const table = document.createElement('table');
  const hasRange = panel.series.some((s) => s.points.some((p) => p.length === 4));
  const header = table.createTHead().insertRow();
  for (const text of [
    'Series',
    panel.x.label,
    panel.y.label,
    ...(hasRange ? ['Low', 'High'] : []),
  ]) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.textContent = text;
    header.append(th);
  }
  const body = table.createTBody();
  for (const series of panel.series) {
    for (const [x, y, low, high] of series.points) {
      const row = body.insertRow();
      const fields = [series.name, tickLabel(panel.x, x), fmt(y)];
      if (hasRange)
        fields.push(low === undefined ? '—' : fmt(low), high === undefined ? '—' : fmt(high));
      for (const text of fields) row.insertCell().textContent = text;
    }
  }
  container.replaceChildren(table);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

const limit = (value) => Math.max(0, Math.min(1, value));

// Update visible plots together. Each panel's extra scroll distance is its animation timeline.
function watchPlots() {
  const plots = new WeakMap();
  const visible = new Set();
  let request = 0;
  function refresh() {
    request = 0;
    for (const plot of visible) plot.update();
  }
  function schedule() {
    if (!request && visible.size) request = requestAnimationFrame(refresh);
  }
  const observer = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        const plot = plots.get(target);
        if (isIntersecting) {
          visible.add(plot);
          plot.update();
        } else if (visible.delete(plot)) {
          plot.leave();
        }
      }
    },
    { rootMargin: '15% 0px' },
  );
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);
  motionPreference.addEventListener('change', schedule);
  return (track, plot) => {
    plots.set(track, plot);
    observer.observe(track);
    new ResizeObserver(() => {
      if (visible.has(plot)) schedule();
    }).observe(track);
  };
}

const stories = {
  'php-benchmark': {
    zoom: true,
    teacherLabel: 'PHP teacher training · 24.9 GPU-h',
    timeline: [
      [0, 0, 2],
      [0.25, 1.6, 2],
      [0.39, 1.6, 2],
      [0.67, 24.869, 43],
      [1, 43, 43],
    ],
    steps: [
      [
        1.6,
        'SuperVisualMimic',
        '40 / 40',
        'Each of three seeds first clears every trial between 1.3 and 1.6 GPU-hours.',
      ],
      [
        40.725,
        'PHP port',
        '25 / 40',
        'Across three seeds, the PHP port averages 25 over its last five checkpoints. It ends after 40.7 GPU-hours, including 15.9 for the student.',
      ],
    ],
  },
  'learning-paradigms': {
    teacherLabel: 'Teacher training · 4.1 GPU-h',
    endLabels: { 'DAgger + PPO': 'DAgger + PPO', DAgger: 'DAgger' },
    timeline: [
      [0, 0, 14],
      [0.24, 4.07, 14],
      [0.49, 7.6, 14],
      [0.57, 7.6, 14],
      [0.77, 10.4, 14],
      [0.93, 12.3, 14],
      [1, 14, 14],
    ],
    steps: [
      [7.6, 'SuperVisualMimic', '166.7 / 185', 'SuperVisualMimic after 7.6 GPU-hours.'],
      [10.4, 'DAgger', '117.8 / 185', 'DAgger after 10.4 GPU-hours, including its teacher.'],
      [
        12.3,
        'DAgger + PPO',
        '128.8 / 185',
        'DAgger + PPO after 12.3 GPU-hours. Both single-stage PPO baselines stay near zero.',
      ],
    ],
  },
  'joint-training': {
    timeline: [
      [0, 0, 11],
      [0.4, 5.01, 11],
      [0.5, 5.01, 11],
      [0.66, 7.382, 11],
      [0.82, 8.33, 11],
      [1, 11, 11],
    ],
    steps: [
      [
        5.01,
        'SuperVisualMimic',
        '5.0 h',
        'With the tracker trained alongside, the mean first reaches 150 of 185 after 5.0 GPU-hours.',
      ],
      [
        7.382,
        'No latent alignment',
        '92 / 185',
        'Without the alignment loss, all three seeds fall away late in training.',
      ],
      [
        8.33,
        'Visual policy only',
        '8.3 h',
        'The visual policy alone needs 8.3 GPU-hours to reach 150, 1.7 times as long.',
      ],
    ],
  },
  // One story per panel. Their x axis is seconds around a command change, not GPU-hours.
  'command-following': [
    {
      travel: 95,
      timeline: [
        [0, -1, 3.4],
        [1, 3.4, 3.4],
      ],
      steps: [
        [
          2.6,
          'SuperVisualMimic',
          '5%',
          'Steady-state speed error is about 5% across three seeds, with no velocity-tracking reward.',
        ],
      ],
    },
    {
      travel: 95,
      timeline: [
        [0, -1, 3.4],
        [1, 3.4, 3.4],
      ],
      steps: [
        [
          1.2,
          'SuperVisualMimic',
          '0.85 s',
          'The policy settles about 0.85 s after a command change, comparable to the reference motions.',
        ],
      ],
    },
  ],
};

function timeAt(story, progress) {
  const next = story.timeline.findIndex(([p]) => p >= progress);
  if (next <= 0) return story.timeline[0].slice(1);
  const [a, hourA, maxA] = story.timeline[next - 1];
  const [b, hourB, maxB] = story.timeline[next];
  const t = (progress - a) / (b - a);
  return [hourA + t * (hourB - hourA), maxA + t * (maxB - maxA)];
}

function makePanel(panel, finding, id, observe, feature, index = 0) {
  const story = feature && [].concat(stories[feature.id])[index];
  const track = element('div', 'plot-track');
  track.style.setProperty(
    '--plot-travel',
    (story ? (story.travel ?? 130) : Math.min(100, 30 + 14 * panel.series.length)) + 'svh',
  );
  const block = element('section', 'study-panel');
  block.innerHTML = `<div class="plot-main">
    <h4></h4><div class="chart-area"></div><div class="plot-legend"></div><p class="plot-note"></p>
    <div class="plot-tools"><button class="text-control replay"><svg class="icon" aria-hidden="true"><use href="#rewind"/></svg>Replay plot</button>
    <details><summary>View plotted data</summary><div class="table-scroll"></div></details></div>
  </div><div class="plot-finding"><strong></strong><p></p></div>`;
  const area = block.querySelector('.chart-area'),
    legend = block.querySelector('.plot-legend');
  const output = block.querySelector('.plot-finding');
  const title = block.querySelector('h4');
  title.textContent = panel.title;
  title.id = id + '-heading';
  block.setAttribute('aria-labelledby', title.id);
  if (story) {
    output.replaceChildren();
    output.className = 'story-findings';
    for (const [hour, method, value, text] of story.steps) {
      const step = element('div', 'story-step');
      step.dataset.hour = hour;
      step.style.setProperty(
        '--step-color',
        colors[panel.series.findIndex((s) => s.name === method)],
      );
      step.append(element('strong', '', value), element('p', '', text));
      output.append(step);
    }
    const download = element('a', 'study-source', 'Download CSV');
    download.href = feature.csv;
    download.download = '';
    block.querySelector('.plot-tools').append(download);
    const notes = element('a', 'study-source', 'Download calculation notes');
    notes.href = feature.provenance;
    notes.download = '';
    block.querySelector('details').append(notes);
  } else {
    output.querySelector('strong').textContent = finding.value;
    output.querySelector('p').textContent = finding.label;
  }
  block.querySelector('.plot-note').textContent =
    panel.note +
    (feature?.id === 'learning-paradigms'
      ? ' The reported scores average each seed’s final four checkpoints.'
      : '');
  for (const [i, series] of panel.series.entries()) {
    const item = element('span', 'pending'),
      swatch = element('i', 'swatch');
    swatch.style.color = series.muted ? tone.note : colors[i % colors.length];
    if (series.dashed) swatch.style.borderTopStyle = 'dashed';
    item.append(swatch, series.name);
    legend.append(item);
  }
  const details = block.querySelector('details');
  details.addEventListener('toggle', () => {
    const container = details.querySelector('.table-scroll');
    if (details.open && !container.firstChild) fillTable(panel, container);
  });

  track.append(block);
  const items = [...legend.children];
  const steps = [...output.querySelectorAll('.story-step')];
  let draw,
    width = -1,
    progress = -1,
    replayRequest = 0,
    replayAt = null;
  function paint(value) {
    const p = limit(value);
    const needsChart = width !== area.clientWidth;
    if (needsChart) {
      width = area.clientWidth;
      draw = renderChart(panel, area, id, story);
    } else if (p === progress) return;
    progress = p;
    const appearance = limit(p / 0.12);
    const traces = limit((p - 0.1) / 0.7);
    const finding = limit((p - 0.8) / 0.14);
    block.style.setProperty('--plot-opacity', appearance.toFixed(4));
    block.style.setProperty('--finding-opacity', finding.toFixed(4));
    if (story) {
      const [hour, max] = timeAt(story, traces);
      draw(traces, hour, max);
      block.dataset.gpuHours = hour.toFixed(2);
      steps.forEach((step) =>
        step.classList.toggle('reached', hour + 1e-5 >= Number(step.dataset.hour)),
      );
      items.forEach((item, i) =>
        item.classList.toggle('pending', hour < panel.series[i].points[0][0]),
      );
    } else {
      draw(traces);
      items.forEach((item, i) => item.classList.toggle('pending', traces * items.length <= i));
    }
    block.dataset.playback = p >= 0.94 ? 'complete' : p === 0 ? 'waiting' : 'drawing';
  }
  function cancelReplay() {
    cancelAnimationFrame(replayRequest);
    replayRequest = 0;
    replayAt = null;
  }
  function update() {
    const rect = track.getBoundingClientRect();
    const height = block.offsetHeight;
    const pin = Math.max(
      parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--nav')) + 10,
      (window.innerHeight - height) / 2,
    );
    const lead = Math.min(height, Math.max(1, window.innerHeight * 0.88 - pin));
    const travel = rect.height - height;
    const scrollProgress = (pin + lead - rect.top) / Math.max(1, travel + lead);
    // Once the lines are drawn, let the findings rise into view on short screens.
    const overflow = Math.max(0, height + pin + 12 - window.innerHeight);
    block.style.setProperty(
      '--plot-pin',
      Math.round(pin - overflow * limit((scrollProgress - 0.32) / 0.48)) + 'px',
    );
    if (motionPreference.matches) {
      cancelReplay();
      paint(1);
      return;
    }
    if (replayAt === window.scrollY) {
      paint(progress);
      return;
    }
    if (replayAt !== null) cancelReplay();
    paint(scrollProgress);
  }
  block.querySelector('.replay').addEventListener('click', () => {
    cancelReplay();
    if (motionPreference.matches) {
      paint(1);
      return;
    }
    replayAt = window.scrollY;
    const start = performance.now();
    const duration = story ? 5600 : Math.min(5400, Math.max(1400, panel.series.length * 850));
    paint(0);
    function tick(now) {
      paint((now - start) / duration);
      if (progress < 1) replayRequest = requestAnimationFrame(tick);
    }
    replayRequest = requestAnimationFrame(tick);
  });
  observe(track, {
    update,
    leave() {
      cancelReplay();
      if (draw)
        paint(motionPreference.matches || track.getBoundingClientRect().bottom <= 0 ? 1 : 0);
    },
  });
  return track;
}

async function readData(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error('Could not load ' + url);
  return response.json();
}

export async function initializeFigures() {
  const reveal = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add('reveal-in');
        reveal.unobserve(entry.target);
      }
    },
    { threshold: 0.12 },
  );
  for (const item of document.querySelectorAll(
    '.study-head, .ablation-table tbody tr, .evidence-film, .course-scores > div',
  ))
    reveal.observe(item);
  const observe = watchPlots();
  const { figures } = await readData('data/featured.json');
  for (const feature of figures) {
    const slot = byId(feature.id).querySelector('.featured-slot');
    feature.panels.forEach((panel, index) =>
      slot.append(
        makePanel(panel, null, feature.id + '-chart' + (index || ''), observe, feature, index),
      ),
    );
  }
  byId('study-sequence').setAttribute('aria-busy', 'false');
  // Resolve a direct link after the scroll tracks have taken up their full height.
  const target = document.getElementById(location.hash.slice(1));
  if (target && target.closest('#study-sequence, .result-case'))
    target.scrollIntoView();
}
