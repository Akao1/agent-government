# -*- coding: utf-8 -*-
"""wiki_ops.py 单元测试。

运行：python -X utf8 -m unittest discover -s <本目录> -p "test_*.py" -v
全部用临时目录，不碰真实库、不联网：抓网页相关用例把 check_public_url 与 _open_url 换成假实现。
测试里的假密钥一律运行时拼出来，避免隐私扫描把测试文件自己判成泄露。
"""
import contextlib
import hashlib
import io
import json
import os
import re
import socket
import ssl
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

# 客户与公司名等本机特有的敏感词由 wiki_ops 的配置机制注入：公开副本测试用通用样例词，
# 真实部署时换成自己的环境变量 WIKI_PRIVACY_TERMS 或模块旁 wiki_privacy_terms.json。
os.environ.setdefault("WIKI_PRIVACY_TERMS", json.dumps(
    {"客户目录-销售区": r"某总-乙司销售部", "公司区-乙司": r"乙司(?!做视频)"}, ensure_ascii=False))

import wiki_ops

PAGE_FRONT = "---\ntitle: {title}\nupdated: 2026-12-07\ntags: [architecture]\n---\n"
INBOX_TEXT = ("- 09:10｜漫剧灵感：主角在雨夜捡到一部会预言的手机\n"
              "- 09:12｜https://example.com/post 一篇讲检索的好帖子\n"
              "- 09:30｜[wiki] RAG 与 LLM Wiki 的区别笔记\n"
              "  第二行是上一条的续行\n"
              "- 09:40｜#wiki 另一条带井号标记的资料\n")
NORMAL_HTML = ("<html><head><title>一篇正常的技术文章</title></head><body><article><h1>正常文章标题</h1>"
               + "".join(f"<p>第{i}段：这是正常的正文，讲检索与索引的取舍，篇幅足够长，不涉及任何拦截页特征。</p>"
                         for i in range(40))
               + "<p>顺带一提，用户登录流程与验证码 captcha 的设计取舍属于正常讨论。</p></article></body></html>")
LOGIN_HTML = ("<html><head><title>专栏文章</title></head><body><article><h1>付费专栏</h1><p>"
              + "这是 teaser 正文，先铺垫一些内容。" * 12 + "</p><p>登录后阅读全文</p></article></body></html>")
CHALLENGE_HTML = ("<html><head><title>Just a moment...</title></head><body><div class='cf-wrapper'>"
                  "<h1>Attention Required! | Cloudflare</h1><p>Enable JavaScript and cookies to continue</p></div></body></html>")
TURNSTILE_HTML = ("<html><head><title>验证</title></head><body><form><div class='cf-turnstile'></div>"
                  "<p>请完成人机验证后继续访问</p></form></body></html>")
EMPTY_HTML = "<html><head><title>空页</title></head><body><div></div></body></html>"


def run_cli(argv, **kwargs):
    """跑 main，把 argparse 的 SystemExit 折成返回码；返回 (退出码, 标准输出, 标准错误)。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = wiki_ops.main(argv, **kwargs)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def file_uri(path, fragment=""):
    """测试锚点：真实存在的本地文件，形如 file:///<盘符>:/目录/x.md#L1-L2。"""
    return Path(path).resolve().as_uri() + fragment


class FakeHeaders:
    def __init__(self, content_type="text/html"):
        self.charset, self.content_type = "utf-8", content_type

    def get_content_charset(self):
        return self.charset

    def get_content_type(self):
        return self.content_type


class FakeResponse:
    def __init__(self, html, url, content_type="text/html"):
        self.html, self.url, self.headers, self.status = html, url, FakeHeaders(content_type), 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return self.url

    def read(self, limit):
        return self.html.encode("utf-8")


def fake_open(html, url, content_type="text/html"):
    def _open(request, timeout):
        return FakeResponse(html, url, content_type)
    return _open


class WikiCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "llm-wiki"
        self.source = self.base / "source.md"
        self.source.write_text("# 原件\n第一行结论。\n第二行依据。\n", encoding="utf-8")

    def add_page(self, folder, stem, title, peers="", anchor=True, front=PAGE_FRONT):
        target = self.root / "wiki" / folder
        target.mkdir(parents=True, exist_ok=True)
        link = f"（[原件]({file_uri(self.source, '#L1-L3')})）" if anchor else ""
        page = front.format(title=title) + f"\n# {title}\n\n一句话摘要。\n\n正文结论{link}。\n" + peers
        (target / f"{stem}.md").write_text(page, encoding="utf-8")
        return target / f"{stem}.md"

    def build_wiki(self):
        """最小合规库：1 份原件（经 clip 入账）＋2 篇互链专题页＋index＋log。"""
        code, _, err = run_cli(["clip", "--text", "原始素材正文，用来入账。", "--title", "样本一",
                                "--slug", "sample-one"], root=self.root)
        self.assertEqual((code, err), (0, ""))
        self.add_page("architecture", "alpha", "甲页", peers="\n延伸见 [[beta]]。\n")
        self.add_page("workflows-and-sop", "beta", "乙页", peers="\n背景见 [[alpha]]。\n")
        (self.root / "wiki" / "index.md").write_text(
            "# 总目录\n\n## 分类一\n\n- [[alpha]] — 甲页\n\n## 分类二\n\n- [[beta]] — 乙页\n", encoding="utf-8")
        (self.root / "wiki" / "log.md").write_text(
            "# 流水\n\n## [2026-12-07] clip | 入账\n\n## [2026-12-07] ingest | 建页\n\n"
            "## [2026-12-07] compile | 织网\n\n## [2026-12-07] lint | 门禁\n", encoding="utf-8")

    def lint_json(self):
        code, out, _ = run_cli(["lint", "--json"], root=self.root)
        return code, json.loads(out)

    def clip_html(self, html, url="https://example.com/post", final_url=None, content_type="text/html"):
        with mock.patch.object(wiki_ops, "check_public_url", return_value=True), \
                mock.patch.object(wiki_ops, "_open_url", side_effect=fake_open(html, final_url or url, content_type)):
            return run_cli(["clip", "--url", url], root=self.root)


class CliGuardTests(WikiCase):
    def test_help_exits_0_for_every_command(self):
        for argv in (["-h"], ["--help"], ["clip", "-h"], ["lint", "-h"], ["status", "-h"]):
            with self.subTest(argv=argv):
                code, out, err = run_cli(argv)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("usage:", out)

    def test_unknown_or_missing_arguments_exit_2(self):
        cases = ([], ["bogus"], ["lint", "--bogus"], ["clip", "--unknown", "x"], ["clip"],
                 ["clip", "--text", "a", "--url", "https://example.com"], ["status", "extra"])
        for argv in cases:
            with self.subTest(argv=argv):
                code, out, err = run_cli(argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertTrue(err.strip())
        self.assertFalse(self.root.exists())

    def test_bad_slug_is_a_usage_error(self):
        code, _, _ = run_cli(["clip", "--text", "正文", "--slug", "Bad Slug"], root=self.root)
        self.assertEqual(code, 2)
        self.assertFalse((self.root / "raw").exists())


class ClipTests(WikiCase):
    def test_clip_text_registers_sha256_in_manifest(self):
        code, out, err = run_cli(["clip", "--text", "第一行结论。\n第二行依据。", "--title", "样本一",
                                  "--source", "口头整理", "--note", "用户批注"], root=self.root)
        written = json.loads(out)
        data = Path(written["file"]).read_bytes()
        entry = wiki_ops.load_manifest(self.root)["entries"][0]
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(written["pending_compile"], [written["file"]])
        self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual((entry["origin"], entry["source"], entry["title"]), ("text", "口头整理", "样本一"))
        text = data.decode("utf-8")
        self.assertTrue(text.startswith('---\ntitle: "样本一"\n'))
        self.assertIn("第二行依据。", text)

    def test_clip_text_dry_run_writes_nothing(self):
        code, out, err = run_cli(["clip", "--text", "只看不写的正文", "--title", "干跑", "--dry-run"], root=self.root)
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(json.loads(out)["dry_run"])
        self.assertFalse((self.root / "raw").exists())

    def test_clip_dedups_same_text(self):
        argv = ["clip", "--text", "同样的正文", "--title", "甲"]
        run_cli(argv, root=self.root)
        second = json.loads(run_cli(argv, root=self.root)[1])
        self.assertEqual((second["dedup"], second["reason"]), (True, "同正文"))
        self.assertEqual(len(list((self.root / "raw").glob("*.md"))), 1)
        self.assertEqual(len(wiki_ops.load_manifest(self.root)["entries"]), 1)

    def test_clip_dedups_same_url(self):
        first = json.loads(self.clip_html(NORMAL_HTML)[1])
        second = json.loads(self.clip_html(NORMAL_HTML.replace("第1段", "改写后的第1段"))[1])
        self.assertEqual((first["dedup"], second["dedup"], second["reason"]), (False, True, "同网址"))
        self.assertEqual(second["file"], first["file"])
        self.assertEqual(len(wiki_ops.load_manifest(self.root)["entries"]), 1)

    def test_clip_file_imports_existing_document(self):
        code, out, err = run_cli(["clip", "--file", str(self.source), "--title", "导入件"], root=self.root)
        written = json.loads(out)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(written["sha256"], hashlib.sha256(Path(written["file"]).read_bytes()).hexdigest())
        self.assertEqual(wiki_ops.load_manifest(self.root)["entries"][0]["origin"], "file")
        self.assertIn("第一行结论。", Path(written["file"]).read_text(encoding="utf-8"))

    def test_clip_url_saves_clean_markdown_and_source_url(self):
        code, out, err = self.clip_html(NORMAL_HTML)
        written = json.loads(out)
        text = Path(written["file"]).read_text(encoding="utf-8")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("# 正常文章标题", text)
        self.assertNotIn("<p>", text)
        self.assertEqual(wiki_ops.load_manifest(self.root)["entries"][0]["source_url"], "https://example.com/post")

    def test_clip_url_blocked_raises_exit_3(self):
        with mock.patch.object(wiki_ops, "fetch_url", side_effect=wiki_ops.Blocked("HTTP 403")):
            code, out, err = run_cli(["clip", "--url", "https://example.com/x"], root=self.root)
        self.assertEqual((code, out), (3, ""))
        self.assertIn(wiki_ops.BLOCKED_HINT, err)
        self.assertFalse((self.root / "raw").exists())

    def test_clip_url_http_403_or_429_exits_3(self):
        for status in (401, 403, 429):
            with self.subTest(status=status):
                error = urllib.error.HTTPError("https://example.com/x", status, "denied", None, None)
                with mock.patch.object(wiki_ops, "check_public_url", return_value=True), \
                        mock.patch.object(wiki_ops, "_open_url", side_effect=error):
                    code, out, err = run_cli(["clip", "--url", "https://example.com/x"], root=self.root)
                self.assertEqual(code, 3)
                self.assertIn(f"{wiki_ops.BLOCKED_HINT}（HTTP {status}）", err)
        self.assertFalse((self.root / "raw").exists())

    def assert_blocked(self, html, **kwargs):
        code, out, err = self.clip_html(html, **kwargs)
        self.assertEqual((code, out), (3, ""))
        self.assertIn(wiki_ops.BLOCKED_HINT, err)
        self.assertFalse((self.root / "raw").exists())

    def test_clip_url_challenge_page_exits_3(self):
        self.assert_blocked(CHALLENGE_HTML)

    def test_clip_url_captcha_page_exits_3(self):
        self.assert_blocked(TURNSTILE_HTML)

    def test_clip_url_login_wall_exits_3(self):
        self.assert_blocked(LOGIN_HTML)

    def test_clip_url_redirected_to_login_exits_3(self):
        self.assert_blocked(NORMAL_HTML, final_url="https://example.com/login?next=/post")

    def test_clip_url_normal_article_mentioning_login_is_saved(self):
        code, out, err = self.clip_html(NORMAL_HTML)
        self.assertEqual((code, err), (0, ""))
        self.assertFalse(json.loads(out).get("dedup"))

    def test_clip_url_without_text_fails_cleanly(self):
        code, out, err = self.clip_html(EMPTY_HTML)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("没有提取到正文", err)
        self.assertFalse((self.root / "raw").exists())

    def test_clip_url_keeps_plain_markdown_verbatim(self):
        markdown = "# 要点\n\n" + "正文一行，保持原样。\n" * 30 + "示例代码 `<body>` 不当标签解析。\n"
        code, out, err = self.clip_html(markdown, content_type="text/plain")
        text = Path(json.loads(out)["file"]).read_text(encoding="utf-8")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(text.endswith(markdown))
        self.assertEqual(wiki_ops.load_manifest(self.root)["entries"][0]["title"], "要点")

    def test_clip_refuses_content_with_secret(self):
        fake = "sk" + "-" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
        code, out, err = run_cli(["clip", "--text", "某接口的密钥是 " + fake, "--title", "带密钥"], root=self.root)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("隐私红线", err)
        self.assertNotIn(fake, err)
        self.assertFalse((self.root / "raw").exists())

    def test_clip_url_tls_failure_is_not_bypassed(self):
        reason = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] unable to get local issuer certificate")
        with mock.patch.object(wiki_ops, "check_public_url", return_value=True), \
                mock.patch.object(wiki_ops, "_open_url", side_effect=urllib.error.URLError(reason)):
            code, out, err = run_cli(["clip", "--url", "https://example.com/"], root=self.root)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("TLS 证书校验未通过", err)
        self.assertIn("不关闭校验、不绕过", err)
        self.assertIn("--text", err)
        self.assertFalse((self.root / "raw").exists())

    def test_clip_refuses_protected_directory_content(self):
        text = "资料来自 某总-乙司销售部/某个目录"
        code, _, err = run_cli(["clip", "--text", text, "--title", "越界件"], root=self.root)
        self.assertEqual(code, 1)
        self.assertIn("客户目录-销售区", err)
        self.assertFalse((self.root / "raw").exists())

    def test_clip_from_inbox_dry_run_is_read_only(self):
        inbox = self.base / "inbox"
        inbox.mkdir()
        (inbox / "2026-12-07.md").write_text(INBOX_TEXT, encoding="utf-8")
        before = (inbox / "2026-12-07.md").read_bytes()
        code, out, err = run_cli(["clip", "--from-inbox", "--dry-run"], root=self.root, inbox=inbox)
        result = json.loads(out)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual((result["scanned_files"], result["matched"]), (1, 3))
        self.assertEqual([entry["time"] for entry in result["entries"]], ["09:12", "09:30", "09:40"])
        self.assertNotIn("漫剧灵感", out)                      # 纯漫剧灵感不在转入清单里
        self.assertEqual(result["pending_compile"], [])
        self.assertFalse((self.root / "raw").exists())
        self.assertEqual((inbox / "2026-12-07.md").read_bytes(), before)

    def test_clip_from_inbox_writes_hits_once_and_leaves_inbox_untouched(self):
        inbox = self.base / "inbox"
        inbox.mkdir()
        (inbox / "2026-12-07.md").write_text(INBOX_TEXT, encoding="utf-8")
        before = (inbox / "2026-12-07.md").read_bytes()
        code, out, err = run_cli(["clip", "--from-inbox"], root=self.root, inbox=inbox)
        result = json.loads(out)
        files = sorted(path for path in (self.root / "raw").glob("*.md"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual((result["matched"], len(result["pending_compile"])), (3, 3))
        self.assertEqual(len(files), 3)
        self.assertTrue(all("-inbox-" in path.name for path in files))
        self.assertIn("第二行是上一条的续行", files[1].read_text(encoding="utf-8"))
        self.assertNotIn("漫剧灵感", "".join(path.read_text(encoding="utf-8") for path in files))
        again = json.loads(run_cli(["clip", "--from-inbox"], root=self.root, inbox=inbox)[1])
        self.assertEqual((again["pending_compile"], len(list((self.root / "raw").glob("*.md")))), ([], 3))
        self.assertEqual(sorted(path.name for path in inbox.iterdir()), ["2026-12-07.md"])
        self.assertEqual((inbox / "2026-12-07.md").read_bytes(), before)   # 收件箱原件未改、未移走


class LintTests(WikiCase):
    def test_lint_passes_on_minimal_wiki(self):
        self.build_wiki()
        code, report = self.lint_json()
        self.assertEqual((code, report["ok"], report["pages"], report["raw_files"]), (0, True, 2, 1))
        self.assertEqual(len(report["checks"]), 6)
        self.assertTrue(all(check["ok"] for check in report["checks"].values()))
        self.assertEqual(report["wikilinks"], 2)

    def test_lint_human_output_and_exit_code(self):
        self.build_wiki()
        code, out, err = run_cli(["lint"], root=self.root)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("通过（6/6）", out)

    def test_lint_flags_orphan_page(self):
        self.build_wiki()
        self.add_page("architecture", "gamma", "孤儿页")
        code, report = self.lint_json()
        self.assertEqual(code, 1)
        self.assertEqual(report["checks"]["1_孤儿页"]["violations"], ["architecture/gamma.md"])

    def test_lint_flags_dead_link(self):
        self.build_wiki()
        page = self.root / "wiki" / "architecture" / "alpha.md"
        page.write_text(page.read_text(encoding="utf-8") + "\n参见 [[ghost-page]]。\n", encoding="utf-8")
        code, report = self.lint_json()
        self.assertEqual(code, 1)
        self.assertEqual(report["checks"]["2_死链与重名"]["violations"],
                         [{"page": "architecture/alpha.md", "target": "ghost-page"}])

    def test_lint_flags_duplicate_basename(self):
        self.build_wiki()
        self.add_page("architecture", "dup", "重名甲")
        self.add_page("workflows-and-sop", "dup", "重名乙")
        index = self.root / "wiki" / "index.md"
        index.write_text(index.read_text(encoding="utf-8") + "\n- [[dup]] — 重名\n", encoding="utf-8")
        code, report = self.lint_json()
        violations = report["checks"]["2_死链与重名"]["violations"]
        self.assertEqual(code, 1)
        self.assertIn({"duplicate": "dup"}, violations)
        self.assertIn({"page": "index.md", "target": "dup"}, violations)

    def test_lint_flags_missing_or_broken_anchors(self):
        self.build_wiki()
        self.add_page("architecture", "no-anchor", "无锚点页", anchor=False)
        self.add_page("architecture", "bad-path", "坏路径页",
                      peers=f"\n见 [不存在的原件]({file_uri(self.base / 'missing.md')}#L1)。\n")
        self.add_page("architecture", "bad-line", "越界页", anchor=False,
                      peers=f"\n见 [越界锚点]({file_uri(self.source, '#L1-L999')})。\n")
        index = self.root / "wiki" / "index.md"
        index.write_text(index.read_text(encoding="utf-8")
                         + "\n- [[no-anchor]] — 无锚点页\n- [[bad-path]] — 坏路径页\n- [[bad-line]] — 越界页\n",
                         encoding="utf-8")
        code, report = self.lint_json()
        problems = sorted(item["problem"] for item in report["checks"]["3_溯源锚点"]["violations"])
        self.assertEqual(code, 1)
        self.assertEqual(problems, ["没有 file:/// 原件锚点", "锚点文件不存在", "锚点行号超出文件末尾（共 3 行）"])

    def test_lint_flags_missing_frontmatter_and_h1(self):
        self.build_wiki()
        self.add_page("architecture", "no-front", "缺头页", front="# 缺头页\n\n")
        (self.root / "wiki" / "architecture" / "no-h1.md").write_text(
            PAGE_FRONT.format(title="缺标题页") + f"\n没有一级标题，只有正文（[原件]({file_uri(self.source, '#L2')})）。\n",
            encoding="utf-8")
        index = self.root / "wiki" / "index.md"
        index.write_text(index.read_text(encoding="utf-8") + "\n- [[no-front]] — 缺头页\n- [[no-h1]] — 缺标题页\n",
                         encoding="utf-8")
        code, report = self.lint_json()
        problems = [item["problem"] for item in report["checks"]["3_溯源锚点"]["violations"]]
        self.assertEqual(code, 1)
        self.assertIn("frontmatter 缺 title、updated、tags", problems)
        self.assertIn("缺一级标题", problems)

    def test_lint_flags_oversize_page(self):
        self.build_wiki()
        page = self.root / "wiki" / "architecture" / "alpha.md"
        filler = "\n".join(f"填充第 {i} 行。" for i in range(300))
        page.write_text(page.read_text(encoding="utf-8") + filler + "\n", encoding="utf-8")
        code, report = self.lint_json()
        self.assertEqual(code, 1)
        self.assertEqual(report["checks"]["4_单页体量"]["violations"][0]["page"], "architecture/alpha.md")

    def test_lint_flags_tampered_and_unregistered_raw(self):
        self.build_wiki()
        raw_dir = self.root / "raw"
        with open(next(raw_dir.glob("*-sample-one.md")), "ab") as stream:
            stream.write("被偷偷改了一行\n".encode("utf-8"))
        (raw_dir / "loose.md").write_text("没登记的原件\n", encoding="utf-8")
        code, report = self.lint_json()
        problems = sorted(item["problem"] for item in report["checks"]["5_原件不可变"]["violations"])
        self.assertEqual(code, 1)
        self.assertTrue(any(problem.startswith("原件被改动") for problem in problems))
        self.assertIn("未登记进 manifest.json", problems)

    def test_lint_flags_secret_and_protected_paths(self):
        self.build_wiki()
        fake = "sk" + "-" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
        self.add_page("architecture", "leak", "泄露页", peers=f"\n接口密钥写成了 {fake}。\n")
        index = self.root / "wiki" / "index.md"
        index.write_text(index.read_text(encoding="utf-8") + "\n- [[leak]] — 泄露页\n", encoding="utf-8")
        (self.root / "raw" / "protected.md").write_text("资料来自 某总-乙司销售部/某目录\n", encoding="utf-8")
        code, report = self.lint_json()
        rules = {item["rule"] for item in report["checks"]["6_隐私红线"]["violations"]}
        self.assertEqual(code, 1)
        self.assertEqual(rules, {"密钥-OpenAI", "客户目录-销售区", "公司区-乙司"})
        self.assertNotIn(fake, json.dumps(report, ensure_ascii=False))    # 报告不回显密钥

    def test_company_name_rule_spares_personal_video_workspace(self):
        self.build_wiki()
        self.add_page("architecture", "video", "视频区页", peers="\n分镜脚本见 乙司做视频/分镜.md。\n")
        index = self.root / "wiki" / "index.md"
        index.write_text(index.read_text(encoding="utf-8") + "\n- [[video]] — 视频区页\n", encoding="utf-8")
        code, report = self.lint_json()
        self.assertEqual((code, report["checks"]["6_隐私红线"]), (0, {"ok": True, "violations": []}))
        page = self.root / "wiki" / "architecture" / "video.md"
        page.write_text(page.read_text(encoding="utf-8") + "\n另见 乙司/合同，以及乙司做视频的分镜。\n", encoding="utf-8")
        code, report = self.lint_json()
        self.assertEqual(code, 1)
        self.assertEqual([(item["rule"], item["file"]) for item in report["checks"]["6_隐私红线"]["violations"]],
                         [("公司区-乙司", "wiki/architecture/video.md")])


class StatusTests(WikiCase):
    def test_status_reports_counts_categories_and_recent_log(self):
        self.build_wiki()
        code, out, _ = run_cli(["status", "--json"], root=self.root)
        report = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual((report["raw_files"], report["pages"], report["wikilinks"]), (1, 2, 2))
        self.assertEqual(report["categories"], ["分类一", "分类二"])
        self.assertEqual([entry["title"] for entry in report["recent_log"]], ["建页", "织网", "门禁"])
        self.assertEqual(report["lint"], {"ok": True, "passed": "6/6", "failed": []})
        text = run_cli(["status"], root=self.root)[1]
        self.assertIn("分类：分类一、分类二", text)


class UnitTests(unittest.TestCase):
    def test_html_to_markdown_strips_noise(self):
        html = ("<!doctype html><html><head><title>测试页 &amp; 标题</title><style>p{color:red}</style></head>"
                "<body><nav>导航 首页 <svg><text>图标字</text></svg> 链接</nav><h1>大标题</h1>"
                "<script>var x=1;</script><p>第一段 <b>加粗</b> 文字。</p>"
                "<ul><li>条目一</li><li>条目二</li></ul><pre><code>  keep  indent\n  line2</code></pre>"
                "<footer>页脚 备案号</footer></body></html>")
        title, body = wiki_ops.html_to_markdown(html)
        self.assertEqual(title, "测试页 & 标题")
        for needle in ("# 大标题", "第一段 加粗 文字。", "- 条目一", "- 条目二", "```\n  keep  indent\n  line2\n```"):
            self.assertIn(needle, body)
        for noise in ("var x=1", "color:red", "导航 首页", "图标字", "页脚 备案号"):
            self.assertNotIn(noise, body)

    def test_check_public_url_rejects_non_public_hosts(self):
        addresses = {"localhost": "127.0.0.1", "127.0.0.1": "127.0.0.1", "intranet.example": "10.0.0.5",
                     "lan.example": "192.168.5.38", "v6.example": "fd00::1", "fd00::1": "fd00::1",
                     "public.example": "93.184.216.34"}

        def fake_getaddrinfo(host, *args, **kwargs):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addresses[host], 0))]

        rejected = ("http://localhost/", "http://127.0.0.1/", "http://intranet.example/", "http://lan.example/",
                    "http://[fd00::1]/", "ftp://public.example/x", "file:///x.md")
        with mock.patch.object(wiki_ops.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            for url in rejected:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    wiki_ops.check_public_url(url)
            self.assertIsNone(wiki_ops.check_public_url("https://public.example/a?b=1"))
            with self.assertRaises(socket.gaierror):
                with mock.patch.object(wiki_ops.socket, "getaddrinfo", side_effect=socket.gaierror("解析失败")):
                    wiki_ops.check_public_url("https://nx.example/")

    def test_slugify_handles_chinese_and_ascii_titles(self):
        self.assertEqual(wiki_ops.slugify("LLM Wiki pattern notes"), "llm-wiki-pattern-notes")
        self.assertEqual(wiki_ops.slugify("LLM Wiki 模式要点"), "llm-wiki")
        self.assertTrue(wiki_ops.slugify("纯中文标题").startswith("note-"))

    def test_redirect_to_non_public_target_is_refused(self):
        def fake_getaddrinfo(host, *args, **kwargs):
            if re.fullmatch(r"[\d.]+", host):          # IP 字面量原样返回，其余按主机名给固定地址
                address = host
            else:
                address = "10.0.0.5" if host == "intranet.example" else "93.184.216.34"
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]

        handler = wiki_ops.CheckedRedirect()
        with mock.patch.object(wiki_ops.socket, "getaddrinfo", side_effect=fake_getaddrinfo):
            request = urllib.request.Request("https://example.com/a")
            with self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "Found", {}, "http://127.0.0.1/admin")
            with self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "Found", {}, "https://intranet.example/x")
            target = handler.redirect_request(request, None, 302, "Found", {}, "https://public.example/b")
            self.assertEqual(target.full_url, "https://public.example/b")

    def test_detect_block_leaves_ordinary_text_alone(self):
        text = "讨论登录与验证码设计的普通笔记。" * 80
        self.assertIsNone(wiki_ops.detect_block("普通标题", text))
        self.assertIn("登录后阅读", wiki_ops.detect_block("专栏", "很短的摘要。登录后阅读全文。"))


if __name__ == "__main__":
    unittest.main()
