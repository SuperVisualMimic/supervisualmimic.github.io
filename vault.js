// Frame numbers refer to the original 25 Hz Blender shot. The title and
// project links are ordinary HTML, independent of video loading or playback.
export function initializeVault() {
  const video = document.getElementById('opening-film');
  const button = document.getElementById('opening-toggle');
  const mast = document.querySelector('.masthead');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const captions = [...document.querySelectorAll('.shot-captions p')];
  const cuts = [69, 128, 230, 345];
  let enabled = !reduced.matches;
  let visible = false;
  let animation;

  function caption() {
    const frame = video.currentTime * 25;
    captions.forEach((line, i) => {
      const distance = Math.min(frame - cuts[i], cuts[i + 1] - frame);
      line.hidden = distance <= 0;
      if (!line.hidden) line.style.opacity = Math.min(1, distance / 10);
    });
    if (!video.paused) animation = requestAnimationFrame(caption);
  }

  function updateButton() {
    const action = video.paused ? 'Play' : 'Pause';
    button.title = action + ' opening video';
    button.setAttribute('aria-label', button.title);
    button.querySelector('use').setAttribute('href', video.paused ? '#play' : '#pause');
    cancelAnimationFrame(animation);
    caption();
  }

  function sync() {
    if (enabled && visible && !document.hidden && !document.querySelector('dialog[open]')) {
      video.play().catch(updateButton);
    } else {
      video.pause();
    }
  }

  video.muted = true;
  button.hidden = false;
  button.addEventListener('click', () => {
    enabled = video.paused;
    sync();
  });
  video.addEventListener('play', updateButton);
  video.addEventListener('pause', updateButton);
  video.addEventListener('error', () => { button.hidden = true; });
  document.addEventListener('visibilitychange', sync);
  reduced.addEventListener('change', () => {
    enabled = !reduced.matches;
    sync();
  });
  for (const dialog of document.querySelectorAll('dialog')) {
    new MutationObserver(sync).observe(dialog, { attributes: true, attributeFilter: ['open'] });
  }
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(video);
  new IntersectionObserver(([entry]) => {
    mast.classList.toggle('past-intro', !entry.isIntersecting);
  }, { rootMargin: '-52px 0px 0px' }).observe(document.getElementById('hero-title'));
}
