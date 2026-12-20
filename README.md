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
unzip sakura-ob-v1.0.0.zip
podman exec obblog mkdir -p /data/themes
tar cf - sakura-ob | podman exec -i obblog tar xf - -C /data/themes
```

## 首次配置

在「主题设置」中填写简介、社交链接和公告。精选区默认显示带「精选」标签的文章，也可以改为手动配置最多三张卡片。时光轴与友链需新建独立页，选择相应模板并发布，再添加到导航菜单。演示截图使用测试内容，安装包不含文章或站点数据。

## 开发

主题源码位于 [sakura-ob/](sakura-ob/)。将 obblog 仓库放在本仓库同级目录，或通过 `OBBLOG_DIR` 指定路径。准备好 Go 依赖后执行 `tests/fixture/run.sh`。浏览器验收需 Python、Playwright 和 Chromium，详见[测试说明](docs/DESIGN.md#10-验收与测试)。插画生成脚本 [gen_images.py](tools/gen_images.py) 依赖 Pillow 和 NumPy，仅重新生成图片时需要。
