# Sakura OB · 花信

为 [obblog](https://github.com/neko205-mx/obblog) 主题 API 2 独立实现的中文博客主题，设计致敬 [Sakura](https://github.com/mashirozx/sakura)。无需 WordPress 或前端构建工具。

[下载最新安装包](https://github.com/neko205-mx/sakura-ob/releases/latest) · [设计与测试](docs/DESIGN.md) · [更多截图](docs/screenshots/)

![首页](docs/screenshots/desktop-home.png)

## 功能

- 全屏首图、头像或大字问候、社交链接、公告、精选推荐和交错文章卡片。
- 实时搜索、加载更多、深浅色与字体偏好。禁用脚本仍可阅读、分页和使用归档搜索。
- 文章目录、阅读进度、图片灯箱、代码复制、相邻文章与相关推荐。
- 归档、时光轴、友情链接，以及侧栏、文章底部和页脚小工具区域。

| 阅读页 | 归档 |
| --- | --- |
| ![阅读](docs/screenshots/desktop-post.png) | ![归档](docs/screenshots/desktop-archive.png) |

## 安装

推荐使用 **obblog v0.4.1 或更新的 API 2 兼容版本**。v0.4.1 已修复[局部导航样式闪烁](https://github.com/neko205-mx/obblog/issues/1)。

1. 在 Releases 下载 `sakura-ob-v版本号.zip`，不要下载 GitHub 自动生成的 Source code。
2. 解压至 obblog 数据目录的 `themes/` 下，确保结构为 `themes/sakura-ob/theme.json`，且服务用户有读取权限。
3. 打开「后台 → 外观 → 博客主题」，选择「Sakura OB · 花信」，预览后启用。回退时切换回原主题即可。

### Podman 示例

在下载目录执行，容器名按实际情况调整。更新前请先备份旧主题目录。

```sh
unzip sakura-ob-v1.2.0.zip
podman exec obblog mkdir -p /data/themes
tar cf - sakura-ob | podman exec -i obblog tar xf - -C /data/themes
```

## 首次配置

在「主题设置」中填写简介、社交链接和公告。精选区默认显示带「精选」标签的文章，也可以改为手动配置最多三张卡片。时光轴与友链需新建独立页，选择相应模板并发布，再添加到导航菜单。演示截图使用测试内容，安装包不含文章或站点数据。

## v1.2.0 外观与文章互动

| 外观设置 | 连续灯箱 |
| --- | --- |
| ![外观](docs/screenshots/desktop-appearance.png) | ![灯箱](docs/screenshots/desktop-lightbox.png) |

点击右下角调节按钮或在手机菜单选择「外观设置」。八种背景、字号、字体、沉浸阅读、动画和樱花偏好保存在访客本地。樱花默认关闭，站长可在「访客外观」中停用。工具箱关闭后，顶栏配色和页脚字体按钮仍可用。

文章下方可以复制链接、Markdown 或使用设备支持的系统分享。赞赏区需在「分享与赞赏」开启，并至少配置一个二维码图片或赞助链接，不处理交易。使用系统分享需浏览器支持，剪贴板不可用时会显示可手动复制的文本。

[移动工具箱预览](docs/screenshots/mobile-appearance.png) · [赞赏示例（非收款码）](docs/screenshots/desktop-actions.png)

## v1.1.0 配置与升级

- 首页宽度默认改为 800px；原版用户若想保留宽屏效果，请在首页设置选择 1060px。还可选 920px、卡片图片方向、入场动效以及 75/60px 桌面顶栏。
- 首屏默认仍用固定图。选「图库 · 顺序」或「图库 · 随机」，添加至少两张桌面图即可切换；可为各张设置移动图。自动轮播默认关闭。点阵、网格等遮罩可调强度。
- 文章封面优先用文章自己的图片。自动模式复用内置的四张图，为无封面文章按 ID 稳定选图；旧自定义默认图或留空的配置不变。选「仅用默认封面」可关闭分配。改变图库顺序或数量会改变分配。
- 移动导航支持侧滑关闭、子菜单及搜索。关闭脚本后仍可用原生菜单。

[更新记录](CHANGELOG.md) · [开发计划](docs/ROADMAP.md) · [移动菜单预览](docs/screenshots/mobile-menu.png)

## 开发

主题源码位于 [sakura-ob/](sakura-ob/)。将 obblog 仓库放在本仓库同级目录，或通过 `OBBLOG_DIR` 指定路径。安装 Playwright 和 Chromium 后可执行 `python3 tests/run.py` 一键验收。只跑 Go 集成测试时，准备好 Go 依赖后执行 `tests/fixture/run.sh`。浏览器验收需 Python、Playwright 和 Chromium，详见[测试说明](docs/DESIGN.md#10-验收与测试)。插画生成脚本 [gen_images.py](tools/gen_images.py) 依赖 Pillow 和 NumPy，仅重新生成图片时需要。
