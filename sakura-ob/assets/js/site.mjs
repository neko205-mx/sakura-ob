// Sakura OB · 全站交互（所有视图加载）
//
// 局部换页时框架会替换 root 并 abort 当前 signal，所以：
// - 所有监听器都通过 { signal } 绑定，换页时自动解除；document / window 上的监听也一样；
// - 不在 window 上保存状态；html 上的访客偏好由框架保留，可以跨页复用；
// - 模块顶层不访问 DOM，mount 每次换页都会用新的 root 重新执行。
//
// 与样式（assets/*.css）的约定：
//   .sk-header.is-solid          顶栏滚过 40px 后加深
//   [data-top].is-visible        回到顶部按钮显示（同时移除 hidden）
//   [data-mode-state="..."]      深浅色按钮当前状态（site / light / dark），用于切换太阳 / 月亮图标
//   html[data-sakura-font="serif"]  宋体；移除该属性即黑体
//   dialog.sk-dialog[open]       由浏览器 :modal 伪类控制遮罩，无需额外类名

const MODE_KEY = "sakura:mode";
const FONT_KEY = "sakura:font";
const MODES = ["site", "light", "dark"];
const MODE_LABELS = { site: "跟随站点", light: "浅色", dark: "深色" };
const SEARCH_DEBOUNCE = 180;

// 关闭按钮与遮罩点击每次挂载只绑定一次
const wiredDialogs = new WeakSet();

export function mount({ root, signal, config, query }) {
  const html = document.documentElement;
  const preview = Boolean(config.preview);
  // 统一绑定监听器：signal abort 时自动移除
  const on = (node, type, handler, options) => node.addEventListener(type, handler, { ...options, signal });

  // 访客偏好：预览模式既不读取也不写入 localStorage
  function readPreference(key) {
    if (preview) return null;
    try { return localStorage.getItem(key); } catch { return null; }
  }
  function writePreference(key, value) {
    if (preview) return;
    try { localStorage.setItem(key, value); } catch { /* 存储被禁用时只在本次页面生效 */ }
  }

  // ---------------------------------------------------------------------------
  // 顶栏状态 + 回到顶部显示：共用一个 passive 滚动监听和 rAF 节流
  // ---------------------------------------------------------------------------
  const header = root.querySelector("[data-header]");
  const topButton = root.querySelector("[data-top]");
  let scrollFrame = 0;

  function applyScroll() {
    scrollFrame = 0;
    const y = window.scrollY || 0;
    header?.classList.toggle("is-solid", y > 40);
    if (topButton) {
      const visible = y > 400;
      topButton.classList.toggle("is-visible", visible);
      topButton.hidden = !visible;
    }
  }
  function onScroll() {
    if (!scrollFrame) scrollFrame = requestAnimationFrame(applyScroll);
  }
  if (header || topButton) {
    applyScroll(); // 刷新后可能停在中段，先同步一次初始状态
    window.addEventListener("scroll", onScroll, { passive: true, signal });
    signal.addEventListener("abort", () => {
      if (scrollFrame) cancelAnimationFrame(scrollFrame);
      scrollFrame = 0;
    }, { once: true });
  }
  if (topButton) {
    // 脚本可用时平滑滚动；脚本关闭时保留 href="#top" 的原生跳转
    on(topButton, "click", event => {
      event.preventDefault();
      const reduce = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
    });
  }

  // ---------------------------------------------------------------------------
  // 移动端菜单（details.sk-mobile-menu）
  // ---------------------------------------------------------------------------
  const menu = root.querySelector("details.sk-mobile-menu");
  if (menu) {
    const summary = menu.querySelector("summary");
    const closeMenu = () => { if (menu.open) menu.open = false; };
    // 点击菜单外部时收起
    on(document, "click", event => {
      if (menu.open && !menu.contains(event.target)) closeMenu();
    });
    // Esc 收起并把焦点还给 summary；有模态对话框打开时 Esc 归对话框
    on(document, "keydown", event => {
      if (event.key !== "Escape" || event.defaultPrevented || !menu.open) return;
      if (document.querySelector("dialog[open]")) return;
      closeMenu();
      summary?.focus();
    });
    // 点击菜单里的链接后收起：局部换页会替换 root，但外链、新窗口链接需要手动收起
    on(menu, "click", event => {
      const link = event.target?.closest?.("a[href]");
      if (link && menu.contains(link)) closeMenu();
    });
  }

  // ---------------------------------------------------------------------------
  // 对话框通用行为：关闭按钮 [data-close] 与点击遮罩（event.target === dialog）
  // 覆盖 #search-modal、#photo-modal、#widget-drawer
  // ---------------------------------------------------------------------------
  for (const dialog of root.querySelectorAll("dialog")) {
    if (wiredDialogs.has(dialog)) continue;
    wiredDialogs.add(dialog);
    if (typeof dialog.close !== "function") continue;
    for (const closer of dialog.querySelectorAll("[data-close]")) {
      on(closer, "click", () => dialog.close());
    }
    on(dialog, "click", event => {
      if (event.target === dialog) dialog.close();
    });
  }

  // ---------------------------------------------------------------------------
  // 搜索对话框（#search-modal）
  // ---------------------------------------------------------------------------
  const searchDialog = root.querySelector("#search-modal");
  const searchForm = searchDialog?.querySelector("form") || null;
  const searchInput = searchDialog?.querySelector('input[type="search"]') || null;
  const searchList = searchDialog?.querySelector(".sk-search-results") || null;
  const searchStatus = searchDialog?.querySelector('[role="status"]') || null;
  const searchFallback = searchDialog?.querySelector("[data-fallback]") || null;
  const canShowModal = Boolean(searchDialog && typeof searchDialog.showModal === "function");
  // 归档地址来自模板（表单 action 与回退链接都指向站点归档）；先记下来，回退链接会被改写
  const archiveURL = searchForm?.getAttribute("action") || searchFallback?.getAttribute("href") || "/archives";

  let searchTimer = 0;      // 输入防抖计时器
  let searchPending = null; // 进行中的请求（AbortController）
  let searchQuery = "";     // 最近一次发起搜索的关键词
  let searchState = "idle"; // idle | pending | done | error

  function stopSearch() {
    if (searchTimer) { clearTimeout(searchTimer); searchTimer = 0; }
    if (searchPending) { searchPending.abort(); searchPending = null; }
  }

  // 回退链接：空关键词回到归档首页，有关键词则带上 q 去归档筛选
  function updateFallback(q) {
    if (!searchFallback) return;
    if (!q) {
      searchFallback.textContent = "浏览归档";
      searchFallback.href = archiveURL;
      return;
    }
    const sep = archiveURL.includes("?") ? "&" : "?";
    searchFallback.textContent = "在归档中查找";
    searchFallback.href = `${archiveURL}${sep}${new URLSearchParams({ q })}`;
  }

  // 只接受同源地址，避免把异常 URL 渲染成可点击链接
  function safeHref(value) {
    if (typeof value !== "string" || !value) return null;
    try {
      const url = new URL(value, location.href);
      if (url.origin !== location.origin || url.username || url.password) return null;
      return url.pathname + url.search + url.hash;
    } catch { return null; }
  }

  // 结果只用 textContent 构建：<li><a href>标题</a><small>摘要</small></li>
  function renderResults(result) {
    const items = Array.isArray(result?.items) ? result.items : [];
    if (searchList) {
      searchList.replaceChildren();
      for (const item of items) {
        const href = safeHref(item?.url);
        if (!href) continue;
        const li = document.createElement("li");
        const link = document.createElement("a");
        link.href = href;
        link.textContent = typeof item.title === "string" ? item.title : "";
        const excerpt = document.createElement("small");
        excerpt.textContent = typeof item.excerpt === "string" ? item.excerpt : "";
        li.append(link, excerpt);
        searchList.append(li);
      }
    }
    if (!searchStatus) return;
    const shown = searchList ? searchList.children.length : items.length;
    if (!shown) {
      searchStatus.textContent = "没有匹配的内容";
      return;
    }
    const total = Number.isFinite(result?.total) ? result.total : shown;
    searchStatus.textContent = `找到 ${total} 条，显示 ${shown} 条`;
  }

  async function runSearch(q) {
    if (searchTimer) { clearTimeout(searchTimer); searchTimer = 0; }
    if (searchPending) { searchPending.abort(); searchPending = null; }
    const ticket = new AbortController();
    searchPending = ticket;
    searchQuery = q;
    searchState = "pending";
    if (searchList) searchList.replaceChildren();
    if (searchStatus) searchStatus.textContent = "正在搜索…";
    try {
      const result = await query("/api/search", { q, limit: 10 }, { signal: ticket.signal });
      // 被新的输入、关闭动作或换页取消：不更新界面
      if (ticket.signal.aborted || signal.aborted || searchPending !== ticket) return;
      searchPending = null;
      searchState = "done";
      renderResults(result);
    } catch {
      if (ticket.signal.aborted || signal.aborted || searchPending !== ticket) return;
      searchPending = null;
      searchState = "error";
      if (searchList) searchList.replaceChildren();
      if (searchStatus) searchStatus.textContent = "搜索暂不可用，请通过归档查询。";
    }
  }

  function onSearchInput() {
    if (!searchInput) return;
    const q = searchInput.value.trim();
    stopSearch();
    searchState = "idle";
    if (searchList) searchList.replaceChildren();
    updateFallback(q);
    if (!q) {
      searchQuery = "";
      if (searchStatus) searchStatus.textContent = "";
      return;
    }
    if (searchStatus) searchStatus.textContent = "正在搜索…";
    searchTimer = setTimeout(() => {
      searchTimer = 0;
      void runSearch(q);
    }, SEARCH_DEBOUNCE);
  }

  function onSearchSubmit(event) {
    if (!searchInput) return;
    const q = searchInput.value.trim();
    if (!q) return; // 空关键词交给表单原生 GET 跳转
    event.preventDefault();
    // 同一关键词的请求已在进行或结果已展示：保持现状，不重复请求；失败后允许再次提交重试
    if (q === searchQuery && (searchState === "pending" || searchState === "done")) return;
    updateFallback(q);
    void runSearch(q);
  }

  // 关闭对话框（按钮 / 遮罩 / Esc 都会触发 close）：停掉计时器与进行中的请求
  function onSearchClose() {
    const active = Boolean(searchTimer || searchPending);
    stopSearch();
    if (!active) return;
    searchState = "idle";
    searchQuery = "";
    if (searchStatus) searchStatus.textContent = "";
  }

  if (searchDialog) {
    on(searchDialog, "close", onSearchClose);
    if (searchInput) on(searchInput, "input", onSearchInput);
    if (searchForm) on(searchForm, "submit", onSearchSubmit);
    // Chrome 里 type="search" 的输入框有内容时，Esc 只会清空文字而不关闭对话框；
    // 这里显式关闭，保证 Esc 始终能退出搜索（关闭后仍会触发 close，统一清理请求）。
    on(searchDialog, "keydown", event => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
      event.preventDefault();
      searchDialog.close();
    });
  }
  for (const trigger of root.querySelectorAll("[data-search]")) {
    on(trigger, "click", event => {
      if (!canShowModal) return; // 不支持 <dialog>：保留原生的 /archives 链接
      try {
        if (!searchDialog.open) searchDialog.showModal();
      } catch {
        return; // 打开失败时同样退回原生链接
      }
      event.preventDefault();
      searchInput?.focus();
      // 关闭时取消了防抖或请求，重新打开后恢复尚未完成的查询。
      if (searchState === "idle" && searchInput?.value.trim()) onSearchInput();
    });
  }
  signal.addEventListener("abort", stopSearch, { once: true });

  // ---------------------------------------------------------------------------
  // 深浅色：站点 → 浅色 → 深色 → 站点
  // ---------------------------------------------------------------------------
  // 记录站点原始配色（auto 时为空字符串）。html 在局部换页时保持不变，因此只记录一次。
  html.dataset.sakuraSiteMode ??= html.dataset.theme || "";
  const siteMode = html.dataset.sakuraSiteMode;
  const modeButton = root.querySelector("[data-mode]");
  if (modeButton) {
    const saved = readPreference(MODE_KEY);
    let mode = MODES.includes(saved) ? saved : "site";
    const applyMode = () => {
      const value = mode === "site" ? siteMode : mode;
      if (value) html.dataset.theme = value;
      else delete html.dataset.theme; // 跟随站点且站点为自动配色：不写 data-theme
      modeButton.dataset.modeState = mode;
      const label = MODE_LABELS[mode];
      modeButton.setAttribute("aria-label", `切换深浅色，当前：${label}`);
      modeButton.title = `切换深浅色，当前：${label}`;
    };
    modeButton.hidden = false;
    on(modeButton, "click", () => {
      mode = MODES[(MODES.indexOf(mode) + 1) % MODES.length];
      writePreference(MODE_KEY, mode);
      applyMode();
    });
    applyMode();
  }

  // ---------------------------------------------------------------------------
  // 字体：黑体（无属性）↔ 宋体（html[data-sakura-font="serif"]）
  // ---------------------------------------------------------------------------
  const fontButton = root.querySelector("[data-font]");
  if (fontButton) {
    let font = readPreference(FONT_KEY) === "serif" ? "serif" : "sans";
    const applyFont = () => {
      if (font === "serif") html.dataset.sakuraFont = "serif";
      else delete html.dataset.sakuraFont;
      const label = font === "serif" ? "宋体" : "黑体";
      fontButton.textContent = `字体：${label}`;
      fontButton.setAttribute("aria-label", `切换字体，当前：${label}`);
      fontButton.title = `切换字体，当前：${label}`;
    };
    fontButton.hidden = false;
    on(fontButton, "click", () => {
      font = font === "serif" ? "sans" : "serif";
      writePreference(FONT_KEY, font);
      applyFont();
    });
    applyFont();
  }

  // ---------------------------------------------------------------------------
  // 侧栏抽屉：只有模板输出了 #widget-drawer 才显示按钮
  // ---------------------------------------------------------------------------
  const sidebarButton = root.querySelector("[data-sidebar-toggle]");
  const drawer = root.querySelector("#widget-drawer");
  if (sidebarButton && drawer && typeof drawer.showModal === "function") {
    sidebarButton.hidden = false;
    on(sidebarButton, "click", () => {
      if (drawer.open) return;
      try {
        drawer.showModal();
      } catch {
        sidebarButton.hidden = true; // 打不开就恢复隐藏，避免留下无效按钮
      }
    });
  }
}
