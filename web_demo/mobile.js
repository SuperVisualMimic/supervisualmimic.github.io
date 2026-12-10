// The simulator's controls as a row of pill buttons. A pill opens its card
// under the row, at the pill, one card at a time. "Control it yourself" is a
// mode of its own: its keys stay while a card is open.
const menu = document.querySelector('#compact-menu');
const toggles = [...menu.querySelectorAll('[aria-controls]')];
const hud = document.querySelector('#run-hud');
const panelOf = (button) => document.getElementById(button.getAttribute('aria-controls'));
const isMode = (button) => button.classList.contains('embed-drive');
const isOpen = (button) => button.getAttribute('aria-expanded') === 'true';

function set(button, open) {
  button.setAttribute('aria-expanded', String(open));
  panelOf(button).classList.toggle('compact-open', open);
}
// Tell the page where the row ends, and put the open card under it at its
// pill: inside the frame, and clear of the route bar when it would reach it.
function place() {
  if (getComputedStyle(menu).display === 'none') return;
  const gap = 8;
  const row = menu.getBoundingClientRect();
  document.documentElement.style.setProperty('--menu-bottom', `${Math.round(row.bottom)}px`);
  const open = toggles.find((button) => !isMode(button) && isOpen(button) && button.offsetParent);
  if (!open) return;
  const card = panelOf(open);
  const top = row.bottom + gap;
  card.style.setProperty('--card-top', `${top}px`);
  card.style.setProperty('--card-max', 'none');
  const width = card.offsetWidth;
  const left = Math.max(gap, Math.min(open.getBoundingClientRect().left, innerWidth - width - gap));
  card.style.setProperty('--card-left', `${left}px`);
  const bar = hud.getBoundingClientRect();
  const floor = (left + width + gap > bar.left && left < bar.right + gap ? bar.top : innerHeight) - gap;
  card.style.setProperty('--card-max', `${Math.max(120, floor - top)}px`);
}

export function showPanel(id) {
  for (const button of toggles) if (!isMode(button)) set(button, button.getAttribute('aria-controls') === id);
  place();
}
menu.addEventListener('click', (event) => {
  const button = event.target.closest('button');
  // The scene builder's pill opens its dialog by itself.
  if (!toggles.includes(button)) return;
  const open = !isOpen(button);
  if (!isMode(button)) return showPanel(open ? button.getAttribute('aria-controls') : null);
  set(button, open);
  place();
  // The simulator hands the commands to the keys, or back to the route.
  document.dispatchEvent(new CustomEvent('svm-drive', { detail: { open } }));
});
document.querySelector('#view').addEventListener('pointerdown', () => showPanel(null));
window.addEventListener('resize', place);
const watcher = new ResizeObserver(place);
watcher.observe(menu);
watcher.observe(hud);
place();
