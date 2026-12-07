const menu = document.querySelector('#compact-menu');
const toggles = menu.querySelectorAll('[aria-controls]');
export function showPanel(id) {
  for (const button of toggles) {
    const panel = document.getElementById(button.getAttribute('aria-controls'));
    const open = panel.id === id;
    button.setAttribute('aria-expanded', String(open));
    panel.classList.toggle('compact-open', open);
  }
}
menu.addEventListener('click', (event) => {
  const button = event.target.closest('button');
  if (button)
    showPanel(
      button.getAttribute('aria-expanded') === 'true' ? null : button.getAttribute('aria-controls'),
    );
});
document.querySelector('#view').addEventListener('pointerdown', () => showPanel(null));
