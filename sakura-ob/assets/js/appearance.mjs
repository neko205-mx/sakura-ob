// API 2: the document survives local navigation, but controls belong to this mount.
const modes = ['site', 'light', 'dark'];
const labels = { site: '跟随站点', light: '浅色', dark: '深色' };
const backgrounds = ['plain', 'pink', 'sky', 'bamboo', 'paper', 'dots', 'grid', 'blossom'];
const sizes = Array.from({ length: 9 }, (_, i) => String(14 + i));
const switches = ['on', 'off'];
const allowed = { mode: modes, font: ['sans', 'serif'], fontSize: sizes, background: backgrounds,
  readingMode: switches, motion: switches, petals: switches };
// When writes are denied, preserve only this tab's overrides across local navigation.
const temporary = new Map();

export function mount({ root, config, signal }) {
  const html = document.documentElement;
  const panel = root.querySelector('#appearance-modal');
  const options = root.querySelector('[data-appearance-config]')?.dataset || {};
  const modeButtons = root.querySelectorAll('[data-mode]');
  const fontButtons = root.querySelectorAll('[data-font]');
  const exit = root.querySelector('[data-reading-exit]');
  const status = panel?.querySelector('[data-appearance-status]');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const canOpen = typeof panel?.showModal === 'function';
  const preview = Boolean(config.preview);
  const defaults = {
    mode: 'site', font: 'sans', fontSize: '16', motion: 'on', petals: 'off', readingMode: 'off',
    background: backgrounds.includes(options.defaultBackground) ? options.defaultBackground : 'plain',
  };
  const prefs = { ...defaults };
  html.dataset.sakuraSiteMode ??= html.dataset.theme || '';

  function read(key) {
    if (preview) return null;
    if (temporary.has(key)) return temporary.get(key);
    try { return localStorage.getItem(`sakura:${key}`); } catch { return null; }
  }
  function store(key, value) {
    if (preview) return;
    try {
      if (value === null) localStorage.removeItem(`sakura:${key}`);
      else localStorage.setItem(`sakura:${key}`, value);
      temporary.delete(key);
    } catch { temporary.set(key, value); }
  }
  for (const key of Object.keys(allowed)) {
    if (!canOpen && key !== 'mode' && key !== 'font') continue;
    const value = read(key);
    if (allowed[key].includes(value)) prefs[key] = value;
  }

  function apply() {
    const theme = prefs.mode === 'site' ? html.dataset.sakuraSiteMode : prefs.mode;
    if (theme) html.dataset.theme = theme;
    else delete html.dataset.theme;
    if (prefs.font === 'serif') html.dataset.sakuraFont = 'serif';
    else delete html.dataset.sakuraFont;
    html.dataset.sakuraFontSize = prefs.fontSize;
    html.style.setProperty('--sk-reading-size', `${prefs.fontSize}px`);
    html.dataset.sakuraReadingMode = prefs.readingMode;
    html.dataset.sakuraBackground = prefs.background;
    html.dataset.sakuraMotion = prefs.motion;
    html.dataset.sakuraPetals = options.enablePetals === 'true' ? prefs.petals : 'off';
    if (exit) exit.hidden = prefs.readingMode !== 'on' || !root.querySelector('.sk-reading-grid');
    for (const button of modeButtons) {
      button.dataset.modeState = prefs.mode;
      button.title = `切换深浅色，当前：${labels[prefs.mode]}`;
      button.setAttribute('aria-label', button.title);
    }
    for (const button of fontButtons) {
      const name = prefs.font === 'serif' ? '宋体' : '黑体';
      button.textContent = `字体：${name}`;
      button.title = `切换字体，当前：${name}`;
      button.setAttribute('aria-label', button.title);
    }
    if (panel) {
      for (const button of panel.querySelectorAll('button[data-pref]')) {
        button.setAttribute('aria-pressed', String(prefs[button.dataset.pref] === button.value));
      }
      for (const input of panel.querySelectorAll('input[data-pref]')) {
        input.checked = prefs[input.dataset.pref] === 'on';
        input.disabled = input.dataset.pref === 'petals' && (reduce.matches || prefs.motion === 'off');
      }
      panel.querySelector('[data-motion-hint]').hidden = !reduce.matches;
      panel.querySelector('[data-size-value]').textContent = `${prefs.fontSize}px`;
      for (const button of panel.querySelectorAll('[data-size-step]')) {
        button.disabled = !sizes.includes(String(+prefs.fontSize + Number(button.dataset.sizeStep)));
      }
    }
    document.dispatchEvent(new Event('sakura:appearance'));
  }

  function report(message = '') {
    if (!status) return;
    status.textContent = preview ? '预览模式：不会保存访客偏好。'
      : temporary.size ? '浏览器无法保存，设置仅在本次浏览中生效。' : message;
  }
  function update(key, value) {
    if (!allowed[key]?.includes(value)) return;
    prefs[key] = value;
    store(key, value);
    apply();
    report();
  }
  for (const button of modeButtons) {
    button.hidden = false;
    button.addEventListener('click', () => update('mode', modes[(modes.indexOf(prefs.mode) + 1) % modes.length]), { signal });
  }
  for (const button of fontButtons) {
    button.hidden = false;
    button.addEventListener('click', () => update('font', prefs.font === 'serif' ? 'sans' : 'serif'), { signal });
  }
  if (canOpen) {
    for (const button of root.querySelectorAll('[data-appearance]')) {
      button.hidden = false;
      button.addEventListener('click', () => {
        if (panel.open) return;
        const menu = button.closest('dialog[open], details[open]');
        if (menu instanceof HTMLDialogElement) menu.close();
        else if (menu) { menu.open = false; menu.querySelector('summary')?.focus(); }
        report();
        panel.showModal();
      }, { signal });
    }
    panel.addEventListener('click', event => {
      const button = event.target.closest('button');
      if (!button) return;
      if (button.dataset.pref) update(button.dataset.pref, button.value);
      else if (button.dataset.sizeStep) update('fontSize', String(+prefs.fontSize + Number(button.dataset.sizeStep)));
      else if (button.hasAttribute('data-appearance-reset')) {
        for (const key of Object.keys(allowed)) store(key, null);
        Object.assign(prefs, defaults);
        apply();
        report('已恢复站点默认设置。');
      }
    }, { signal });
    panel.addEventListener('change', event => {
      const input = event.target;
      if (input.matches('input[data-pref]')) update(input.dataset.pref, input.checked ? 'on' : 'off');
    }, { signal });
    exit?.addEventListener('click', () => {
      update('readingMode', 'off');
      root.querySelector('.sk-appearance-toggle')?.focus({ preventScroll: true });
    }, { signal });
    reduce.addEventListener('change', apply, { signal });
  }
  apply();
}
