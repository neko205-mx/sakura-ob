// Keep the original links (including site.mjs search handlers) when upgrading
// the native details menu. Without showModal the server dropdown stays usable.
export function mount({ root, signal }) {
  const menu = root.querySelector("details.sk-mobile-menu");
  const summary = menu?.querySelector("summary");
  const nav = menu?.querySelector(".sk-mobile-nav");
  const dialog = document.createElement("dialog");
  if (!summary || !nav || typeof dialog.showModal !== "function") return;

  const narrow = matchMedia("(max-width: 860px)");
  const on = (target, event, handler, options) =>
    target.addEventListener(event, handler, { ...options, signal });
  dialog.className = "sk-mobile-drawer";
  dialog.setAttribute("aria-label", "站点菜单");
  nav.before(dialog);
  dialog.append(nav);
  summary.setAttribute("aria-haspopup", "dialog");
  for (const el of nav.querySelectorAll(".sk-mobile-profile, .sk-mobile-social")) el.hidden = false;

  // A separate disclosure target leaves the parent link independently usable.
  const toggle = menu.querySelector("[data-mobile-toggle]").content.firstElementChild;
  for (const [index, group] of nav.querySelectorAll(".sk-menu-group").entries()) {
    const children = group.querySelector(".sk-submenu");
    const button = toggle.cloneNode(true);
    children.id = `sk-mobile-submenu-${index}`;
    children.hidden = true;
    button.setAttribute("aria-controls", children.id);
    button.setAttribute("aria-label", `${group.querySelector("a").textContent}子菜单`);
    children.before(button);
    on(button, "click", () => {
      children.hidden = !children.hidden;
      button.setAttribute("aria-expanded", String(!children.hidden));
    });
  }

  function close() {
    if (dialog.open) dialog.close();
    menu.open = false;
  }
  function sync() {
    if (!menu.open || !narrow.matches) return close();
    if (dialog.open) return;
    summary.focus({ preventScroll: true });
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  on(menu, "toggle", sync);
  on(dialog, "close", () => { if (!dialog.open) menu.open = false; });
  on(narrow, "change", close);
  // Capture first, so the search dialog opens *after* native focus restoration.
  on(dialog, "click", event => {
    if (event.target === dialog || event.target.closest("a[href], [data-mobile-close], [data-appearance]")) close();
  }, { capture: true });

  let start;
  on(dialog, "touchstart", event => {
    start = event.touches.length === 1 ? event.touches[0] : null;
  }, { passive: true });
  on(dialog, "touchcancel", () => { start = null; });
  on(dialog, "touchend", event => {
    if (!start) return;
    const end = event.changedTouches[0];
    const dx = start.clientX - end.clientX;
    const dy = Math.abs(start.clientY - end.clientY);
    start = null;
    if (dx > 60 && dx > dy * 1.5) close();
  }, { passive: true });
  signal.addEventListener("abort", close, { once: true });
  sync();
}
