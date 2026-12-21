# Sakura OB · 复刻设计与实现说明

2026-12-20 · 参照 [Sakura 3.4.0（`0128ba4`）](https://github.com/mashirozx/sakura) · 目标框架 [obblog v0.4.0（`e8464ce`，主题 API 2）](https://github.com/neko205-mx/obblog/blob/e8464ce/docs/themes.md)

> v1.0.0 发布前已使用 obblog v0.4.1（`3d3f8df`）复测通过。推荐此版本，框架已修复[局部导航闪烁](https://github.com/neko205-mx/obblog/issues/1)。

> 本文是 v1.0.0 的历史设计与初版范围。v1.1.0、v1.2.0 已新增图库、稳定封面、移动抽屉、访客外观、分享、静态赞赏等，当前安装与设置以 [README](../README.md) 和 [更新记录](../CHANGELOG.md) 为准。

## 1. 结论

**可以实现，且不需要修改 obblog 核心。** 以 API 2 的独立外置主题 `sakura-ob` 复刻 Sakura 的视觉语言和阅读体验：

- 全屏首屏（背景图 + 遮罩 + 头像 / 大字问候 + 简介 + 社交图标 + 下滑提示）
- 固定透明导航，滚动后变实底；二级下拉；移动端折叠菜单；搜索入口
- 首页公告、最多三张聚焦卡片（按标签自动取或手动填写）、Discovery 交错图文卡片流
- 首页「加载更多」（复用服务端下一页的卡片；失败回退普通分页）
- 文章页横幅、右侧跟随目录、阅读进度、代码复制、图片灯箱、标签、版权说明、上下篇大卡、作者卡、相关文章
- 归档 / 分类 / 标签 / 搜索 / 作者 / 404
- 时光轴与友链两个独立页模板
- 深色 / 浅色 / 跟随站点切换、黑体 / 宋体切换（只存访客浏览器）
- 侧栏抽屉、文章底部、页脚三处小工具插槽
- 全程渐进增强：无脚本时仍可阅读、翻页、按条件筛选和提交搜索表单

**不做**（原因见 §3.3）：评论、阅读数、点赞 / 分享计数、音乐播放器、追番、视频头图、登录注册、打赏、皮肤菜单（八套背景 / 背景切换）、鼠标特效 / 樱花飘落 / 禁右键，以及 WordPress 后台设置页与短代码。

## 2. 调研基线

| 对象 | 版本 | 实际阅读的关键文件 |
| --- | --- | --- |
| Sakura | 3.4.0，`0128ba4`（GPLv2+） | `header.php`、`index.php`、`single.php`、`footer.php`、`tpl/content-thumb.php`、`tpl/content-single.php`、`layouts/imgbox.php`、`layouts/feature_v2.php`、`layouts/post-nextprev.php`、`layouts/authorprofile.php`、`inc/theme_plus.php`（`the_headPattern`）、`style.css`（首屏、导航、卡片、横幅、页脚相关段落）、`js/sakura-app.js`、`options.php` |
| obblog | v0.4.0，`e8464ce`，主题 API 2 | `docs/themes.md`、`docs/publishing.md`、`docs/theme-framework-plan.md`、`internal/web/public_theme.go`（`themeData` 模板数据）、`internal/web/theme_resources.go`（资源注入与模块配置）、`internal/web/static/theme-client.mjs`（局部导航）、`internal/web/static/blog.css`、`internal/web/theme.go`（`/theme.css` 调色板）、`internal/web/archive.go`、`internal/web/page_templates.go`、`examples/themes/paper-notes`、`examples/themes/plain-journal` |

## 3. 功能盘点与映射

### 3.1 复刻的核心功能

| Sakura 功能 | 原版实现要点 | obblog 实现 |
| --- | --- | --- |
| 首屏 `#centerbg` + `.focusinfo` | 550px 固定背景图、遮罩滤镜、130px 头像或大字问候、半透明简介、社交图标、背景切换 | `index.html` + `partials/hero.html` + `home.css`；图片、遮罩、问候 / 头像、简介、社交链接均为主题设置；`settings.heroOverlay` 对应原版滤镜 |
| 固定顶栏 `.site-top` | 固定 75px、透明叠在首屏上、滚动 / 悬停变白；二级下拉；`#mo-nav` 移动菜单 | `partials/header.html` + `site.mjs` 切换 `.is-solid`；下拉为 CSS hover / focus-within；移动端用原生 `<details>` |
| 实时搜索 `.search-form--modal` | 弹层输入、防抖请求、结果列表 | 原生 `<dialog id="search-modal">` + `/api/search`（文章和独立页正文索引）；无脚本回退到 `/archives?q=` 表单 |
| 首页公告 `.notice` | 可选公告，长文本 marquee | 设置项 `notice`，仅首页第一页显示；改为可换行的静态公告条（可读性、减少动态效果） |
| 聚焦卡片 `layouts/feature_v2.php` | 三张图卡，悬停显示标题和说明 | 设置项 `featureMode`：`tag`（`queryPosts` 按标签取 3 篇）/ `manual`（最多 3 项重复组）/ `off`；触屏常显文字 |
| Discovery 卡片流 `tpl/content-thumb.php` | 300px 高、图 55% 左右交错、圆角 10px、标题 2 行、摘要 3 行、日期 / 分类 / 字数、加载更多 | `index.html` 服务端渲染 `.sk-card`；`home.mjs` 抓取下一页同款卡片追加；失败保留原分页链接 |
| 文章页 `the_headPattern` + `content-single.php` | 封面横幅 + 标题 + 作者 / 时间 / 阅读数；正文；标签；版权；上下篇双图卡；作者卡 | `post.html`：横幅、目录（`.Headings`）、`.Content`、标签、版权文字、上下篇、作者卡、`relatedPosts` 相关文章；不显示虚构阅读数 |
| 目录 `sidebox.php` + 滚动高亮 | 右侧 TOC 随滚动高亮 | `post.html` `.sk-outline` + `reader.mjs` 滚动监听（`ResizeObserver` + rAF）；窄屏折叠为 `details` |
| 归档 / 分类 / 标签 / 搜索 / 作者 / 404 | `page-archive.php`、`archive.php`、`search.php`、`author.php`、`404.php` | `archive.html`（含筛选与按年折叠）、`search.html`、`404.html`；`.View` 决定标题与空状态 |
| 时间轴 `user/page-timeline.php` | 按年月倒序的时间轴 | `pageTemplates: timeline`（完整布局、`postsPerPage: 20`、`month` 分组） |
| 友链 `page-links.php` | 友链卡片 | `pageTemplates: friends`（`format: friend-links`，读取 `.FriendLinks`） |
| 深色模式 / 字体切换 | 右下角皮肤菜单、Cookie | 顶栏深浅色按钮 + 页脚字体按钮，只写 `localStorage`；配色走 `/theme.css` 变量 |
| 返回顶部、灯箱、代码复制 | `.cd-top`、`click_to_view_image`、`copy_code_block` | `site.mjs` / `reader.mjs`，全部渐进增强 |
| 后台设置页 `options.php` | 几十个选项 | `settings.json` 四组：首屏 / 首页 / 阅读 / 页脚 |

### 3.2 框架能力对照（为什么可行）

- **模板**：Go `html/template`，`index/post/page/archive/search/404` 入口与 `partials/*.html` 共享片段；`page-templates/*.html` 可声明完整布局、分页与独立样式。
- **数据**：`themeData` 已提供 `.Site`、`.Posts`、`.Post`、`.Page`、`.Content`、`.Headings`、`.Archive`、`.Pagination`、`.PreviousPost/.NextPost`、`.Menus`、`.FriendLinks`、`.Slot`、`.Options`，以及 `queryPosts / recentPosts / relatedPosts / randomPosts`。Sakura 需要的展示数据都在其中。
- **设置**：`settings.json` 支持 text / textarea / boolean / number / select / color / url / image / repeater；`publicOptions` 只把前端真正需要的布尔值投给脚本。
- **交互**：`theme.json` 的 `resources` 自动注入样式和模块；`mount({root, signal, config, query, navigate})` 提供每页独立的 `AbortSignal` 与公开查询；`data-ob-page` 内的内容随站内链接局部替换。
- **搜索**：`/api/search` 由核心提供（标题 + 公开正文），主题只做输入防抖、取消旧请求与结果渲染。
- **安全边界**：公开页面只读已发布内容；设置只投影声明字段；图片字段只接受站点图片 / HTTPS / 主题 `assets/` 内位图；模板默认转义。

### 3.3 不复刻的部分与原因

| 原版功能 | 不做的原因 | 替代 |
| --- | --- | --- |
| 评论、阅读数、点赞 / 分享计数 | obblog 当前没有对应的写入型业务服务；主题不能伪造数字 | 不显示；需要时按插件 / 站点服务另行立项 |
| APlayer 音乐播放器、追番、登录 / 注册、打赏 | 依赖第三方接口或账户体系；播放器会跨页常驻，主题模块随 `data-ob-page` 替换 | 不纳入首版 |
| 视频头图（HLS / MP4 背景） | 需要媒体资源与播放器逻辑，收益低 | 首屏用图片 |
| 皮肤菜单（八套背景 / 网格 / 点阵） | 与站点统一配色冲突，设置项膨胀 | 单一首屏图 + 遮罩选项；深色 / 字体偏好保留 |
| 鼠标特效、樱花飘落、禁右键、控制台彩蛋 | 干扰阅读与可访问性 | 不复制；保留 `prefers-reduced-motion` 支持 |
| WordPress 后台选项页、短代码、小工具生态 | 平台差异 | 主题设置 + `.Slot` 小工具 + 独立页模板 |

## 4. 架构与文件清单

主题目录可整体复制到 `<数据目录>/themes/sakura-ob/`。测试、素材生成脚本和截图放在包外。

```text
sakura-ob/
  theme.json                  # API 2：资源、公开选项、菜单、插槽、页面字段、页面模板
  settings.json               # 首屏 / 首页 / 阅读 / 页脚四组设置
  index.html                  # 首页：首屏、公告、聚焦、卡片流、分页
  post.html                   # 文章页：横幅、正文、目录、上下篇、作者、相关
  page.html                   # 独立页：横幅、副标题、正文、目录
  archive.html                # 归档 / 分类 / 标签 / 作者
  search.html                 # 列表筛选结果（/archives?q=）
  404.html                    # 404 + 最近文章
  partials/
    head.html                 # 字符集、视口、favicon、/theme.css、/blog.css
    header.html               # 顶栏、桌面导航、工具按钮、移动端 details 菜单
    hero.html                 # 首页首屏
    features.html             # 聚焦卡片（tag / manual）
    footer.html               # 页脚、回顶、图标 sprite、搜索 / 图片 / 侧栏三个 dialog
    widgets.html              # 小工具渲染（author / recent-posts / tag-cloud / categories / cards）
    pagination.html           # 上一页 / 下一页
    icons.html                # 内联 SVG symbol sprite
  page-templates/
    timeline.html / timeline.md   # 时光轴（完整布局）
    friends.html / friends.md     # 友链（完整布局，friend-links）
  assets/
    base.css                  # 全站：顶栏、横幅、页脚、按钮、dialog、小工具、分页
    home.css                  # 首屏、公告、聚焦、卡片流
    reading.css               # 文章 / 页面：横幅、正文、目录、上下篇、作者、相关
    archive.css               # 归档、搜索、404
    timeline.css / friends.css
    site.mjs                  # 顶栏、菜单、搜索弹层、深浅色、字体、侧栏、回顶
    home.mjs                  # 首页加载更多
    reader.mjs                # 目录高亮、阅读进度、代码复制、灯箱
    images/                   # hero-spring / hero-sea / hero-night / default-cover / avatar / favicon
```

### 资源加载矩阵

| 资源 | 视图 |
| --- | --- |
| `base.css`、`site.mjs` | 全部 |
| `home.css`、`home.mjs` | `index` |
| `reading.css`、`reader.mjs` | `post`、`page`（含时光轴 / 友链完整布局） |
| `archive.css` | `archive`、`category`、`tag`、`search`、`author`、`404` |
| `timeline.css` / `friends.css` | 由对应页面模板的 `style` 注入 |

## 5. 数据与模板契约

- 每个完整文档只有一个 `[data-ob-page]` 容器，包住顶栏、主体、页脚与 dialog；局部导航替换整个容器，模块随之用新的 `AbortSignal` 重新挂载。
- 首页卡片：`[data-post-list]` 内的 `[data-post-card]`；分页：`[data-pagination]`，下一页链接必须带 `rel="next"`。`home.mjs` 只接受 `theme`、`revision`、`view === "index"` 都一致的下一页。
- 文章页：`.article-body` 是正文；`.sk-outline a[href^="#"]` 对应 `{{.Headings}}` 的 `ID`；`[data-progress]` 是进度条；`#photo-modal` 是灯箱。
- 图片回退：列表、横幅、上下篇、相关文章都使用 `or .CoverURL .Options.defaultCover`；默认封面是主题 `assets/images/default-cover.webp`，可在设置中替换或清空（清空后列表卡片回退为无图排版、横幅回退渐变）。
- 空值：`notice`、`bio`、`license`、`footerText` 为空时隐藏或回退到 `.Site` 字段；聚焦标签为空或没有匹配文章时整块不渲染。
- 原版阅读数 / 评论数位置不渲染任何占位数字。

## 6. 主题设置

`settings.json` 的字段全部在后台「主题设置」生成控件，保存后写入发布目录的 `theme-sakura-ob.json`；切换主题不会清空。

| 分组 | 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| 首屏 | `heroImage` | image | `images/hero-spring.webp` | 留空使用渐变 |
| 首屏 | `heroOverlay` | select | `dim` | `dim` 暗色 / `undertint` 浅色 / `none` 无 |
| 首屏 | `greeting` | text | 空 | 填写后代替头像显示大字问候 |
| 首屏 | `avatar` | image | `images/avatar.webp` | 首屏、文章横幅、作者卡共用 |
| 首屏 | `bio` | textarea | 空 | 留空回退 `.Site.Description` |
| 首屏 | `scrollHint` | text | `向下探索` | |
| 首屏 | `social` | repeater(8) | 空 | `label` / `link` / `icon`（9 种内置 SVG 图标） |
| 首页 | `notice` | textarea | 空 | 仅第一页显示 |
| 首页 | `featureTitle` | text | `精选` | |
| 首页 | `featureMode` | select | `tag` | `tag` / `manual` / `off` |
| 首页 | `featureTag` | text | `精选` | 按标签模式；空标签不查询 |
| 首页 | `features` | repeater(3) | 空 | `title` / `description` / `image` / `link` |
| 阅读 | `defaultCover` | image | `images/default-cover.webp` | |
| 阅读 | `showOutline` | boolean | `true` | |
| 阅读 | `showAdjacent` | boolean | `true` | |
| 阅读 | `showRelated` | boolean | `true` | |
| 阅读 | `showAuthor` | boolean | `true` | |
| 阅读 | `license` | text | CC BY-NC-SA 4.0 | 留空隐藏 |
| 阅读 | `copyCode` | boolean | `true` | 公开到前端 |
| 阅读 | `lightbox` | boolean | `true` | 公开到前端 |
| 阅读 | `loadMore` | boolean | `true` | 公开到前端；关闭后只保留普通分页 |
| 页脚 | `footerText` | textarea | 空 | 留空回退 `.Site.Footer` / 站点标题 |
| 页脚 | `showCredit` | boolean | `true` | 主题说明与上游链接 |

`publicOptions` 仅包含 `copyCode`、`lightbox`、`loadMore` 三个布尔值，其余设置只在服务端模板使用。

## 7. 交互设计

三个模块都是 `export function mount({root, signal, config, query})`，所有监听、定时器、观察器都绑定 `signal`，离页即释放。

- **site.mjs（全部视图）**
  - 顶栏：`scrollY > 40` 时加 `.is-solid`；首屏 / 横幅上方保持透明白字。
  - 移动菜单：`<details>` 原生可用；脚本补充点外部、`Escape`、点链接后关闭。
  - 搜索：`[data-search]` 是普通链接（`/archives`），脚本拦截后打开 `<dialog>`；输入 180ms 防抖，取消旧请求；渲染 `/api/search` 的 `title` + `excerpt`；状态文案与失败提示；无脚本 / 失败时仍是 `/archives?q=` 表单。
  - 深浅色：`site → light → dark` 循环，保留站点原始模式（`html.dataset.sakuraSiteMode`），写入 `localStorage["sakura:mode"]`；`button.dataset.modeState` 驱动太阳 / 月亮图标。
  - 字体：`html[data-sakura-font="serif"]` 切换 `--sk-font`；写入 `localStorage["sakura:font"]`。
  - 侧栏抽屉与灯箱：`showModal()`，点遮罩、关闭按钮、`Escape` 关闭。
  - 回顶：滚动超过 400px 显示；点击平滑滚动（减少动态效果时瞬时）。
  - 预览模式（`config.preview`）不读写 `localStorage`。
- **home.mjs（index）**：`config.options.loadMore` 为真时在分页前插入「加载更多」；请求下一页、校验主题版本与视图、复用服务端卡片与分页节点；无下一页移除按钮；失败移除按钮并让原下一页链接走原生跳转。
- **reader.mjs（post / page）**
  - 目录高亮：滚动时把当前标题设为 `.is-active` + `aria-current`；窄屏（< 1100px）默认折叠。
  - 阅读进度：按 `.article-body` 的位置计算 `scaleX`，`ResizeObserver` + rAF。
  - 代码复制：`navigator.clipboard`，不可用时选中代码并提示手动复制。
  - 灯箱：正文图片可点击 / 回车 / 空格打开；关闭后移除 `src`。
- **已知取舍**：局部换页只保存滚动坐标，不重建「加载更多」追加的卡片；返回列表时若已追加多页，需要重新加载。追加卡片不改变地址栏 URL。

## 8. 样式与可访问性

- 颜色全部来自 `/theme.css` 的变量（`--paper`、`--ink`、`--muted`、`--rule`、`--accent-ui`、`--wash`、`--tint` 等），半透明表面用 `color-mix()`；深色模式由框架的 `html[data-theme]` 与 `prefers-color-scheme` 自动切换。
- 文章正文沿用 `/blog.css` 的 `.article-body` 排版（标题、代码、表格、引用、MathML、图片），主题只做阅读栏宽度、横幅、目录、复制按钮等增量样式。
- 断点：`1100px`（目录折叠）、`860px`（顶栏折叠为菜单、首屏变矮）、`768px`（卡片改为上图下文）、`600px`（小屏间距与字号）。
- 动效：头像悬停旋转、卡片图片缩放、聚焦卡悬停渐显、首屏大字 glitch 悬停；`prefers-reduced-motion: reduce` 下全部关闭。
- 语义与键盘：跳转链接、`aria-label`、`aria-current`、可见 `:focus-visible`、`dialog` 原生焦点管理、`details/summary` 折叠。

## 9. 素材与许可

- 上游 Sakura 为 GPLv2+；本主题**没有复制**上游 PHP、CSS、JS 或图片文件，只按公开的设计语言重新实现模板与样式。主题内的 SVG 图标为手写路径，首屏 / 封面 / 头像 / favicon 由 `tools/gen_images.py` 用 Pillow 程序化绘制（原创、可重复生成）。
- 不热链上游 CDN、头像、字体或图床；不复制原作者身份、社交账号与文章授权声明。
- 页脚可关闭的「设计致敬 Sakura」链接指向上游仓库，仅作署名。

## 10. 验收与测试

### 10.1 集成测试（不改 obblog 仓库）

```bash
tests/fixture/run.sh                 # 通过 go test -overlay 注入 internal/web 集成测试
SAKURA_SERVE=1 tests/fixture/run.sh  # 保留一个临时站点用于浏览器验收
```

覆盖：24 篇文章（含置顶、封面、无封面长标题、标签 / 分类、私密字段与注释）、主题设置草稿预览与保存、主题启用 / 切换、首页第一页与第二页、文章页（目录 / 表格 / 代码 / 公式 / 相邻 / 相关 / 作者 / 版权）、归档与筛选、搜索页、作者页、时光轴（分页）、友链、独立页字段、404 状态、`/api/search`、封面媒体、手动聚焦卡片、下线文章后列表 / 搜索 / 相邻文章 / 原地址全部移除。

### 10.2 浏览器验收（Playwright）

`tests/browser/verify.py` 在 1440×900 与 390×844 两个视口截图并验证：无横向溢出、顶栏滚动变实、移动菜单、搜索弹层（结果 / 无结果 / 失败）、深浅色与字体偏好持久化、加载更多追加卡片、灯箱、代码复制按钮、局部导航前进后退、404、时光轴与友链页面。

截图输出到 `docs/screenshots/`。

### 10.3 验收结果

2026-12-20：`TestSakuraOB` 通过。Playwright Chromium 在站点默认 CSP 下完成桌面与移动端模拟验收，0 项失败，生成 27 张[截图](screenshots/)。另验证了禁用脚本后的分页与归档搜索、搜索中断后重开、搜索响应异常保留关键词、分页内容异常回退到原生链接。未覆盖 Firefox、Safari 或移动真机，也未做与原版逐像素对比。

复测时，在第二个终端将临时站点输出的 `SAKURA_URL` 和 `SAKURA_POST` 两行按原值导出后运行 `python3 tests/browser/verify.py`（需 Playwright 和 Chromium）。文章地址支持完整 URL 和站内路径。

安装：将 `sakura-ob.zip` 解压到 obblog 数据目录下的 `themes/`，确认 `themes/sakura-ob/theme.json` 存在，然后在后台预览、启用。
