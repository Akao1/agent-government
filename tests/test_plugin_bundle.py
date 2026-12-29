# -*- coding: utf-8 -*-
"""GP-01～GP-04、GP-13：同源构建、三端清单、常驻瘦规则、技能元数据与发行压缩包。

在仓库根运行：python -X utf8 -B -m unittest discover -s tests -t tests -p "test_*.py"
只读仓库本身；所有写入都在临时目录，跑完仓库里不多出任何文件。"""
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


if __name__ == "__main__":
    unittest.main()
