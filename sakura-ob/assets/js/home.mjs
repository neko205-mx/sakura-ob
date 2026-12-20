// Sakura OB · 首页「加载更多」（仅 index 视图加载）
//
// 复用下一页服务端渲染好的文章卡片与分页导航，模板改动会自动生效。
// 任何一步校验失败都退回原生分页链接；已经追加的卡片不会被移除。
//
// 与样式（assets/home.css）的约定：.sk-load-more 为加载按钮。

export function mount({ root, signal, config }) {
  if (config.view !== "index" || config.preview || !config.options?.loadMore) return;

  const list = root.querySelector("[data-post-list]");
  let nav = root.querySelector("[data-pagination]");
  if (!list || !nav || !nav.querySelector('a[rel="next"]')) return;

  const button = document.createElement("button");
  button.type = "button";
  button.className = "sk-load-more";
  button.textContent = "加载更多";
  nav.before(button);

  // 失败时：移除按钮，把当前「下一页」链接标记为原生跳转并聚焦，避免框架再拦截
  function fallback(link) {
    button.remove();
    if (!link) return;
    link.setAttribute("data-ob-native", "");
    link.focus();
  }

  button.addEventListener("click", async () => {
    if (button.disabled) return;
    // 每次点击都重新读取当前分页导航里的下一页链接（上一次成功后已被替换）
    const link = nav.querySelector('a[rel="next"]');
    if (!link) {
      button.remove();
      return;
    }
    button.disabled = true;
    try {
      // 只请求同源的首页分页地址（/?page=N）
      const url = new URL(link.href, location.href);
      if (url.origin !== location.origin || url.username || url.password || url.pathname !== "/") {
        throw new Error("无效的分页地址");
      }

      const response = await fetch(url.href, {
        credentials: "omit",
        redirect: "error",
        signal,
        headers: { Accept: "text/html" },
      });
      if (!response.ok) throw new Error(`分页请求失败 (${response.status})`);
      if (!(response.headers.get("Content-Type") || "").startsWith("text/html")) throw new Error("分页响应不是 HTML");
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");

      // 下一页必须来自同一主题版本、同一视图
      const client = doc.getElementById("ob-theme-client");
      if (!client?.dataset.config) throw new Error("分页缺少主题配置");
      const next = JSON.parse(client.dataset.config);
      if (next.theme !== config.theme || next.revision !== config.revision || next.view !== "index") {
        throw new Error("主题已更新");
      }

      const cards = doc.querySelectorAll("[data-post-list] [data-post-card]");
      const pager = doc.querySelector("[data-pagination]");
      if (!cards.length || !pager) throw new Error("分页内容为空");
      if (signal.aborted) return;

      // 导入节点并去掉其中的脚本，再把卡片追加到列表、替换分页导航
      const fragment = document.createDocumentFragment();
      for (const card of cards) fragment.append(document.importNode(card, true));
      for (const script of fragment.querySelectorAll("script")) script.remove();
      const replacement = document.importNode(pager, true);
      for (const script of replacement.querySelectorAll("script")) script.remove();

      list.append(fragment);
      nav.replaceWith(replacement);
      nav = replacement;

      if (nav.querySelector('a[rel="next"]')) button.disabled = false;
      else button.remove(); // 已经是最后一页
    } catch {
      if (signal.aborted) return; // 离开页面：直接停止，不动 DOM
      fallback(nav.querySelector('a[rel="next"]') || link);
    }
  }, { signal });
}
