# gov-pack-ui-prototype · UI 原型 SOP

官制核心包的官方衍生包之一，收一套纯原创的高保真原型工序：

| 文件 | 管什么 |
|---|---|
| `SKILL.md` | 第 0–5 步：开工四问 → 设计类技能盘点 → 基因提取（有基线逐项抄，没有基线先找品牌资产再自定） → 单文件 HTML 制作 → 核验脚本验收 → 交付说明 |
| `references/aesthetic-dna.md` | 界面审美口径：参照物分析、四条共同 DNA、AI 味负面清单 |
| `assets/design-md-template.md` | 基因提取的空白表 |
| `scripts/check_prototype.py` | 按「语言 × 页面 × 画幅」截图，量几何，收集报错与外部请求，可选代取设计审计脚本的必改项 |

| 项 | 内容 |
|---|---|
| 官制环节 | 工部牵头（原型制作与核验），礼部介入（审美口径） |
| 外部依赖 | Python 3.11+；核验脚本需要 Playwright 与配套 Chromium。宿主提供的设计类技能、审计脚本、浏览器工具都是可选项，没有就在交付说明里写明未跑 |
| 体检脚本 | 有（`doctor.py`） |
| 验收目录 | `_核验/` |

本包不绑任何具体的设计类技能：装了官方 `design` 或第三方前端审美技能就按它的硬规则与清单做，没装则按 `SKILL.md` 的「通用界面底线」自查。

## 安装

```bash
python install.py install --pack ui-prototype --target <claude|zcode|antigravity>
```

或克隆仓库后把 `packs/gov-pack-ui-prototype/` 拖进宿主的插件目录；非插件系宿主用同一条 `install.py` 降级投递。

## 用法

用户说「画原型／做个原型／出个高保真／重画这一页／给原型加个页面／出一版 UI」，或丢来需求要出可点的界面时，加载 `ui-prototype-sop`。

核验脚本直接用：

```bash
python -X utf8 scripts/check_prototype.py <原型.html> <截图目录> --lang zh --lang en --page schedule --size 390x844
```

单屏页加 `--no-scroll`；要代取某个设计技能的必改项时加 `--design-audit <该技能目录>`（里面有 `scripts/audit-page.js`）。缺 Chromium 时运行 `python -m playwright install chromium`。

## 体检

```bash
python -X utf8 doctor.py --json
```

只读探测，缺可选依赖报黄牌、不崩溃。
