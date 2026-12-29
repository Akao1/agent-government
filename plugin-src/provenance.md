# 衍生包来源与去敏映射（provenance）

四个官方衍生包都源自作者本人维护、逐份核实过的纯原创技能。收入仓库前做了去敏通用化：不写本机路径、账户名、昵称与私人项目名；**不收任何第三方技能、品牌库本体或其文件**，外部依赖只在说明与 `doctor.py` 里标为可选。本文件是构建的旁证，不进任何包。

| 衍生包 | 源技能 | 收了什么 | 去掉了什么 | 改了什么 |
|---|---|---|---|---|
| `gov-pack-agent-spec` | `agent-behavior-spec` | `SKILL.md` 全文 | 无 | 无（逐字节同源） |
| `gov-pack-prose-craft` | `novel-writing` 的去 AI 味配额部分 → `novel-de-ai`；`xhs-emotion-copy` → `xhs-seven-beat` | 句式配额、视角与杂质纪律、意象与节奏、史实纪律；七拍成稿法、标题句式、文笔四抓手、引用白名单 | 项目私径与双轨路由段；针对作者的称呼；站外博主的样本拆解文件（转述他人内容，不收） | ④机械自检由两个脚本改为逐条清单；⑥导出改为手工格式说明。附带的 `ai-flavor-examples.md` 保留八类病灶的正反例结构，但例句一律改为架空化名与通用场景、逐句重写，不含任何成稿原句与专有人名、朝代地名（`tests/` 有用例守着）；`标题库与句式.md` 原样收入 |
| `gov-pack-mindmap-sop` | `mindmap-sop` v1.1 | 五步 SOP、结构规则、验收清单、两份大纲模板、四个脚本 | 本机解释器路径、本地转写模型私径、坑表与共用区登记、针对作者的称呼 | `build_xmind.py` 逐字节同源；`render_png.py` 字体候选改为系统目录探测＋环境变量 `MINDMAP_FONT` / `MINDMAP_FONT_BOLD`；`xmind_open_check.py` 三个本机路径改为环境变量 `XMIND_EXE` / `MINDMAP_CHECK_DIR` 与常见安装位置探测；`xmind_to_outline.py`、`checklist.md` 称呼改为"用户"；`SKILL.md` 升 v1.2 通用版，录音转写改为通用口径。新增 `doctor.py` |
| `gov-pack-ui-prototype` | `ui-prototype-sop` v2.3.0 | 六阶段 SOP、`aesthetic-dna.md`、`design-md-template.md`、`check_prototype.py` | 第三方设计技能的具名依赖与物理路径、品牌设计参考库、依赖第三方工具链的渲染包装脚本、针对作者的称呼 | `SKILL.md` 升 v2.4.0 通用版：设计类技能改为"宿主提供则用、没有就写明"，并沉淀一份不依赖任何技能的"通用界面底线"；`check_prototype.py` 去掉写死的审计脚本位置（只认 `--design-audit <目录>`）与解释器提示里的本机路径；`aesthetic-dna.md` 去称呼。新增 `doctor.py` |

## 版权与去敏自查口径

- 第三方技能名（hallmark、design-taste-frontend、story-*、prose-mechanics、reader-sim 等）不得出现在任何衍生包里——`tests/test_plugin_bundle.py` 的 `GP10Packs` 逐文件断言。
- 任意盘符路径、邮箱、手机号不得出现——同一组用例按发版门禁同一条正则断言；发版前另由发布门禁做全仓扫描。
- 引用要可考、模拟不写成真实经历：`xhs-seven-beat` 的引用白名单只收可查原句；样例里的赞数为公开页面可见数字。

## 命名说明

执行单的目录树把衍生包目录写作 `packs/pack-<名>/`，而清单名是 `gov-pack-<名>`。ZCode 要求插件目录名与清单 `name` 完全一致，否则拖入后不被识别，所以仓库统一用 `packs/gov-pack-<名>/`（目录名＝清单名），`install.py --pack` 同时接受短名、`pack-短名`、`gov-pack-短名` 三种写法。
