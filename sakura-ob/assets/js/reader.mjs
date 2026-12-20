// Sakura OB · 阅读页交互（post / page 视图加载）
//
// 目录滚动高亮、阅读进度条、代码复制、正文图片放大。
// 所有监听器都绑定 { signal }；离开页面（signal abort）时清理计时器、观察器与 rAF。
//
// 与样式（assets/reading.css）的约定：
//   .sk-outline a.is-active        当前阅读到的目录项
//   [data-progress]                style.transform = scaleX(0..1)
//   pre > .copy-code               代码块复制按钮（由本模块插入；成功复制时带 .is-copied）
//   .article-body img[role="button"]  可放大的正文图片

const ACTIVE_OFFSET = 120; // 标题顶部滚过视口上方约 120px 视为当前小节
const OUTLINE_DESKTOP = "(min-width: 1100px)";
const COPY_RESET_DELAY = 2000;

export function mount({ root, signal, config }) {
  const options = config.options || {};
  const on = (node, type, handler, extra) => node.addEventListener(type, handler, { ...extra, signal });
  const articleBody = root.querySelector(".article-body");
  const outline = root.querySelector(".sk-outline");
  const bar = root.querySelector("[data-progress]");

  // ---------------------------------------------------------------------------
  // 目录：解析锚点目标 + 窄屏折叠 + 滚动高亮
  // ---------------------------------------------------------------------------
  // 优先按原样 id 查找；找不到再尝试 decodeURIComponent（href 可能被百分号编码）
  function resolveHeading(raw) {
    if (!raw) return null;
    const direct = document.getElementById(raw);
    if (direct) return direct;
    try {
      const decoded = decodeURIComponent(raw);
      if (decoded !== raw) return document.getElementById(decoded);
    } catch { /* 非法转义：按原样处理 */ }
    return null;
  }

  const outlineLinks = [];
  if (outline) {
    for (const link of outline.querySelectorAll('a[href^="#"]')) {
      const target = resolveHeading((link.getAttribute("href") || "").slice(1));
      if (target) outlineLinks.push({ link, target });
    }
  }

  // 窄屏（< 1100px）默认收起目录，桌面展开；跨断点时同步
  const outlineDetails = outline?.querySelector("details");
  if (outlineDetails && typeof window.matchMedia === "function") {
    const desktop = window.matchMedia(OUTLINE_DESKTOP);
    const syncOutline = () => { outlineDetails.open = desktop.matches; };
    syncOutline();
    if (typeof desktop.addEventListener === "function") {
      on(desktop, "change", syncOutline);
    } else if (typeof desktop.addListener === "function") {
      // 旧版 Safari：没有 addEventListener，改用 addListener 并手动清理
      desktop.addListener(syncOutline);
      signal.addEventListener("abort", () => desktop.removeListener(syncOutline), { once: true });
    }
  }

  let activeLink = null;
  function updateSpy() {
    // 取顶部已滚过阈值（120px）的标题里最靠下的一个，即「最后一个在阈值之上的标题」
    let best = null;
    let bestTop = -Infinity;
    for (const item of outlineLinks) {
      const top = item.target.getBoundingClientRect().top;
      if (top <= ACTIVE_OFFSET && top > bestTop) {
        best = item;
        bestTop = top;
      }
    }
    // 当前高亮没有变化时不碰 DOM
    if ((best ? best.link : null) === activeLink) return;
    if (activeLink) {
      activeLink.classList.remove("is-active");
      activeLink.removeAttribute("aria-current");
    }
    activeLink = best ? best.link : null;
    if (activeLink) {
      activeLink.classList.add("is-active");
      activeLink.setAttribute("aria-current", "location");
    }
  }

  // ---------------------------------------------------------------------------
  // 阅读进度：[data-progress] 的 scaleX 从 0 到 1
  // ---------------------------------------------------------------------------
  function updateProgress() {
    if (!bar || !articleBody) return;
    const rect = articleBody.getBoundingClientRect();
    // 正文底部到达视口底部时滚动距离刚好走完
    const distance = window.scrollY + rect.bottom - window.innerHeight;
    const progress = Math.min(1, Math.max(0, window.scrollY / Math.max(1, distance)));
    bar.style.transform = `scaleX(${progress})`;
  }

  // 滚动 / 缩放 / 尺寸变化统一调度，spy 与进度各自最多一帧一次
  let spyFrame = 0;
  let progressFrame = 0;
  function runSpy() { spyFrame = 0; updateSpy(); }
  function runProgress() { progressFrame = 0; updateProgress(); }
  function schedule() {
    if (outlineLinks.length && !spyFrame) spyFrame = requestAnimationFrame(runSpy);
    if (bar && articleBody && !progressFrame) progressFrame = requestAnimationFrame(runProgress);
  }

  const trackProgress = Boolean(bar && articleBody);
  const trackSpy = outlineLinks.length > 0;
  let observer = null;
  if (trackSpy || trackProgress) {
    window.addEventListener("scroll", schedule, { passive: true, signal });
    window.addEventListener("resize", schedule, { passive: true, signal });
    if (typeof ResizeObserver === "function") {
      // 图片加载、字体替换等会改变正文高度，需要重新计算
      observer = new ResizeObserver(schedule);
      observer.observe(document.documentElement);
      if (articleBody) observer.observe(articleBody);
    }
    signal.addEventListener("abort", () => {
      if (observer) { observer.disconnect(); observer = null; }
      if (spyFrame) cancelAnimationFrame(spyFrame);
      if (progressFrame) cancelAnimationFrame(progressFrame);
      spyFrame = 0;
      progressFrame = 0;
    }, { once: true });
    updateSpy();
    updateProgress();
  }

  // ---------------------------------------------------------------------------
  // 代码复制：每个 .article-body pre > code 后面追加一个按钮
  // ---------------------------------------------------------------------------
  function selectText(node) {
    try {
      const selection = window.getSelection();
      if (!selection) return;
      const range = document.createRange();
      range.selectNodeContents(node);
      selection.removeAllRanges();
      selection.addRange(range);
    } catch { /* 无法选择时忽略 */ }
  }

  if (options.copyCode && articleBody) {
    for (const code of articleBody.querySelectorAll("pre > code")) {
      const pre = code.parentElement;
      if (!pre || pre.querySelector(".copy-code")) continue; // 已经有按钮就不重复添加
      const button = document.createElement("button");
      button.type = "button";
      button.className = "copy-code";
      button.textContent = "复制";
      pre.append(button); // 放在 code 之后、pre 之内

      let resetTimer = 0;
      on(button, "click", async () => {
        const text = code.textContent || "";
        let copied = false;
        try {
          if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
            await navigator.clipboard.writeText(text);
            copied = true;
          }
        } catch {
          copied = false;
        }
        if (signal.aborted) return;
        if (!copied) selectText(code); // 无剪贴板权限（如非 HTTPS）时选中文本，方便手动复制
        button.textContent = copied ? "已复制" : "已选中，请手动复制";
        button.classList.toggle("is-copied", copied); // reading.css 用 .is-copied 高亮按钮
        clearTimeout(resetTimer);
        resetTimer = setTimeout(() => {
          resetTimer = 0;
          button.textContent = "复制";
          button.classList.remove("is-copied");
        }, COPY_RESET_DELAY);
      });
      signal.addEventListener("abort", () => {
        clearTimeout(resetTimer);
        resetTimer = 0;
        button.remove();
      }, { once: true });
    }
  }

  // ---------------------------------------------------------------------------
  // 图片放大：#photo-modal 支持 showModal 时，正文里未被链接 / 按钮包裹的图片可点击放大
  // ---------------------------------------------------------------------------
  const photoDialog = root.querySelector("#photo-modal");
  const preview = photoDialog?.querySelector("img") || null;
  if (options.lightbox && articleBody && photoDialog && preview && typeof photoDialog.showModal === "function") {
    const zoom = img => {
      preview.src = img.currentSrc || img.src;
      preview.alt = img.alt || "";
      if (photoDialog.open) return;
      try {
        photoDialog.showModal();
      } catch {
        preview.removeAttribute("src"); // 打不开就把预览图恢复为空
      }
    };

    for (const img of articleBody.querySelectorAll("img")) {
      if (img.closest("a, button")) continue;
      if (img.dataset.skZoom === "1") continue; // 不重复初始化
      img.dataset.skZoom = "1";
      img.tabIndex = 0;
      img.setAttribute("role", "button");
      img.setAttribute("aria-haspopup", "dialog");
      img.setAttribute("aria-label", img.alt ? `放大图片：${img.alt}` : "放大图片");
      on(img, "click", () => zoom(img));
      on(img, "keydown", event => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        zoom(img);
      });
    }

    // 关闭按钮与遮罩点击：site.mjs 已统一处理，这里再绑定一次，保证本模块单独挂载时也能关闭
    for (const closer of photoDialog.querySelectorAll("[data-close]")) {
      on(closer, "click", () => photoDialog.close());
    }
    on(photoDialog, "click", event => {
      if (event.target === photoDialog) photoDialog.close();
    });
    // Esc 等原生关闭同样触发 close：清掉预览图地址，避免关闭后仍占用图片资源
    on(photoDialog, "close", () => { preview.removeAttribute("src"); });
  }
}
