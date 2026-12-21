// Gallery entries are inert data, not img tags. Only decode the requested slide.
const MOBILE = '(max-width: 860px)';

async function prepare({ heroImage, mobile }) {
  const picture = document.createElement('picture');
  picture.className = 'sk-hero-picture';
  const img = new Image();
  img.className = 'sk-hero-img';
  img.alt = '';
  if (mobile) {
    const source = document.createElement('source');
    source.media = MOBILE;
    source.srcset = mobile;
    picture.append(source);
  }
  picture.append(img);
  img.src = heroImage;
  try {
    await img.decode();
  } catch (error) {
    // A broken mobile override should not discard a valid desktop image.
    if (!mobile || mobile === heroImage || !matchMedia(MOBILE).matches) throw error;
    picture.querySelector('source').remove();
    await img.decode();
  }
  return picture;
}

export function mount({ root, signal }) {
  const hero = root.querySelector('#hero');
  if (!hero) return;
  const pictures = [...hero.querySelectorAll('[data-hero-image]')].map(node => node.dataset);
  const fallback = { heroImage: hero.dataset.fallbackImage, mobile: hero.dataset.fallbackMobile };
  const random = hero.dataset.modeHero === 'random';
  const controls = hero.querySelector('.sk-hero-controls');
  const status = hero.querySelector('.sk-hero-status');
  const play = controls?.querySelector('[data-hero-play]');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const motionOff = () => reduced.matches || document.documentElement.dataset.sakuraMotion === 'off';
  const duration = Math.max(5, Number(hero.dataset.interval) || 12) * 1000;
  const count = pictures.length;
  let current = hero.querySelector(':scope > .sk-hero-picture');
  let index = current ? 0 : -1;
  let wanted = index;
  let version = 0, timer = 0, fadeTimer = 0;
  let paused = false, inView = true, loading = false;

  function schedule() {
    clearTimeout(timer);
    if (!play || paused || loading || motionOff() || document.hidden || !inView || signal.aborted) return;
    timer = setTimeout(() => {
      const step = random ? 1 + Math.floor(Math.random() * (count - 1)) : 1;
      show((index + step) % count);
    }, duration);
  }

  function install(next) {
    clearTimeout(fadeTimer);
    const old = current;
    // Rapid clicks may interrupt the previous fade. Keep at most two layers.
    for (const layer of hero.querySelectorAll('.sk-hero-picture')) {
      if (layer !== old) layer.remove();
    }
    if (old && !motionOff()) {
      next.classList.add('is-arriving');
      fadeTimer = setTimeout(() => old.remove(), 800);
    } else old?.remove();
    hero.append(next);
    current = next;
  }

  // Warm just the intended neighbour on focus/hover. No speculative traffic for
  // touch-only visitors or users who requested data saving.
  let warm;
  function preload(target) {
    if (navigator.connection?.saveData || loading || warm?.target === target) return;
    warm = { target, picture: prepare(pictures[target]).catch(() => null) };
  }

  async function show(target, manual = false) {
    const ticket = ++version;
    clearTimeout(timer);
    wanted = target;
    loading = true;
    const slide = pictures[target] || fallback;
    try {
      if (target === index && current) return;
      const pending = warm?.target === target ? warm.picture : null;
      warm = null;
      const next = (await pending) || await prepare(slide);
      if (signal.aborted || ticket !== version) return;
      install(next);
      index = target;
      if (manual && status) status.textContent = `背景 ${index + 1} / ${count} ${slide.caption || ''}`;
    } catch {
      if (signal.aborted || ticket !== version) return;
      wanted = index;
      if (manual && status) status.textContent = '背景加载失败，已保留当前背景';
      if (!current && fallback.heroImage && target !== -1 && fallback.heroImage !== slide.heroImage) {
        void show(-1);
      }
    } finally {
      if (!signal.aborted && ticket === version) {
        loading = false;
        schedule();
      }
    }
  }

  // Handle errors that happened before mount as well as slow first loads.
  const initial = current?.querySelector('img');
  if (initial) {
    const recover = () => {
      if (initial !== current?.querySelector('img')) return;
      const source = current.querySelector('source');
      if (source && matchMedia(MOBILE).matches) {
        source.remove();
        return;
      }
      current.remove();
      current = null;
      if (!loading && fallback.heroImage && initial.getAttribute('src') !== fallback.heroImage) void show(-1);
    };
    initial.addEventListener('error', recover, { signal });
    if (initial.complete && !initial.naturalWidth) recover();
  } else if (count > 1 && random) {
    void show(Math.floor(Math.random() * count));
  }
  if (!controls) return;

  function refresh() {
    if (play) {
      play.hidden = motionOff();
      play.textContent = paused ? '▶' : 'Ⅱ';
      play.setAttribute('aria-label', paused ? '开始轮播' : '暂停轮播');
    }
    controls.hidden = !controls.querySelector('button:not([hidden])');
    schedule();
  }
  for (const [selector, step] of [['[data-hero-prev]', -1], ['[data-hero-next]', 1]]) {
    const button = controls.querySelector(selector);
    if (!button) continue;
    const target = () => ((wanted < 0 ? 0 : wanted) + step + count) % count;
    button.addEventListener('pointerenter', () => preload(target()), { signal });
    button.addEventListener('focus', () => preload(target()), { signal });
    button.addEventListener('click', () => { void show(target(), true); }, { signal });
  }
  play?.addEventListener('click', () => { paused = !paused; refresh(); }, { signal });
  document.addEventListener('sakura:appearance', refresh, { signal });
  reduced.addEventListener('change', refresh, { signal });
  document.addEventListener('visibilitychange', schedule, { signal });
  let observer;
  if (play && 'IntersectionObserver' in window) {
    observer = new IntersectionObserver(([entry]) => { inView = entry.isIntersecting; schedule(); });
    observer.observe(hero);
  }
  signal.addEventListener('abort', () => {
    clearTimeout(timer);
    clearTimeout(fadeTimer);
    observer?.disconnect();
  }, { once: true });
  refresh();
}
