# Pixiv 艺术馆 Windows 合一版 v2.1

v2.1 在 **Pixiv 艺术馆 Windows v2.0** 的基础上新增：
- **登录检查「中断检查」按钮**：侧边栏账号卡、设置页与登录窗口顶栏在检查登录期间同步显示红色「中断检查」按钮，一键立即停止网络等待与超时计时。
- **作者多图壁纸滑动浏览**：作品预览画布支持未缩放时鼠标左右拖拽滑动与滚轮/触控板切页，多图作品下方自动显示横向缩略图胶片条并预加载相邻原图。

v2.0/v2.1 在保留 **PixivBatchBookmark 合一版 v1.1** 全部批量收藏能力（快速公开/私密收藏、串行核验与恢复、原 WPF 旧版一键切换）的基础上，完整升级为 **Pixiv 艺术馆 Windows 桌面版**：

- **现代磨砂玻璃桌面界面**：左侧 210px 磨砂侧边栏导航一键切换「批量收藏 / 艺术馆首页 / 我的收藏 / 全站搜索 / 外观与设置」，主工作区采用当前壁纸实时生成的柔光氛围底色（Mica 风格），彻底避免竖图裁切干扰；点击「沉浸预览 / 看看兽娘麻麻˃ 𖥦 ˂ 」可完整无裁切欣赏整张壁纸。
- **艺术馆首页与壁纸空间**：大画幅壁纸展示卡（竖图自动柔化补边完整展示）、实时亮度/模糊/遮罩调色台、壁纸环境动态取色（自动 4.5:1 对比度校正）、定时自动轮换（15 分钟 / 1 小时 / 6 小时 / 每天）以及本地壁纸历史管理（最多 16 条，支持单删、收藏到 Pixiv、一键切换与清空）。
- **我的收藏（插画 + 小说）**：直接复用本机 Chromium 登录会话与代理，支持公开/私密收藏与标签/本人收藏链接筛选、已加载内搜索与排序、影院级多图原图预览（支持 `Ctrl+滚轮` 缩放、方向键翻页、设为壁纸、取消收藏、一键加入批量队列）。
- **全站多模式搜索**：
  - **壁纸标签联想与搜索**：输入防抖联想、90 秒短时缓存、多标签精确 AND（最多 10 个标签）与自由词模糊搜索，竖屏高清优先排序；
  - **作者模糊搜索与作者主页**：浏览作者头像、简介、全部公开静态插画与小说；
  - **小说搜索与长文阅读器**：支持 Ruby 注音、章节标题、分页与插图标记格式化、字号调节与直接收藏/取消收藏。
- **外观与材质主题**：支持「纸艺浅色 / 深色石墨 / 白雾玻璃」三套材质主题与动态壁纸强调色，并继续完整保留顶栏悬浮胶囊中的「切换到旧版（原 WPF）」「切换壁纸」「看看兽娘麻麻˃ 𖥦 ˂ 」沉浸展示模式。

## v1.1 继承说明与架构

将原 [WPF 旧项目](https://github.com/37f/PixivBatchBookmark-Windows-old) 完整接入本 PySide6 新项目。
**一个完整程序包、一个启动入口，默认打开新版。** 点击新版顶栏的“切换到旧版”，
显示原 WPF 界面；点击旧版顶栏的“换回新版”，恢复新版。

两个版本保留各自的功能、输入、结果、日志、壁纸及登录状态，反复切换复用窗口。
纯壁纸模式仍可切换。任务正在执行或暂停时，切换按钮暂时禁用；完成或停止后恢复。
切换启动过程中不能开始另一项任务。关闭任一主窗口会正常退出整个合一版。

旧版源码、原始资源、测试与第三方许可位于 `legacy/`，没有把旧界面重新仿写成 Qt。
Qt 与 WPF 使用独立进程协调显示，发布包内包含旧版自包含运行时。
**两个版本的浏览器登录配置各自保存，首次使用可能需要分别登录一次。**
新版代理设置只影响新版，旧版仍使用 Windows 系统代理。

## 合一版构建与下载

- [v2.1 Windows x64 完整便携包](https://github.com/37f/PixivBatchBookmark-Windows/releases/download/v2.1/PixivBatchBookmark_Unified_v2.1_win-x64.zip)
- [v2.1 完整源码](https://github.com/37f/PixivBatchBookmark-Windows/releases/download/v2.1/PixivBatchBookmark_Unified_v2.1_source.zip)
- [发布说明与校验文件](https://github.com/37f/PixivBatchBookmark-Windows/releases/tag/v2.1)

原发布编号 `v1.1.0` 已调整为 `v1.0`，保留原始构建附件；本次快速收藏更新编号为 `v1.1`。

GitHub Actions 的 [Unified Windows build](https://github.com/37f/PixivBatchBookmark-Windows/actions/workflows/build-windows.yml)
会编译、测试并生成 `PixivBatchBookmark-Unified-win-x64` artifact。
下载后解压外层 artifact ZIP，再解压里面的便携 ZIP，运行外层
`PixivBatchBookmark.exe`；请保留 `_internal/` 和 `legacy/` 完整目录。
发布包运行无需安装 Python 或 .NET SDK；旧版登录需要 Edge WebView2 Runtime。

源码构建需要 **Windows x64、Python 3.12 x64、.NET 10 SDK**：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -RunUiSmoke
```

或双击 `build.bat`。输出：

```text
dist/PixivBatchBookmark/PixivBatchBookmark.exe  # 统一入口
dist/PixivBatchBookmark/_internal/            # 新版 Qt/Python 运行文件
dist/PixivBatchBookmark/legacy/               # 原旧版与完整 .NET 运行文件
dist/PixivBatchBookmark_Unified_v2.1_win-x64.zip
```

源码运行双击 `run.bat`：首次安装 Python 依赖，并测试/构建旧版，再启动新版。
仅运行 `python main.py --offline` 可以查看新版；切换到旧版仍须事先构建 `legacy/dist/win-x64/`。
集成说明见 [legacy/INTEGRATION.md](legacy/INTEGRATION.md)。

## 以下为原 PySide6 v1.0.2 功能及发布记录

Windows 10/11 x64 桌面程序，用于从文本提取 Pixiv 作品 ID，并批量收藏、切换公开/私密或取消收藏。

主题背景使用用户提供的**狐耳女孩秋叶竖图**和**粉发兔耳女孩竖图**，软件图标使用用户提供的**小女孩方图**。原图、PNG 图标和多尺寸 Windows ICO 已随项目提供。

## 下载与界面预览

- [Windows x64 完整程序包](https://github.com/37f/PixivBatchBookmark-PySide6/releases/download/v1.0.2/PixivBatchBookmark_PySide6_v1.0.2_win-x64.zip)
- [完整源码与构建脚本](https://github.com/37f/PixivBatchBookmark-PySide6/releases/download/v1.0.2/PixivBatchBookmark_PySide6_v1.0.2_source.zip)
- [版本说明和 SHA-256 校验文件](https://github.com/37f/PixivBatchBookmark-PySide6/releases/tag/v1.0.2)

本仓库新版界面为 Python / PySide6 实现；v1.0（原发布编号 v1.1.0）已整合原 WPF Windows 版。

![主界面预览](docs/UI-preview.png)

截图中的账号和操作结果来自本地测试，不代表真实 Pixiv 账号收藏。

## 壁纸与展示模式

v1.0.2 新增粉发兔耳女孩壁纸。点击右上角“切换壁纸”，即可在两张壁纸之间切换；在操作界面和纯壁纸模式中都能使用，登录页同步更新。程序记住上次的壁纸选择，首次运行仍使用原狐耳女孩背景。

右上角的“看看兽娘麻麻˃ 𖥦 ˂ ”按钮会隐藏登录、输入、操作、结果和日志区域，完整展示背景壁纸。右上角保留“切换壁纸”，展示按钮变为“再见兽娘麻麻⊙﹏⊙”，再次点击恢复操作界面，壁纸重新作为底层背景。

展示模式仅作用于程序窗口内部。输入、解析出的 ID、收藏模式、结果和日志均保留；已经开始的任务继续运行，切换展示模式不会自动暂停任务。

![新增粉发兔耳壁纸](docs/pink-wallpaper-preview.png)

![狐耳女孩壁纸](docs/wallpaper-preview.png)

## 功能

- 内置 Chromium 登录 Pixiv 官方网站；独立浏览器配置保存登录会话。
- 解析纯 ID 列表、作品链接、`pixiv id：97003966` 混合文本；去重并保持顺序。
- 支持插画、漫画和动图；用户链接和小说链接不会误当作作品。
- 批量公开/私密收藏：未收藏则添加，同模式跳过，模式不同则先取消再重建。
- 新旧版均提供快速公开/私密收藏：自动解析当前输入，点击后立即执行，无开始确认弹窗。
- 转换前读取原收藏标签及备注；所需字段读取失败保留原收藏；重建失败尽力恢复原收藏。
- 批量取消输入列表中的收藏，并重新查询确认。
- 串行处理、暂停/继续、停止；当前作品的转换/核验/恢复完成后再暂停或停止。
- 实时日志、成功/跳过/失败统计、结果 CSV 导出与日志保存。
- 剪贴板粘贴、TXT 导入或拖入（UTF-8、UTF-16、GB18030）。
- HTTP/SOCKS5 本机代理设置，保存后重启生效。

## 直接运行已构建版本

如果使用同批交付的 Windows 程序包，先解压，双击文件夹中的 `PixivBatchBookmark.exe`。**请保留整个文件夹和 `_internal` 子目录**，不能只拷贝 EXE。程序包已包含 Python、Qt 和 Chromium。

## 从源码运行

安装 Python **3.12 x64** 和 **.NET 10 SDK**，建议启用 Python Launcher。进入项目目录，双击 `run.bat`。首次运行创建 `.venv`、安装 PySide6 并构建旧版。

PowerShell 方式：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

只想检查界面和解析，不在启动时连接 Pixiv：

```powershell
.\.venv\Scripts\python.exe main.py --offline
```

## 使用流程

1. 如果需要代理，点击右上角“代理设置”，填入实际端口，例如 `http://127.0.0.1:7890` 或 `socks5://127.0.0.1:1080`。重启软件。
2. 点击“登录 Pixiv”，在官方网页中完成账号登录。验证码或二次验证需要手动完成。
3. 登录后点击“返回首页并检查”。主窗口显示“已登录：用户名”后即可执行任务。
4. 粘贴作品 ID/链接或导入 TXT，点击“解析 ID”。
5. 点击“快速公开收藏”或“快速私密收藏”直接开始，也可选择模式后使用原来的“开始批量收藏”。新版普通收藏与取消操作仍会弹出确认；快捷收藏不弹开始确认。需要移除时点击“批量取消收藏”。
6. 在日志和结果表中查看每个作品的核验结果；需要时导出结果/保存日志。

示例输入：

```text
97003966
103816477
TapTap
今日は冷えますねっ…-pixiv id：103816477
https://www.pixiv.net/artworks/97720788
```

结果为 `97003966`、`103816477`、`97720788`。

无标记的数字只在整行是数字列表时识别。标题、日期、作者编号等任意文本中的数字不会自动抽取；这类文本请加上 `pixiv id：` 标记。

## 收藏转换与错误处理

| 原状态 | 目标操作 | 行为 |
|---|---|---|
| 未收藏 | 公开/私密收藏 | 添加并核验 |
| 已公开 | 公开收藏 | 跳过 |
| 已私密 | 私密收藏 | 跳过 |
| 已公开 | 私密收藏 | 读取原元数据 → 取消并核验 → 私密重建并核验 |
| 已私密 | 公开收藏 | 读取原元数据 → 取消并核验 → 公开重建并核验 |
| 已收藏 | 取消收藏 | 取消并核验 |
| 未收藏 | 取消收藏 | 跳过 |

每次网络请求默认间隔 1.2 秒，无并发写入。请求失败不会盲目重复发送：写入响应丢失时先查询作品状态。转换重建失败时尝试按原模式、原标签和备注恢复，并把结果写入日志。备注或标签字段未能读取时，程序记录转换失败并保留原收藏。

**先取消再重建会改变收藏 ID 和收藏时间。**恢复依赖服务器可访问，无法保证在断网、登录失效或作品删除时恢复成功；“需人工检查”表示程序无法确认当前状态，会停止后续作品。结果导出包含停止后尚未处理的作品。

Pixiv HTTP 401/403/429、未知响应结构或无法确认的写入状态会停止队列。请检查登录、网络、网页验证和该作品状态后再处理未完成列表。

## 登录与文件位置

用户数据保存在：

```text
%LOCALAPPDATA%\PixivBatchBookmark\
├── settings.json   # 代理、请求间隔及壁纸选择
├── browser\       # Chromium 登录 Cookie 与网页存储
├── cache\         # 浏览器缓存
└── app.lock        # 同时仅运行一个实例，保护共享登录配置
```

账号密码直接输入 Pixiv 官方网页。程序不会把密码、Cookie 或 CSRF token 写到源码、结果 CSV 或任务日志。登录 Cookie 仍属于敏感的本机浏览器数据，请勿把用户数据目录混入源码包。主界面的“清除登录”用于删除此配置的 Cookie。

## Windows 构建

合一版请双击 `build.bat` 或运行上方 `build.ps1`。下面仅是原新版 Qt 的手动构建步骤，独立执行不会包含旧版：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe scripts\prepare_resources.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean PixivBatchBookmark.spec
```

输出：

```text
dist\PixivBatchBookmark\PixivBatchBookmark.exe
dist\PixivBatchBookmark\_internal\...
```

采用 PyInstaller 单目录构建，使 Chromium 辅助程序和资源路径可直接分发。构建参数依据 [PyInstaller 官方说明](https://pyinstaller.org/en/stable/usage.html)。持久化浏览器配置依据 [Qt WebEngineProfile 官方文档](https://doc.qt.io/qtforpython-6/PySide6/QtWebEngineCore/QWebEngineProfile.html)。

## 项目结构

```text
PixivBatchBookmark_Windows/
├── main.py                         # 程序入口、单实例、代理
├── app_config.py                   # 资源与本机设置
├── pixiv/
│   ├── parser.py                   # 作品 ID 提取
│   ├── bookmark.py                 # 收藏业务与失败恢复
│   └── browser.py                  # 登录会话与异步浏览器请求
├── ui/
│   ├── window.py                   # 主界面、登录窗口、导入导出
│   └── controller.py               # 串行任务调度
├── resources/
│   ├── originals/                  # 两份原图
│   ├── background.png
│   ├── background_pink.jpg
│   ├── icon.png
│   ├── icon.ico
│   └── bridge.js                   # 隔离 JavaScript 请求桥
├── tests/
│   ├── test_parser.py
│   ├── test_bookmark.py
│   └── qt_smoke.py                 # 本地 HTTP + 真实 Chromium 集成验证
├── scripts/prepare_resources.py
├── docs/
├── requirements.txt
├── requirements-build.txt
├── PixivBatchBookmark.spec
├── run.bat
└── build.bat
```

## 验证与接口兼容范围

核心测试不需要 Qt 或网络；Chromium 集成验证连接本机 HTTP fixture，**不操作真实 Pixiv 账号**：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tests\qt_smoke.py
.\.venv\Scripts\python.exe tests\cookie_roundtrip.py
```

`cookie_roundtrip.py` 使用独立本机测试服务，验证 HttpOnly 会话 Cookie 在两个进程正常退出/启动之间的保存。实际交付验证见 [docs/VERIFICATION.md](docs/VERIFICATION.md)。界面截图中的“离线测试账号”和操作结果来自本地 fixture。

程序使用 Pixiv 网页端 AJAX 接口，这些接口及登录页结构可能变化。本次核对了开源客户端作者的 [API 实现](https://github.com/xuejianxianzun/PixivBatchDownloader/blob/master/src/ts/API.ts) 和 [页面登录数据解析实现](https://github.com/ppixiv/ppixiv/blob/master/web/vview/sites/pixiv/site-pixiv.js)；未取得原 Android v0.1.5 源码，Windows 项目按本次列出的行为独立实现。真实账号登录、验证码流程和线上收藏修改未在本次交付中验证，首次使用建议先用少量作品确认。
