// Homepage only. Content is visible by default; never wait for JS to unhide it.
// Keep this per document: obblog replaces the entire region on history traversal.
const visited = new Set();

export function mount({ root, signal }) {
  if (root.dataset?.motion !== "true" || signal.aborted || !window.IntersectionObserver) return;
  const list = root.querySelector("[data-post-list]");
  if (!list) return;

  const page = location.pathname + location.search;
  const returning = visited.has(page) || history.state?.obY > 0 ||
    (!visited.size && performance.getEntriesByType("navigation")[0]?.type === "back_forward");
  visited.add(page);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const disabled = () => reduced.matches || document.documentElement.dataset.sakuraMotion === 'off';

  // Only observe the new batch after a return, not the restored list.
  const observer = new IntersectionObserver(entries => {
    if (signal.aborted) return;
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      observer.unobserve(entry.target);
      if (!disabled()) entry.target.classList.add("sk-enter");
    }
  }, { rootMargin: "0px 0px 32px" });

  if (!returning) {
    for (const card of root.querySelectorAll(".sk-feature, [data-post-card]")) observer.observe(card);
  }
  // home.mjs appends one fragment directly to the list. Ignore pager and class changes.
  const additions = new MutationObserver(records => {
    for (const record of records) {
      for (const card of record.addedNodes) {
        if (card.matches?.("[data-post-card]")) observer.observe(card);
      }
    }
  });
  additions.observe(list, { childList: true });

  // Only enhance late image loads. Cached images and the hero stay untouched.
  if (!returning) {
    root.addEventListener("load", ({ target }) => {
      if (!disabled() && target.matches?.(".sk-feature > img, .sk-card-thumb img")) {
        target.classList.add("sk-image-loaded");
      }
    }, { signal, capture: true });
  }
  function clearEntry(event) {
    if (event.animationName === "sk-card-enter") event.target.classList.remove("sk-enter");
    if (event.animationName === "sk-image-enter") event.target.classList.remove("sk-image-loaded");
  }
  root.addEventListener("animationend", clearEntry, { signal });
  root.addEventListener("animationcancel", clearEntry, { signal });
  function stop() {
    observer.disconnect();
    additions.disconnect();
    for (const node of root.querySelectorAll(".sk-enter, .sk-image-loaded")) {
      node.classList.remove("sk-enter", "sk-image-loaded");
    }
  }
  reduced.addEventListener("change", stop, { signal, once: true });
  signal.addEventListener("abort", stop, { once: true });
}
