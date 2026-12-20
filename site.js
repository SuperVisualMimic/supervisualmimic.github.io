import { initializeFigures } from './plots.js';
import { initializeVault } from './vault.js';
import { initializeStages } from './stage.js';
import { initializeSimulator } from './simulator.js';
import { initializeHardware } from './hardware.js';
import { motionMedia } from './web_demo/src/motion-media.js';

const byId = (id) => document.getElementById(id);
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`;
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const rail = byId('motion-rail');
const motionDialog = byId('motion-dialog');
const filmDialog = byId('project-film');
const runInSimulator = initializeSimulator();
initializeVault();
initializeStages();
initializeHardware(byId('hardware'));

// Keep the optional replays and their dependencies out of the opening's download.
function whenNear(id, load) {
  const observer = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    observer.disconnect();
    load(entry.target);
  }, { rootMargin: '320px 0px' });
  observer.observe(byId(id));
}
whenNear('vision', (section) => {
  import('./vision.js')
    .then(({ initializeVision }) => initializeVision(section))
    .catch(() => {
      // Leave the still and explanation in place if the replay cannot load.
      section.querySelector('canvas').hidden = true;
      section.classList.remove('ready');
    });
});
whenNear('method', (section) => {
  import('./method.js')
    .then(({ initializeMethod }) => initializeMethod(section, runInSimulator))
    .catch(() => section.classList.remove('ready'));
});

const previewToggle = byId('toggle-previews');
const visiblePreviews = new Set();
let previewsEnabled = !reducedMotion.matches;

function syncPreviews() {
  const play = previewsEnabled && !motionDialog.open && !filmDialog.open && !document.hidden;
  for (const clip of visiblePreviews) {
    if (play) {
      if (!clip.hasAttribute('src')) clip.src = clip.dataset.src;
      if (clip.paused) clip.play().catch(() => {});
    } else {
      clip.pause();
    }
  }
}

const previewObserver = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      const clip = entry.target;
      if (entry.isIntersecting && entry.intersectionRatio >= 0.3) {
        visiblePreviews.add(clip);
      } else {
        visiblePreviews.delete(clip);
        clip.pause();
      }
    }
    syncPreviews();
  },
  { threshold: [0, 0.3] },
);

function setPreviews(enabled) {
  previewsEnabled = enabled;
  const label = enabled ? 'Pause motion previews' : 'Play motion previews';
  previewToggle.setAttribute('aria-label', label);
  previewToggle.title = label;
  previewToggle.querySelector('use').setAttribute('href', enabled ? '#pause' : '#play');
  syncPreviews();
}
setPreviews(previewsEnabled);
previewToggle.addEventListener('click', () => setPreviews(!previewsEnabled));
reducedMotion.addEventListener('change', () => setPreviews(!reducedMotion.matches));
document.addEventListener('visibilitychange', syncPreviews);

const motions = [
  ['dash', 'Vault', 'The robot leads with its feet and plants a hand as it clears the box.'],
  ['wall', 'Climb & roll', 'Climb over a 1.34 m wall and roll out of the landing.'],
  ['gap', 'Jump', 'Link successive jumps between narrow platforms.'],
  ['cat', 'Vault', 'Plant both hands and draw the knees between the arms to clear the obstacle.'],
  ['hurdle', 'Jump', 'Clear a hurdle from a running approach.'],
  ['climb', 'Climb', 'Step up and use the upper body to climb onto a box.'],
  ['speed', 'Vault', 'Use a supporting hand to carry a running stride over the obstacle.'],
  ['drop', 'Roll', 'Descend from a raised obstacle and roll through the landing.'],
  ['step', 'Step', 'Walk onto a low platform and continue along the route.'],
];

function updateRail() {
  byId('previous-cards').disabled = rail.scrollLeft <= 2;
  byId('next-cards').disabled = rail.scrollLeft >= rail.scrollWidth - rail.clientWidth - 2;
}

function moveRail(direction) {
  const cards = [...rail.children];
  if (!cards.length) return;
  const stride = cards[1].offsetLeft - cards[0].offsetLeft;
  const visible = Math.max(1, Math.round(rail.clientWidth / stride));
  const current = Math.round(rail.scrollLeft / stride);
  const target = Math.min(cards.length - 1, Math.max(0, current + visible * direction));
  rail.scrollTo({
    left: cards[target].offsetLeft - cards[0].offsetLeft,
    behavior: reducedMotion.matches ? 'instant' : 'smooth',
  });
}

function showVideo(dialog, src) {
  const video = dialog.querySelector('video');
  video.src = src;
  dialog.showModal();
  syncPreviews();
  video.play().catch(() => {});
}

// Regular links also work without scripts and can be opened in a new tab.
for (const link of document.querySelectorAll('a[aria-controls="project-film"]')) {
  link.addEventListener('click', (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !filmDialog.showModal) return;
    event.preventDefault();
    showVideo(filmDialog, link.href);
  });
}

function openMotion(spec, description) {
  byId('motion-title').textContent = spec.label;
  byId('motion-description').textContent = description;
  byId('motion-run').dataset.terrain = spec.source;
  const media = motionMedia(spec.kind);
  byId('motion-video').poster = media.poster;
  showVideo(motionDialog, media.video);
}

async function populateMotions() {
  const response = await fetch('web_demo/src/obstacles.json');
  if (!response.ok) throw new Error('Motion library unavailable');
  const library = new Map((await response.json()).map((spec) => [spec.kind, spec]));
  for (const [kind, category, description] of motions) {
    const spec = library.get(kind);
    const media = motionMedia(kind);
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.className = 'motion-card';
    button.setAttribute('aria-label', `Watch ${spec.label} policy rollout`);
    button.setAttribute('aria-haspopup', 'dialog');
    button.innerHTML = `<span class="motion-image"><img src="${media.poster}" alt="" loading="lazy" decoding="async" width="800" height="450"><video muted loop playsinline preload="none" aria-hidden="true"></video><span class="play-disc">${icon('play')}</span></span>
      <span class="card-info"><span class="card-name"></span><span class="card-category"></span></span>`;
    button.querySelector('.card-name').textContent = spec.label;
    button.querySelector('.card-category').textContent = category;
    button.addEventListener('click', () => openMotion(spec, description));
    item.append(button);
    rail.append(item);
    const clip = button.querySelector('video');
    clip.dataset.src = media.preview;
    clip.muted = true;
    clip.addEventListener('playing', () => clip.classList.add('played'), { once: true });
    previewObserver.observe(clip);
  }
  updateRail();
  new ResizeObserver(updateRail).observe(rail);
}
byId('previous-cards').addEventListener('click', () => moveRail(-1));
byId('next-cards').addEventListener('click', () => moveRail(1));
rail.addEventListener('scroll', updateRail, { passive: true });
populateMotions().catch(() => {
  const message = document.createElement('li');
  message.textContent = 'The motion library could not load. Reload the page to try again.';
  rail.append(message);
  updateRail();
});

for (const dialog of [filmDialog, motionDialog]) {
  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (event) => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (
      event.clientX < bounds.left ||
      event.clientX > bounds.right ||
      event.clientY < bounds.top ||
      event.clientY > bounds.bottom
    )
      dialog.close();
  });
  dialog.addEventListener('close', () => {
    const video = dialog.querySelector('video');
    video.pause();
    video.removeAttribute('src');
    video.load();
    syncPreviews();
  });
}

byId('results-build').addEventListener('click', () => runInSimulator({ builder: true }));

byId('motion-run').addEventListener('click', (event) => {
  const terrain = event.currentTarget.dataset.terrain;
  motionDialog.close();
  runInSimulator({ terrain });
});

initializeFigures().catch(() => {
  const error = byId('study-sequence');
  error.setAttribute('aria-busy', 'false');
  for (const slot of error.querySelectorAll('.featured-slot')) {
    slot.textContent = 'The plot data could not load. Refresh the page to try again.';
  }
});
