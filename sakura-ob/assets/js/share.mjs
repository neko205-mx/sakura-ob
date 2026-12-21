// 只分享文章的公开地址，不读取当前页面的预览参数、目录锚点等信息。
export function mount({ root, signal }) {
  const panel = root.querySelector('[data-share]');
  if (!panel?.dataset.shareUrl) return;
  const address = new URL(panel.dataset.shareUrl, location.origin);
  if (address.origin !== location.origin) return;
  const url = address.origin + address.pathname;
  const title = panel.dataset.shareTitle;
  const status = panel.querySelector('[data-share-status]');
  const manual = panel.querySelector('[data-share-manual]');
  const native = panel.querySelector('[data-share-native]');
  const data = { title, url };
  // Markdown 链接文字不能让文章标题中的方括号等字符截断或改变链接。
  const label = title.replace(/[\r\n]+/g, ' ').replace(/[\\[\]`*_<>~]/g, '\\$&');
  const markdown = `[${label}](${url})`;

  let revision = 0;
  function reset() {
    manual.hidden = true;
    status.textContent = '';
    return ++revision;
  }

  for (const button of panel.querySelectorAll('[data-share-copy]')) {
    button.addEventListener('click', async () => {
      const ticket = reset();
      const md = button.dataset.shareCopy === 'markdown';
      const text = md ? markdown : url;
      try {
        await navigator.clipboard.writeText(text);
        if (signal.aborted || ticket !== revision) return;
        status.textContent = md ? '已复制 Markdown 链接' : '已复制文章链接';
      } catch {
        if (signal.aborted || ticket !== revision) return;
        // 非 HTTPS、禁用剪贴板或拒绝权限时，可直接在只读框手动复制。
        manual.value = text;
        manual.hidden = false;
        manual.focus();
        manual.select();
        status.textContent = '已选中，请手动复制';
      }
    }, { signal });
  }

  panel.hidden = false;
  if (typeof navigator.share !== 'function') return;
  if (typeof navigator.canShare === 'function' && !navigator.canShare(data)) return;
  native.hidden = false;
  native.addEventListener('click', async () => {
    const ticket = reset();
    try {
      await navigator.share(data);
    } catch (error) {
      if (signal.aborted || ticket !== revision || error?.name === 'AbortError') return;
      status.textContent = '系统分享不可用，请复制链接';
    }
  }, { signal });
}
