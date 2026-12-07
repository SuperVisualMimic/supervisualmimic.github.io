const box = document.querySelector('#simulator-frame');
const status = document.querySelector('#sim-status');

export function initializeSimulator() {
  const sceneButton = document.querySelector('#open-course');
  let frame,
    ready = false,
    visible = false,
    pending = null;
  function send(command) {
    frame?.contentWindow?.postMessage({ channel: 'svm-host', ...command }, location.origin);
  }
  function syncVisibility() {
    if (ready) send({ visible: visible && !document.hidden });
  }
  function run(command) {
    if (command) pending = command;
    if (!frame) {
      frame = document.createElement('iframe');
      frame.title = 'Interactive G1 parkour policy and scene builder';
      frame.allow = 'display-capture; fullscreen';
      frame.src = 'web_demo/?embed=1&theme=dark';
      box.append(frame);
    }
    if (ready && pending) {
      send(pending);
      pending = null;
    }
  }
  window.addEventListener('message', (event) => {
    if (
      event.origin !== location.origin ||
      event.source !== frame?.contentWindow ||
      event.data?.channel !== 'svm-demo'
    )
      return;
    if (event.data.state === 'editing') {
      box.closest('.demo-shell').scrollIntoView({ block: 'center', behavior: 'instant' });
      return;
    }
    if (event.data.state === 'scene-created') {
      sceneButton.textContent = 'Edit your scene';
      return;
    }
    if (event.data.state === 'failed') {
      status.textContent = 'Simulator unavailable';
      return;
    }
    if (event.data.state !== 'ready') return;
    ready = true;
    status.textContent = 'Policy loaded';
    syncVisibility();
    run();
  });
  const preload = new IntersectionObserver(
    ([entry]) => {
      if (!entry.isIntersecting) return;
      run();
      preload.disconnect();
    },
    { rootMargin: '280px 0px' },
  );
  preload.observe(box);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    syncVisibility();
  }).observe(box);
  document.addEventListener('visibilitychange', syncVisibility);
  sceneButton.addEventListener('click', () => run({ builder: true }));
  return run;
}
