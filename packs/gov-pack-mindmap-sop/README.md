# gov-pack-mindmap-sop · 思维导图 SOP

官制核心包的官方衍生包之一，收一套纯原创的需求／PRD 脑图工序：

| 文件 | 管什么 |
|---|---|
| `SKILL.md` | 第 0–5 步：开工四问 → 读素材分事实／推断／待核实 → 写大纲并过内容自查 → 生成三件套 → XMind 实测 → 交付、调整与回读 |
| `references/structure-rules.md` | 骨架怎么搭、节点怎么写、外框／概要／联系线怎么用、好坏对照 |
| `references/checklist.md` | 验收清单（内容、大纲、生成、实测、预览图、回读、交付闸） |
| `assets/*-template.md` | 需求脑图与 PRD 脑图的大纲空白模板 |
| `scripts/build_xmind.py` | 大纲 → .xmind（三种布局，带外框、概要、联系线） |
| `scripts/render_png.py` | 大纲 → PNG 预览图 |
| `scripts/xmind_open_check.py` | 在 XMind 里实际打开副本并截图（仅 Windows） |
| `scripts/xmind_to_outline.py` | .xmind → 大纲（逆操作，改过的图读回） |

| 项 | 内容 |
|---|---|
| 官制环节 | 工部牵头（脚本生成与实测），礼部介入（大纲成文） |
| 外部依赖 | Python 3.11+；可选：Pillow（预览图与实测）、pywin32（实测，仅 Windows）、XMind 桌面端（实测）、中文字体 |
| 体检脚本 | 有（`doctor.py`） |
| 验收目录 | `_核验/` |

没装 XMind 时只做大纲、.xmind 与预览图，跳过实测并在交付说明里写明。

## 安装

```bash
python install.py install --pack mindmap-sop --target <claude|zcode|antigravity>
```

或克隆仓库后把 `packs/gov-pack-mindmap-sop/` 拖进宿主的插件目录；非插件系宿主用同一条 `install.py` 降级投递。

## 用法

用户说「做思维导图／脑图／导图／xmind」「把需求（或 PRD、会议内容）整理成脑图」，或丢来会议录音、需求文档要梳理结构时，加载 `mindmap-sop`。

脚本直接用：

```bash
python -X utf8 scripts/build_xmind.py <大纲.md> <输出>.xmind --layout logic-right
python -X utf8 scripts/render_png.py <大纲.md> <输出>.png
python -X utf8 scripts/xmind_open_check.py <输出>.xmind
python -X utf8 scripts/xmind_to_outline.py <改过的.xmind> <新大纲.md>
```

XMind 装在非常见位置时，把环境变量 `XMIND_EXE` 指到可执行文件；中文字体找不到时用 `MINDMAP_FONT`（常规）与 `MINDMAP_FONT_BOLD`（粗体）指定字体文件。

## 体检

```bash
python -X utf8 doctor.py --json
```

只读探测，缺可选依赖报黄牌、不崩溃。
