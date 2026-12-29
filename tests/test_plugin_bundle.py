# -*- coding: utf-8 -*-
"""GP-01～GP-04、GP-10、GP-13：同源构建、三端清单、常驻瘦规则、技能元数据、衍生包去敏与脚本烟雾、发行压缩包。

在仓库根运行：python -X utf8 -B -m unittest discover -s tests -t tests -p "test_*.py"
只读仓库本身；所有写入都在临时目录，跑完仓库里不多出任何文件。
衍生包脚本从仓库里已提交的 packs/ 产物起跑（--check 另有一条用例保证产物与构建结果逐字节一致）。"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-X", "utf8", "-B"]
BUILDER = REPO / "tools" / "build_plugin.py"
SUBSET = ["plugin-src", "docs", "templates", "reference", "tools", "plugins", "packs"]
CORE_SKILLS = {"gov-init", "gov-triage", "gov-workflow", "gov-wiki", "gov-audit"}
BAD_IN_ZIP = re.compile(r"(__pycache__|\.pyc$|\.DS_Store$)")


def load_builder():
    spec = importlib.util.spec_from_file_location("build_plugin", str(BUILDER))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load_builder()
CORE_META, CORE_TREE, PACKS, UNKNOWN, DUPES = B.build_all()
PACKAGES = [(B.CORE_DIR, CORE_TREE, True)] + [(name, tree, False) for name, (_, tree) in PACKS.items()]


def run_builder(*args, cwd=None):
    proc = subprocess.run(PY + [str(BUILDER)] + list(args), cwd=str(cwd or REPO),
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


def snapshot(root):
    """目录 → {相对路径: 字节}。跳过安全钩子的状态缓存与 Python 运行缓存。"""
    out = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and not set(path.parts) & {"__pycache__", ".mimosa"}:
            out[path.relative_to(root).as_posix()] = path.read_bytes()
    return out


def diff_trees(a, b):
    """两棵 {路径: 字节} 树的不同之处：只报路径，不渲染字节内容（assertEqual 直接比大字典会慢到像卡死）。"""
    missing = sorted(set(a) - set(b))
    extra = sorted(set(b) - set(a))
    changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    return missing, extra, changed


def copy_repo_subset(dest):
    for name in SUBSET:
        src = REPO / name
        if src.exists():
            shutil.copytree(str(src), str(Path(dest) / name),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".mimosa"))


# ---------- GP-01 同源无分叉构建 ----------

class GP01Build(unittest.TestCase):
    def test_check_passes_on_committed_products(self):
        code, out = run_builder("--check")
        self.assertEqual(code, 0, out)
        self.assertIn("一致", out)

    def test_rebuild_is_idempotent_and_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "a", Path(tmp) / "b"
            code, out = run_builder("--out-root", str(first))
            self.assertEqual(code, 0, out)
            snap1 = snapshot(first)
            code, out = run_builder("--out-root", str(first))
            self.assertEqual(code, 0, out)
            self.assertIn("实际写入 0", out, "第二次构建不该再写任何文件")
            self.assertEqual(diff_trees(snap1, snapshot(first)), ([], [], []), "重建改动了产物")
            code, out = run_builder("--out-root", str(second))
            self.assertEqual(code, 0, out)
            self.assertEqual(diff_trees(snap1, snapshot(second)), ([], [], []), "两次独立构建的产物应逐字节相同")
            prefix = "plugins/" + B.CORE_DIR + "/"
            disk = {k[len(B.CORE_DIR) + 1:]: v for k, v in snapshot(REPO / B.PLUGIN_OUT).items()
                    if k.startswith(B.CORE_DIR + "/")}
            core = {k[len(prefix):]: v for k, v in snap1.items() if k.startswith(prefix)}
            self.assertEqual(diff_trees(disk, core), ([], [], []), "仓库里提交的产物应等于全新构建")

    def test_tampered_product_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_repo_subset(tmp)
            target = Path(tmp) / "plugins" / B.CORE_DIR / "rules" / "AGENTS.md"
            target.write_bytes(target.read_bytes() + "\n# 手改\n".encode("utf-8"))
            code, out = run_builder("--repo", tmp, "--check")
            self.assertEqual(code, 1, out)
            self.assertIn("[与构建结果不同] plugins/" + B.CORE_DIR + "/rules/AGENTS.md", out)

    def test_stray_file_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_repo_subset(tmp)
            (Path(tmp) / "plugins" / B.CORE_DIR / "stray.txt").write_text("x", encoding="utf-8")
            code, out = run_builder("--repo", tmp, "--check")
            self.assertEqual(code, 1, out)
            self.assertIn("[多出文件] plugins/" + B.CORE_DIR + "/stray.txt", out)

    def test_missing_product_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_repo_subset(tmp)
            (Path(tmp) / "plugins" / B.CORE_DIR / "hooks.json").unlink()
            code, out = run_builder("--repo", tmp, "--check")
            self.assertEqual(code, 1, out)
            self.assertIn("[缺产物] plugins/" + B.CORE_DIR + "/hooks.json", out)

    def test_runtime_carries_code_but_not_tests(self):
        for src, dst in B.SUITES.items():
            src_files = {p.relative_to(REPO / "reference" / src).as_posix()
                         for p in (REPO / "reference" / src).rglob("*")
                         if p.is_file() and not B.RUNTIME_SKIP.search(p.name)
                         and not set(p.parts) & {"__pycache__", ".mimosa"}}
            out_files = {k[len("runtime/" + dst) + 1:] for k in CORE_TREE if k.startswith("runtime/" + dst + "/")}
            self.assertEqual(out_files, src_files, "runtime/%s 应与 reference/%s 的非测试文件一一对应" % (dst, src))
            self.assertFalse([f for f in out_files if f.startswith("test_")], "运行时里不该带测试")

    def test_products_are_lf_utf8(self):
        for name, tree, _ in PACKAGES:
            for rel, data in tree.items():
                with self.subTest(package=name, file=rel):
                    self.assertNotIn(b"\r\n", data)
                    data.decode("utf-8")

    def test_authoritative_links_relocated(self):
        self.assertEqual(UNKNOWN, [], "权威源里有映射不到的链接")
        self.assertEqual(B.validate(CORE_TREE, PACKS), [])
        docs = CORE_TREE["references/docs/官员记忆规范.md"].decode("utf-8")
        self.assertIn("](../contracts/records-template.md)", docs)
        self.assertIn("](../../runtime/state_hooks)", docs)
        self.assertIn("](../../runtime/llm_wiki)", docs)
        self.assertIn("](../README.md)", docs)
        contracts = CORE_TREE["references/contracts/reviewer.md"].decode("utf-8")
        self.assertIn("](../../runtime/governance/agents/independent-reviewer.md)", contracts)
        self.assertIn("](../docs/官制总纲.md)", contracts, "契约到正文的链接原本就对，不该被改坏")
        runtime_readme = CORE_TREE["runtime/governance/README.md"].decode("utf-8")
        self.assertIn("](../../references/docs/官员记忆规范.md)", runtime_readme)
        risk = CORE_TREE["runtime/governance/风险条例.md"].decode("utf-8")
        self.assertIn("](../../references/contracts/risk-canon.md)", risk)
        index = CORE_TREE["references/README.md"].decode("utf-8")
        for link in ("../runtime/governance/README.md", "../runtime/llm_wiki/README.md",
                     "../runtime/state_hooks/README.md", "../runtime/workflows/README.md", "docs/任务承载流程.md"):
            self.assertIn("](" + link + ")", index)

    def test_hook_definitions_reference_real_files(self):
        agy = json.loads(CORE_TREE["hooks.json"].decode("utf-8"))
        self.assertEqual(set(agy), {"agent-government-core"})
        self.assertEqual(set(agy["agent-government-core"]), {"SessionStart", "PreInvocation", "Stop"})
        for event, handlers in agy["agent-government-core"].items():
            self.assertEqual(handlers[0]["type"], "command")
            self.assertIn('run_hook.py" antigravity ' + event, handlers[0]["command"])
            self.assertTrue(handlers[0]["command"].endswith("|| echo {}"), "三个解释器都不行时要静默放行")
        zcode = json.loads(CORE_TREE["hooks/zcode-hooks.json"].decode("utf-8"))["hooks"]
        self.assertEqual(set(zcode), {"SessionStart", "UserPromptSubmit", "Stop"})
        for event, handlers in zcode.items():
            run = handlers[0]["hooks"][0]
            self.assertEqual(run["type"], "process")
            self.assertEqual(run["onError"], "allow")
            self.assertTrue(run["args"][2].endswith("/runtime/run_hook.py"))
            self.assertEqual(run["args"][3:], ["zcode", event])
        claude = json.loads(CORE_TREE["hooks/claude-hooks.json"].decode("utf-8"))["hooks"]
        self.assertEqual(set(claude), {"SessionStart", "UserPromptSubmit", "Stop"})
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/runtime/run_hook.py", claude["SessionStart"][0]["hooks"][0]["command"])


# ---------- GP-02 三端清单 Schema ----------

class GP02Manifests(unittest.TestCase):
    def test_three_manifests_pass_whitelist(self):
        files = {"antigravity": "plugin.json", "zcode": ".zcode-plugin/plugin.json",
                 "claude": ".claude-plugin/plugin.json"}
        for name, tree, with_hooks in PACKAGES:
            for host, rel in files.items():
                with self.subTest(package=name, host=host):
                    self.assertIn(rel, tree)
                    doc = json.loads(tree[rel].decode("utf-8"))
                    self.assertFalse(set(doc) - B.ALLOWED[host], "白名单外字段：%s" % (set(doc) - B.ALLOWED[host]))
                    self.assertEqual(doc["name"], name, "清单 name 必须与目录同名")
                    self.assertTrue(doc["version"] and doc["description"])
                    for key in ("logo", "skills", "hooks"):
                        ref = doc.get(key)
                        if isinstance(ref, str) and ref.startswith("./"):
                            self.assertTrue(B.exists_in(tree, ref[2:]), "%s 引用的 %s 不存在" % (rel, ref))
            self.assertEqual(with_hooks, "hooks.json" in tree)

    def test_names_unique_and_core_named(self):
        names = [name for name, _, _ in PACKAGES]
        self.assertEqual(len(names), len(set(names)), "包名碰撞")
        self.assertEqual(names[0], "agent-government-core")
        for name in names:
            self.assertTrue(re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", name) and len(name) <= 64)

    def test_no_email_or_key_in_manifests(self):
        pat = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}")
        for name, tree, _ in PACKAGES:
            for rel in ("plugin.json", ".zcode-plugin/plugin.json", ".claude-plugin/plugin.json", "pack-meta.json"):
                if rel in tree:
                    self.assertIsNone(pat.search(tree[rel].decode("utf-8")), "%s/%s 含邮箱或密钥样式" % (name, rel))

    def test_logo_and_prompts_follow_antigravity_limits(self):
        """反重力规范：logo 写相对插件目录的路径、不带 ./；suggestedPrompts 最多 3 条（第 4 条会被静默丢弃）。"""
        for name, tree, _ in PACKAGES:
            doc = json.loads(tree["plugin.json"].decode("utf-8"))
            with self.subTest(package=name):
                if "logo" in doc:
                    self.assertFalse(doc["logo"].startswith("./"), "logo 不带 ./ 前缀")
                    self.assertTrue(B.exists_in(tree, doc["logo"]), "logo 引用的文件不存在")
                self.assertLessEqual(len(doc.get("suggestedPrompts") or []), 3)
        core = json.loads(CORE_TREE["plugin.json"].decode("utf-8"))
        self.assertEqual(core["logo"], "assets/logo.svg")
        self.assertEqual(len(core["suggestedPrompts"]), 3)
        broken = dict(CORE_TREE)
        bad = json.loads(broken["plugin.json"].decode("utf-8"))
        bad["logo"] = "./assets/logo.svg"
        bad["suggestedPrompts"] = bad["suggestedPrompts"] + ["第四条会被静默丢弃"]
        broken["plugin.json"] = json.dumps(bad, ensure_ascii=False).encode("utf-8")
        errors = B.validate_package(B.CORE_DIR, broken, True)
        self.assertTrue(any("logo" in e and "./" in e for e in errors), errors)
        self.assertTrue(any("suggestedPrompts" in e and "超过上限" in e for e in errors), errors)
        del bad["suggestedPrompts"]
        bad["logo"] = "assets/missing.svg"
        broken["plugin.json"] = json.dumps(bad, ensure_ascii=False).encode("utf-8")
        self.assertTrue(any("logo 不存在" in e for e in B.validate_package(B.CORE_DIR, broken, True)))

    def test_python_floor_is_uniform(self):
        """最低 Python 版本与运行时代码实际用到的特性对齐：四处 MIN_PYTHON、衍生包声明与两版 README 都写 3.11。"""
        floors = {"plugins/" + B.CORE_DIR + "/runtime/run_hook.py", "plugins/" + B.CORE_DIR + "/runtime/bootstrap.py",
                  "packs/gov-pack-mindmap-sop/doctor.py", "packs/gov-pack-ui-prototype/doctor.py"}
        for rel in floors:
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertRegex(text, r"MIN_PYTHON = \(3, 11\)", rel)
        for pack in ("gov-pack-mindmap-sop", "gov-pack-ui-prototype"):
            self.assertEqual(json.loads((REPO / "packs" / pack / "pack-meta.json").read_text(encoding="utf-8"))["requires"]["python"], "3.11")
        self.assertIn("Python 3.11+", (REPO / "README.md").read_text(encoding="utf-8"))
        self.assertIn("Python 3.11+", (REPO / "README.en.md").read_text(encoding="utf-8"))
        for path in list((REPO / "plugin-src").rglob("*.md")) + [REPO / "README.md", REPO / "README.en.md"]:
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"3\.8\+"), "还有地方写 3.8+：%s" % path


# ---------- GP-03 常驻瘦规则 ----------

class GP03ThinRule(unittest.TestCase):
    def test_rule_size_and_no_frontmatter(self):
        rule = CORE_TREE["rules/AGENTS.md"]
        self.assertLessEqual(len(rule), 8192, "瘦规则 %d 字节，超过 8KB" % len(rule))
        text = rule.decode("utf-8")
        self.assertTrue(text.startswith("# "), "必须是纯 Markdown，不能带 frontmatter")
        self.assertFalse(text.startswith("---"))

    def test_rule_has_required_elements(self):
        text = CORE_TREE["rules/AGENTS.md"].decode("utf-8")
        for word in ("问环节", "问授权", "问规模", "吏部", "户部", "礼部", "兵部", "刑部", "工部", "探查司",
                     "批红", "全局规则", "不可逆", "对外发布", "付费", "四级", "gov-workflow", "兜底",
                     "state_store.py set", "state_store.py rule", "state_store.py resolve", "state_store.py dismiss",
                     "same_tool", "500 字"):
            self.assertIn(word, text)

    def test_packs_carry_no_resident_rules_or_hooks(self):
        for name, tree, with_hooks in PACKAGES[1:]:
            self.assertFalse([r for r in tree if r.startswith("rules/") or r.startswith("hooks")], name)


# ---------- GP-04 SKILL.md 跨端元数据 ----------

class GP04Skills(unittest.TestCase):
    def test_core_has_exactly_five_skills(self):
        skills = {os.path.dirname(r).rsplit("/", 1)[-1] for r in CORE_TREE if r.endswith("/SKILL.md")}
        self.assertEqual(skills, CORE_SKILLS)

    def test_every_skill_frontmatter_matches_directory(self):
        for name, tree, _ in PACKAGES:
            for rel in sorted(r for r in tree if r.endswith("/SKILL.md")):
                with self.subTest(package=name, skill=rel):
                    fm = B.frontmatter(tree[rel].decode("utf-8"))
                    self.assertIsNotNone(fm, "缺 frontmatter")
                    self.assertEqual(fm.get("name"), os.path.dirname(rel).rsplit("/", 1)[-1])
                    self.assertTrue(fm.get("description", "").strip())
                    self.assertEqual(len(fm.get("name", "").split()), 1, "name 里不能有空格")

    def test_skill_links_resolve(self):
        for name, tree, with_hooks in PACKAGES:
            self.assertEqual(B.validate_package(name, tree, with_hooks), [])

    def test_skill_bodies_are_progressive(self):
        for rel in sorted(r for r in CORE_TREE if r.startswith("skills/")):
            self.assertLessEqual(len(CORE_TREE[rel]), 12 * 1024, "%s 过长，技能应按需渐进披露" % rel)


# ---------- GP-10 衍生包去敏与版权纯净 ----------

# 第三方技能的名字：一个都不该出现在衍生包里（只收纯原创，外部依赖只能在说明里标为可选）
THIRD_PARTY = ("hallmark", "design-taste-frontend", "prose-mechanics", "reader-sim", "story-", "last30days", "ffmpeg-skill",
               "ai-mandrama", "edge-tts", "xhs-writer", "grilling", "ui-design-system", "modern-web-guidance",
               "chrome-devtools", "sloplint", "security-audit")
DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/][^\s\"'<>|,;)]{2,}")  # 任意盘符路径（与发版门禁同一条规则）
CONTACT = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|(?<!\d)1[3-9]\d{9}(?!\d)")
TEXT_SUFFIX = (".md", ".py", ".json", ".svg", ".txt", ".ts")
ZIPS = {"agent-government-core-v0.5.zip": "agent-government-core",
        "agent-government-pack-agent-spec-v0.5.zip": "gov-pack-agent-spec",
        "agent-government-pack-mindmap-sop-v0.5.zip": "gov-pack-mindmap-sop",
        "agent-government-pack-prose-craft-v0.5.zip": "gov-pack-prose-craft",
        "agent-government-pack-ui-prototype-v0.5.zip": "gov-pack-ui-prototype"}
MINDMAP = REPO / "packs" / "gov-pack-mindmap-sop" / "skills" / "mindmap-sop" / "scripts"
OUTLINE = """# 测试导图
- 需求
  - 登录
    - 手机号登录 <!-- note: 出处：访谈记录 -->
    - 验证码登录
    #> 核心入口
    *> 两种登录方式
- 约束
  - 合规
    - 隐私政策

<!-- mindmap:links
需求 > 登录 > 手机号登录 -> 约束 > 合规 > 隐私政策 : 依赖
-->

<!-- mindmap:internal -->
## 依据素材
- 测试
## 假设
- 无
## 待核实
- 无
"""


def run_script(script, *args, cwd, env=None, timeout=180):
    proc = subprocess.run(PY + [str(script)] + list(args), cwd=str(cwd), env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def run_json(script, *args, cwd, env=None):
    code, out, err = run_script(script, *args, cwd=cwd, env=env)
    try:
        return code, json.loads(out), err
    except ValueError:
        return code, None, (err + out)[-600:]


def env_without_xmind(tmp):
    """把 XMind 藏起来：没有 XMIND_EXE，两个常见安装位置都指到空目录。"""
    env = dict(os.environ)
    env.pop("XMIND_EXE", None)
    env["LOCALAPPDATA"] = str(Path(tmp) / "local")
    env["ProgramFiles"] = str(Path(tmp) / "pf")
    for d in (env["LOCALAPPDATA"], env["ProgramFiles"]):
        os.makedirs(d, exist_ok=True)
    return env


class GP10Packs(unittest.TestCase):
    # 例库只收架空化名与通用场景：作者旧稿里的专有人名、朝代地名一个都不能出现（防日后发书查重撞仓）
    DRAFT_NAMES = ("沈纶", "张居正", "冯保", "山东司", "霍信", "杜横", "柴荣", "大周", "瓦桥关", "陈桥", "高梁河", "汴京", "霍家")

    def test_prose_examples_carry_no_draft_names(self):
        tree = [t for n, t, _ in PACKAGES if n == "gov-pack-prose-craft"][0]
        for rel in sorted(tree):
            if rel.endswith(TEXT_SUFFIX):
                text = tree[rel].decode("utf-8")
                for name in self.DRAFT_NAMES:
                    self.assertNotIn(name, text, "%s 里还有旧稿专名 %s" % (rel, name))
        examples = tree["skills/novel-de-ai/references/ai-flavor-examples.md"].decode("utf-8")
        self.assertEqual(examples.count("\n## "), 8, "八类病灶的结构要保留")
        self.assertIn("架空虚构", examples)
    def test_packs_name_no_third_party_skill(self):
        for name, tree, _ in PACKAGES[1:]:
            for rel in sorted(tree):
                if rel.endswith(TEXT_SUFFIX):
                    text = tree[rel].decode("utf-8", "replace").lower()
                    for word in THIRD_PARTY:
                        self.assertNotIn(word, text, "%s/%s 提到第三方技能 %s" % (name, rel, word))

    def test_packs_carry_no_machine_bound_paths_or_contacts(self):
        for name, tree, _ in PACKAGES[1:]:
            for rel in sorted(tree):
                if rel.endswith(TEXT_SUFFIX):
                    text = tree[rel].decode("utf-8", "replace")
                    self.assertIsNone(DRIVE.search(text), "%s/%s 有盘符路径" % (name, rel))
                    self.assertIsNone(CONTACT.search(text), "%s/%s 有邮箱或手机号" % (name, rel))

    def test_pack_scripts_avoid_hardcoded_interpreters(self):
        for name, tree, _ in PACKAGES[1:]:
            for rel in sorted(tree):
                if rel.endswith(".py"):
                    text = tree[rel].decode("utf-8")
                    self.assertNotRegex(text, r"(?i)python\.exe|python3\.\d|[/\\]python3\b", "%s/%s 写死了解释器" % (name, rel))

    def test_mindmap_outline_to_xmind_and_back_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "outline.md").write_text(OUTLINE, encoding="utf-8")
            code, report, err = run_json(MINDMAP / "build_xmind.py", "outline.md", "out.xmind", "--layout", "logic-right", cwd=tmp)
            self.assertEqual(code, 0, err)
            self.assertTrue(report["ok"], report)
            self.assertEqual((report["nodes"], report["boundaries"], report["summaries"], report["relationships"]), (8, 1, 1, 1))
            self.assertTrue(zipfile.is_zipfile(tmp / "out.xmind"))
            self.assertIn("content.json", zipfile.ZipFile(tmp / "out.xmind").namelist())
            code, back, err = run_json(MINDMAP / "xmind_to_outline.py", "out.xmind", "back.md", cwd=tmp)
            self.assertEqual(code, 0, err)
            self.assertTrue(back["ok"], back)
            self.assertEqual((back["nodes"], back["boundaries"], back["summaries"], back["relationships"]), (8, 1, 1, 1))
            self.assertEqual([x["kind"] for x in back["not_converted"] if x["kind"] in ("外框", "概要", "联系线", "折叠状态")], [])
            self.assertEqual(back["layout"], "logic-right")
            text = (tmp / "back.md").read_text(encoding="utf-8")
            for needle in ("- 需求", "  - 登录", "    - 手机号登录", "    #>2 核心入口", "    *>2 两种登录方式",
                           "需求 > 登录 > 手机号登录 -> 约束 > 合规 > 隐私政策 : 依赖"):
                self.assertIn(needle, text)
            code, again, err = run_json(MINDMAP / "build_xmind.py", "back.md", "again.xmind", "--layout", "logic-right", cwd=tmp)
            self.assertEqual(code, 0, err)
            self.assertTrue(again["ok"], again)
            self.assertEqual((again["nodes"], again["boundaries"], again["summaries"], again["relationships"]), (8, 1, 1, 1))

    def test_mindmap_scripts_report_bad_input_with_exit_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "bad.md").write_text("# 只有标题\n\n正文不是列表\n", encoding="utf-8")
            code, out, err = run_script(MINDMAP / "build_xmind.py", "bad.md", "x.xmind", cwd=tmp)
            self.assertEqual(code, 2, out + err)
            code, out, err = run_script(MINDMAP / "xmind_to_outline.py", "missing.xmind", "x.md", cwd=tmp)
            self.assertEqual(code, 2, out + err)
            code, out, err = run_script(MINDMAP / "build_xmind.py", "--help", cwd=tmp)
            self.assertEqual(code, 0, err)
            for script in ("render_png.py", "xmind_to_outline.py", "xmind_open_check.py"):
                code, out, err = run_script(MINDMAP / script, "--help", cwd=tmp)
                self.assertEqual(code, 0, script + err)

    def test_render_png_draws_the_outline(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("没装 Pillow")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "outline.md").write_text(OUTLINE, encoding="utf-8")
            code, report, err = run_json(MINDMAP / "render_png.py", "outline.md", "preview.png", cwd=tmp)
            self.assertEqual(code, 0, err)
            self.assertTrue(report["ok"], report)
            data = (tmp / "preview.png").read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_xmind_open_check_helps_and_exits_two_without_xmind(self):
        if os.name != "nt":
            self.skipTest("只在 Windows 上运行")
        try:
            import win32gui  # noqa: F401
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("没装 pywin32 / Pillow")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            env = env_without_xmind(tmp)
            code, report, err = run_json(MINDMAP / "xmind_open_check.py", str(REPO / "packs" / "gov-pack-agent-spec" / "README.md"),
                                         cwd=tmp, env=env)
            self.assertEqual(code, 2, "非 .xmind 输入应退出 2")
            (tmp / "empty.xmind").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
            code, out, err = run_script(MINDMAP / "xmind_open_check.py", "empty.xmind", cwd=tmp, env=env)
            self.assertEqual(code, 2, out + err)
            self.assertIn("找不到 XMind", err)
            self.assertFalse((Path(env["LOCALAPPDATA"]) / "mindmap-sop").exists(), "没找到 XMind 就不该建缓存目录")

    def test_check_prototype_shoots_languages_and_catches_overflow(self):
        proto = REPO / "packs" / "gov-pack-ui-prototype" / "skills" / "ui-prototype-sop" / "scripts" / "check_prototype.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            code, out, err = run_script(proto, "--help", cwd=tmp)
            self.assertEqual(code, 0, err)
            code, out, err = run_script(proto, "missing.html", "shots", cwd=tmp)
            self.assertEqual(code, 2, out + err)
            try:
                import playwright.sync_api  # noqa: F401
            except ImportError:
                self.skipTest("没装 Playwright：只验了参数解析")
            (tmp / "ok.html").write_text(
                "<!doctype html><html><head><meta charset='utf-8'><style>body{margin:0;font-family:sans-serif}</style></head>"
                "<body><h1 id='t'>测试页</h1><script>if(new URLSearchParams(location.search).get('lang')==='en')"
                "{document.getElementById('t').textContent='Test page';}</script></body></html>", encoding="utf-8")
            code, report, err = run_json(proto, "ok.html", "shots", "--lang", "zh", "--lang", "en", "--size", "390x844", cwd=tmp)
            if code == 2 and "Chromium" in (err + str(report)):
                self.skipTest("Playwright 装了但没装浏览器：" + err[-120:])
            self.assertEqual(code, 0, err)
            self.assertTrue(report["ok"], report)
            self.assertEqual(len(report["runs"]), 2)
            self.assertIsNone(report["design_audit"])
            self.assertEqual(len(list((tmp / "shots").glob("*.png"))), 2)
            (tmp / "wide.html").write_text(
                "<!doctype html><html><head><meta charset='utf-8'></head><body><div style='width:3000px;height:8px'></div></body></html>",
                encoding="utf-8")
            code, report, err = run_json(proto, "wide.html", "shots2", "--size", "390x844", cwd=tmp)
            self.assertEqual(code, 1, err)
            self.assertIn("横向滚动", report["runs"][0]["fails"])

    def test_pack_doctors_honor_the_contract(self):
        for name, tree, _ in PACKAGES[1:]:
            if "doctor.py" not in tree:
                continue
            with self.subTest(pack=name), tempfile.TemporaryDirectory() as tmp:
                code, data, err = run_json(REPO / "packs" / name / "doctor.py", "--json", cwd=tmp)
                self.assertEqual(code, 0, err)
                self.assertEqual(data["pack"], name)
                self.assertIn(data["status"], ("ok", "warn"), data)
                self.assertTrue(data["checks"], "至少要查一项")
                for check in data["checks"]:
                    self.assertIn(check["kind"], ("required", "optional"))
                    self.assertIn(check["status"], ("ok", "warn", "fail", "skip"))
                self.assertEqual([c for c in data["checks"] if c["kind"] == "required" and c["status"] != "ok"], [])
                code, out, err = run_script(REPO / "packs" / name / "doctor.py", "--bogus", cwd=tmp)
                self.assertEqual(code, 2, out + err)


# ---------- GP-13 Release 独立下载压缩包 ----------

def sha256(data):
    return hashlib.sha256(data).hexdigest()


class GP13ReleaseZips(unittest.TestCase):
    def build(self, tmp):
        code, out = run_builder("--release-zips", "--out-dir", str(tmp))
        self.assertEqual(code, 0, out)
        return Path(tmp)

    def test_zips_have_single_top_dir_clean_names_and_manifests(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.build(tmp)
            names = sorted(p.name for p in out.iterdir())
            self.assertEqual(names, sorted(list(ZIPS) + ["SHA256SUMS.txt"]))
            for zname, top in ZIPS.items():
                with zipfile.ZipFile(out / zname) as z:
                    entries = [i for i in z.infolist() if not i.is_dir()]
                    paths = [i.filename for i in entries]
                    self.assertEqual({p.split("/", 1)[0] for p in paths}, {top}, zname)
                    self.assertFalse([p for p in paths if BAD_IN_ZIP.search(p)], zname)
                    self.assertFalse([p for p in paths if p.split("/")[-1].startswith(".")
                                     and p.split("/")[-1] not in (".zcode-plugin", ".claude-plugin", ".gitkeep")], zname)
                    for manifest in (top + "/plugin.json", top + "/.zcode-plugin/plugin.json", top + "/.claude-plugin/plugin.json"):
                        self.assertIn(manifest, paths)
                        self.assertEqual(json.loads(z.read(manifest))["name"], top)
                    if top.startswith("gov-pack-"):
                        self.assertIn(top + "/pack-meta.json", paths)
                        self.assertFalse([p for p in paths if "/hooks" in p or "/rules/" in p], "衍生包不带钩子与常驻规则")

    def test_zip_bytes_equal_committed_products_and_sums_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.build(tmp)
            sums = {name: digest for digest, name in (line.split("  ", 1) for line in (out / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines())}
            self.assertEqual(set(sums), {p.name for p in out.glob("*.zip")})
            for zpath in sorted(out.glob("*.zip")):
                self.assertEqual(sha256(zpath.read_bytes()), sums[zpath.name], zpath.name)
                with zipfile.ZipFile(zpath) as z:
                    top = z.namelist()[0].split("/", 1)[0]
                    folder = REPO / ("plugins" if top == B.CORE_DIR else "packs") / top
                    zipped = {i.filename[len(top) + 1:]: z.read(i) for i in z.infolist() if not i.is_dir()}
                committed = {k[len(top) + 1:]: v for k, v in snapshot(folder.parent).items() if k.startswith(top + "/")}
                self.assertEqual(diff_trees(committed, zipped), ([], [], []), zpath.name)

    def test_zip_text_is_free_of_machine_paths_and_contacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.build(tmp)
            for zpath in sorted(out.glob("*.zip")):
                with zipfile.ZipFile(zpath) as z:
                    for i in z.infolist():
                        if i.filename.endswith(TEXT_SUFFIX):
                            text = z.read(i).decode("utf-8", "replace")
                            self.assertIsNone(DRIVE.search(text), "%s:%s 有盘符路径" % (zpath.name, i.filename))
                            self.assertIsNone(CONTACT.search(text), "%s:%s 有邮箱或手机号" % (zpath.name, i.filename))

    def test_release_zips_are_ignored_by_git(self):
        ignore = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("dist/", [line.strip() for line in ignore])


if __name__ == "__main__":
    unittest.main()
