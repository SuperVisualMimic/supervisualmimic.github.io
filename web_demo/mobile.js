// The simulator's controls as a stack of pill buttons. A pill opens its card
// right under itself and the pills below move down, one card at a time.
// "Control it yourself" is a mode of its own: its keys, a legend in a corner,
// stay while a card is open.
const menu = document.querySelector('#compact-menu');
const toggles = [...menu.querySelectorAll('[aria-controls]')];
const hud = document.querySelector('#run-hud');
const pad = document.querySelector('#pad');
const panelOf = (button) => document.getElementById(button.getAttribute('aria-controls'));
const isMode = (button) => button.classList.contains('embed-drive');
const isOpen = (button) => button.getAttribute('aria-expanded') === 'true';

function set(button, open) {
  button.setAttribute('aria-expanded', String(open));
  panelOf(button).classList.toggle('compact-open', open);
}
// Put the open card under its pill, make room for it in the stack, and keep
// it short enough for the pills below it and clear of the route bar.
function place() {
  for (const button of toggles) button.style.removeProperty('--card-space');
  if (getComputedStyle(menu).display === 'none') return;
  const open = toggles.find((button) => !isMode(button) && isOpen(button) && button.offsetParent);
  if (!open) return;
  const card = panelOf(open);
  const gap = parseFloat(getComputedStyle(menu).rowGap) || 8;
  const left = menu.getBoundingClientRect().left;
  const top = open.getBoundingClientRect().bottom + gap;
  const pills = [...menu.querySelectorAll('button')];
  const below = pills
    .slice(pills.indexOf(open) + 1)
    .filter((button) => button.offsetParent)
    .reduce((sum, button) => sum + button.offsetHeight + gap, 0);
  card.style.setProperty('--card-top', `${top}px`);
  card.style.setProperty('--card-left', `${left}px`);
  // Whatever stands further down in the card's way: the route bar, and on a phone the keys.
  const right = left + card.offsetWidth + gap;
  const tops = [hud, ...pad.querySelectorAll('.pad-row')]
    .map((piece) => piece.getBoundingClientRect())
    .filter((box) => box.width && box.left < right && box.right > left && box.top > top)
    .map((box) => box.top);
  const floor = Math.min(innerHeight, ...tops) - gap;
  card.style.setProperty('--card-max', 'none');
  const whole = card.offsetHeight;
  // Where the card and the pills below it do not both fit, on a phone with the
  // keys out, the card lies over those pills instead of pushing them down.
  const fits = whole <= floor - top - below;
  card.style.setProperty('--card-max', `${Math.max(120, floor - top - (fits ? below : 0))}px`);
  if (fits) open.style.setProperty('--card-space', `${whole + gap}px`);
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
  // A pill pressed with the pointer gives the keyboard back to the simulator: Space is the jump, not this pill again.
  if (event.detail) button.blur();
  if (!isMode(button)) return showPanel(open ? button.getAttribute('aria-controls') : null);
  set(button, open);
  place();
  // The simulator hands the commands to the keys, or back to the route.
  document.dispatchEvent(new CustomEvent('svm-drive', { detail: { open } }));
});
document.querySelector('#view').addEventListener('pointerdown', () => showPanel(null));
window.addEventListener('resize', place);
const watcher = new ResizeObserver(place);
for (const button of toggles) if (!isMode(button)) watcher.observe(panelOf(button));
watcher.observe(hud);
