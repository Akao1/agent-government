# -*- coding: utf-8 -*-
"""状态层钩子与命令行的行为测试：临时目录＋模拟钩子输入，跑真实脚本。

运行（在本目录）: python -X utf8 -m unittest test_state_hooks -v
（也可在仓库上层用 unittest discover -s <本目录> -p "test_state_hooks.py"）
"""
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from datetime import date

import agy_state
import state_common as C

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
SESSION = "sess_aaaaaaaa-bbbb-cccc-dddd-eeeeffff0000"


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="state-test-")
        self.proj = os.path.join(self.t, "proj")
        os.makedirs(os.path.join(self.proj, ".workspace-memory"))
        self.prefs = self.put("prefs.md", "# 偏好\n\n## 个人核心事实·必读层\n\n- **教育背景**：测试\n\n## 下一节\n内容\n")
        self.status = self.put("status.md", "# 现状\n\n## AI 工具与账号\n\n- 测试节点：甲｜2026-12-04｜测试｜已确认\n")
        self.log = os.path.join(self.t, "log.md")
        self.company = os.path.join(self.t, "公司区")     # 公司区样例目录也放在临时目录里
        self.gov = self.put("gov.json", json.dumps({
            "excluded": [{"path": self.company}], "workspaces": [{"path": self.proj}]}))
        self.err = os.path.join(self.t, "err.log")
        self.said = os.path.join(self.t, "said.md")
        self.env = dict(os.environ)
        self.env.pop("ZCODE_PROJECT_DIR", None)
        self.env.update({
            "CLAUDE_PROJECT_DIR": self.proj, "PYTHONUTF8": "1",
            "STATE_STATUS_FILE": self.status, "STATE_LOG_FILE": self.log,
            "STATE_PREFS_FILE": self.prefs, "STATE_GOV_FILE": self.gov, "STATE_ERR_LOG": self.err,
            "STATE_SAID_FILE": self.said,   # 原话存档必须隔离，否则测试会写进默认的存档文件
        })

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def inject(self, **payload):
        """跑一次会话启动注入（顺带建起本会话的快照）。"""
        data = {"session_id": SESSION, "source": "startup"}
        data.update(payload)
        return self.hook("state_inject.py", data)

    def said_entries(self):
        """测试存档里的条目数（按标题行数）。"""
        return sum(1 for line in self.read(self.said).split("\n") if line.startswith("### ")) if os.path.exists(self.said) else 0

    def put(self, name, text):
        p = os.path.join(self.t, name)
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return p

    def read(self, p):
        with io.open(p, "r", encoding="utf-8") as f:
            return f.read()

    def hook(self, script, payload, project=None, env=None, args=()):
        e = dict(env or self.env)
        if project is not None:
            e["CLAUDE_PROJECT_DIR"] = project
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, script), *args], input=json.dumps(payload),
                           capture_output=True, text=True, encoding="utf-8", env=e, cwd=self.t)
        return r.returncode, r.stdout

    def obj(self, out):
        return json.loads(out) if out.strip() else None

    def ctx(self, out):
        return self.obj(out)["hookSpecificOutput"]["additionalContext"]

    def store(self, *args):
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_store.py"), "--project", self.proj, *args],
                           capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.t)
        return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else {})

    def raw(self, *args):
        """不预置任何参数，原样执行 state_store.py。"""
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_store.py"), *args],
                           capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.t)
        out = json.loads(r.stdout) if r.stdout.strip().startswith("{") else {"stderr": r.stderr.strip()[-300:]}
        return r.returncode, out

    def pend(self, session=SESSION):
        return C._read_json(C.pending_path(self.proj, session), None)


class InjectTest(Base):
    def test_normal(self):
        """2026-12-06 记忆体系 2.0：偏好全文注入（多个小节都在），必读层仍是第一节的标题；现状与三选一指引照旧。"""
        rc, out = self.inject()
        o = self.obj(out)
        self.assertEqual(rc, 0)
        self.assertEqual(o["hookSpecificOutput"]["hookEventName"], "SessionStart")
        ctx = o["hookSpecificOutput"]["additionalContext"]
        for must in ("个人核心事实·必读层", "下一节", "测试节点：甲", "状态层规则", "state_store.py"):
            self.assertIn(must, ctx)
        for word in ("set", "rule", "resolve", "dismiss"):
            self.assertIn(C.STORE_CMD + " " + word, ctx)
        self.assertLess(ctx.index("个人核心事实·必读层"), ctx.index("下一节"))
        seen = C._read_json(C.seen_path(self.proj, SESSION), None)
        self.assertIsNotNone(seen, "启动注入要建本会话快照")
        self.assertEqual(seen, {"prefs": C.file_stamp(self.prefs), "status": C.file_stamp(self.status)})

    def test_pref_over_cap_is_truncated(self):
        body = "# 偏好\n\n## 个人核心事实·必读层\n\n" + "\n".join(f"- 规则{i}：值{i}｜2026-12-06｜测试" for i in range(130)) + "\n"
        self.put("prefs.md", body)
        env = dict(self.env, STATE_PREFS_FILE=os.path.join(self.t, "prefs.md"))
        rc, out = self.hook("state_inject.py", {"session_id": SESSION}, env=env)
        ctx = self.ctx(out)
        self.assertIn("preferences.md超 100 行已截断", ctx)
        self.assertIn("规则95：", ctx)       # 前 4 行是标题与小节名，再留 96 条
        self.assertNotIn("规则96：", ctx)

    def test_company_zone_is_skipped(self):
        rc, out = self.hook("state_inject.py", {"session_id": SESSION}, project=os.path.join(self.company, "子目录"))
        self.assertEqual((rc, out), (0, ""))

    def test_missing_status_is_reported(self):
        env = dict(self.env, STATE_STATUS_FILE=os.path.join(self.t, "nope.md"))
        rc, out = self.hook("state_inject.py", {"session_id": SESSION}, env=env)
        self.assertIn("现状文件不存在", self.ctx(out))

    def test_over_cap_is_truncated(self):
        body = "# 现状\n\n## 测试\n\n" + "\n".join(f"- 节点{i}：值{i}｜2026-12-04｜测试｜已确认" for i in range(130)) + "\n"
        self.put("status.md", body)
        env = dict(self.env, STATE_STATUS_FILE=os.path.join(self.t, "status.md"))
        rc, out = self.hook("state_inject.py", {"session_id": SESSION}, env=env)
        ctx = self.ctx(out)
        self.assertIn("已截断", ctx)
        self.assertNotIn("节点125：", ctx)


class FlagTest(Base):
    def test_plain_message_is_silent(self):
        """启动注入之后，没命中词表的普通消息不输出（2026-12-06 起首句会补注现行表，见 RefreshTest）。"""
        self.inject()
        rc, out = self.hook("state_flag.py", {"prompt": "继续", "session_id": SESSION})
        self.assertEqual((rc, out), (0, ""))
        self.assertIsNone(self.pend())

    def test_keyword_hit_flags_and_reminds(self):
        rc, out = self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        o = self.obj(out)
        self.assertEqual(o["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn("换成", self.ctx(out))
        items = self.pend()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "keyword")

    def test_same_message_is_deduplicated(self):
        for _ in range(2):
            self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        self.assertEqual(len(self.pend()["items"]), 1)

    def test_explicit_marker_needs_no_keyword(self):
        rc, out = self.hook("state_flag.py", {"prompt": "记一下：测试节点是丙", "session_id": SESSION})
        self.assertIn("固定说法", self.ctx(out))
        self.assertEqual(self.pend()["items"][0]["kind"], "explicit")

    def test_false_positive_still_reminds(self):
        """E3：命中词表但并非变更（真实存档里出现过的句式），仍然提醒，由 resolve 结案。"""
        rc, out = self.hook("state_flag.py", {"prompt": "你觉得是否需要改为树状记忆", "session_id": SESSION})
        self.assertIn("状态对账", self.ctx(out))

    def test_rule_like_hit_is_marked_rule(self):
        """2026-12-08：命中规矩类口语的标记记为 rule（resolve 放不走）；账单动词仍是 keyword，“记一下：”仍是 explicit。"""
        self.hook("state_flag.py", {"prompt": "先不要直接编辑旧稿", "session_id": SESSION})
        self.assertEqual(self.pend()["items"][0]["kind"], "rule")
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        self.hook("state_flag.py", {"prompt": "记一下：测试节点改为丙", "session_id": SESSION})
        self.assertEqual([it["kind"] for it in self.pend()["items"][1:]], ["keyword", "explicit"])

    def test_company_zone_is_skipped(self):
        rc, out = self.hook("state_flag.py", {"prompt": "我已经换成乙了", "session_id": SESSION},
                            project=os.path.join(self.company, "子目录"))
        self.assertEqual((rc, out), (0, ""))

    def test_keyword_calibration(self):
        """按真实存档里出现过的句式锁定误报与漏报边界；人名与个人情节已换成化名（2026-12-05，该文件随备份仓库外传）。"""
        for fp in ("这个u是不是有点差了", "目前有哪些已经查清的", "如果公司让我调岗，补贴怎么办", "差不多好了",
                   "有些问题我回答不了", "电脑已经不堪重负了", "这让人受不了了",
                   "这个数我拿不准，可能不准确", "不得因可能不准而扣下不报"):
            self.assertEqual(C.find_hits(fp), [], fp)
        self.assertIn("禁令:不准", C.find_hits("以后不准乱改配置"))
        self.assertIn("模式1", C.find_hits("GLM 我不续了"))
        self.assertIn("模式2", C.find_hits("某公司一期和二期都已经签约了"))
        self.assertEqual(C.find_hits("我已经明确告知已经购买了pro季卡"), ["买了", "模式2"])


class StopTest(Base):
    def payload(self):
        return {"session_id": SESSION}

    def test_passes_without_pending(self):
        rc, out = self.hook("state_stop.py", self.payload())
        self.assertEqual((rc, out), (0, ""))

    def test_blocks_when_pending(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        rc, out = self.hook("state_stop.py", self.payload())
        o = self.obj(out)
        self.assertIs(o["continue"], True)
        self.assertIn("我已经把测试节点换成乙了", o["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(o["hookSpecificOutput"]["hookEventName"], "Stop")
        self.assertEqual(self.pend()["nudges"], 1)

    def test_passes_after_resolve(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        self.store("resolve", "--session", SESSION, "--note", "核对过，无变更")
        rc, out = self.hook("state_stop.py", self.payload())
        self.assertEqual((rc, out), (0, ""))

    def test_gives_up_after_max_nudges(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        self.assertIs(self.obj(self.hook("state_stop.py", self.payload())[1])["continue"], True)
        self.assertIs(self.obj(self.hook("state_stop.py", self.payload())[1])["continue"], True)
        rc, out = self.hook("state_stop.py", self.payload())
        self.assertEqual((rc, out), (0, ""))
        recs = [json.loads(x) for x in self.read(os.path.join(C.pending_dir(self.proj), "resolved.jsonl")).splitlines()]
        self.assertEqual([r["kind"] for r in recs], ["over_limit"])

    def test_company_zone_is_skipped(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        rc, out = self.hook("state_stop.py", self.payload(), project=self.company)
        self.assertEqual((rc, out), (0, ""))


class StoreTest(Base):
    def test_add_then_replace(self):
        rc, r1 = self.store("set", "--key", "GLM 套餐", "--value", "Pro 季卡", "--section", "AI 工具与账号", "--basis", "用户原话")
        self.assertTrue(r1["ok"])
        self.assertIsNone(r1["old"])
        rc, r2 = self.store("set", "--key", "GLM 套餐", "--value", "Max 年卡", "--tool", "ZCode")
        self.assertEqual(r2["old"], "Pro 季卡")
        text = self.read(self.status)
        self.assertEqual(text.count("- GLM 套餐："), 1)
        self.assertIn("- GLM 套餐：Max 年卡｜", text)
        self.assertIn("## AI 工具与账号\n\n- 测试节点", text)
        self.assertEqual(len(self.read(self.log).splitlines()), 3)

    def test_set_clears_pending(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        rc, r = self.store("set", "--key", "测试节点", "--value", "乙", "--session", SESSION, "--tool", "ZCode")
        self.assertEqual(r["pending_cleared"], 1)
        self.assertEqual(r["old"], "甲")
        self.assertIsNone(self.pend())
        self.assertEqual(self.hook("state_stop.py", {"session_id": SESSION})[1], "")

    def test_unconfirmed_flag(self):
        self.store("set", "--key", "新节点", "--value", "某值", "--unconfirmed")
        rc, r = self.store("get", "--key", "新节点")
        self.assertEqual(r["node"]["conf"], "待确认")

    def test_get_and_list(self):
        rc, r = self.store("get", "--key", "测试节点")
        self.assertEqual((r["found"], r["node"]["value"]), (True, "甲"))
        rc, r = self.store("get", "--key", "不存在")
        self.assertEqual((rc, r["found"]), (1, False))
        rc, r = self.store("list")
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["nodes"][0]["section"], "AI 工具与账号")

    def test_cap_warning(self):
        for i in range(125):
            self.store("set", "--key", f"节点{i}", "--value", str(i))
        rc, r = self.store("set", "--key", "超限", "--value", "x")
        self.assertTrue(r["cap_warning"])


class SpokenRuleTest(Base):
    """2026-12-06 记忆体系 2.0：用户定规矩、纠偏、划边界的三类口语（词表按真实存档口语校准）。"""

    def test_real_sentences_hit(self):
        # 句式取自真实存档，业务词已换掉
        for text, label in (("你搞反了，是先出方案再动手", "纠偏"), ("旧稿不要改动，保留最优版本", "禁令"),
                            ("将记忆体系与反重力打通", "定规"), ("对其开放", "定规"),
                            ("把这个流程作为一个标准的sop", "定规"), ("先不要直接编辑", "禁令")):
            self.assertTrue(any(h.startswith(label + ":") for h in C.find_hits(text)), (text, C.find_hits(text)))

    def test_plain_instructions_stay_silent(self):
        for text in ("你看下回执", "继续", "跑一下测试", "这个方案可以，按计划推进", "帮我看看这段代码哪里有问题"):
            self.assertEqual(C.find_hits(text), [], text)

    def test_reminder_shows_rule_labels(self):
        ctx = self.ctx(self.hook("state_flag.py", {"prompt": "你理解反了，先不要直接编辑旧稿", "session_id": SESSION})[1])
        self.assertIn("纠偏:理解反了", ctx)
        self.assertIn("禁令:不要直接编辑", ctx)

    def test_correction_and_ban_colloquial(self):
        """2026-12-08：『不是…，是…』的认知纠偏与『别再』的禁令边界（原来只认『不是…而是』与『别动／别改』）。"""
        self.assertIn("纠偏:不是销售方向，是", C.find_hits("不是销售方向，是解决方案工程师"))
        self.assertIn("禁令:别再", C.find_hits("以后别再直接改我文件"))
        self.assertIn("禁令:禁止", C.find_hits("禁止硬编码客户名"))
        self.assertTrue(C.rule_like(C.find_hits("以后所有表格一律不超过三列")))
        self.assertFalse(C.rule_like(C.find_hits("我已经买了pro季卡")))
        self.assertEqual(C.find_hits("这个趋势判断可能不准，我也拿不准"), [])
        self.assertEqual(C.find_hits("这个u是不是有点差了"), [])


class ResolveGuardTest(Base):
    """2026-12-08：规矩和纠偏不得拿 resolve 放跑（家规早已写明，此前程序不拦）；词撞上的误判走 dismiss 并留痕。"""

    def resolved(self):
        return [json.loads(x) for x in self.read(os.path.join(C.pending_dir(self.proj), "resolved.jsonl")).splitlines()]

    def test_resolve_refuses_rule_flag(self):
        self.hook("state_flag.py", {"prompt": "以后别再直接改我文件", "session_id": SESSION})
        rc, r = self.store("resolve", "--session", SESSION, "--note", "核对过，无变更")
        self.assertEqual((rc, r["ok"], r["blocked"], r["cleared"]), (1, False, True, 0))
        self.assertEqual(r["rule_items"], 1)
        self.assertIn("以后别再直接改我文件", r["excerpts"][0])
        self.assertEqual(len(self.pend()["items"]), 1)                    # 标记原样留着
        self.assertIs(self.obj(self.hook("state_stop.py", {"session_id": SESSION})[1])["continue"], True)

    def test_resolve_still_clears_ordinary_flags(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        rc, r = self.store("resolve", "--session", SESSION, "--note", "核对过，无变更")
        self.assertEqual((rc, r["ok"], r["cleared"]), (0, True, 1))
        self.assertIsNone(self.pend())

    def test_rule_settles_rule_flag(self):
        self.hook("state_flag.py", {"prompt": "以后别再直接改我文件", "session_id": SESSION})
        rc, r = self.store("rule", "--key", "改文件边界", "--value", "先出方案再动手", "--session", SESSION, "--tool", "ZCode")
        self.assertEqual((rc, r["ok"], r["pending_cleared"]), (0, True, 1))
        self.assertIsNone(self.pend())
        self.assertEqual(self.resolved()[-1]["kind"], "rule")

    def test_dismiss_needs_reason_and_leaves_trace(self):
        self.hook("state_flag.py", {"prompt": "不是价格问题，是信任问题", "session_id": SESSION})
        rc, _ = self.raw("dismiss", "--project", self.proj, "--session", SESSION)
        self.assertEqual(rc, 2)                                             # --reason 必填
        rc, r = self.store("dismiss", "--session", SESSION, "--reason", "在讨论客户顾虑，不是立规矩")
        self.assertEqual((rc, r["ok"], r["cleared"]), (0, True, 1))
        self.assertIsNone(self.pend())
        self.assertEqual(self.hook("state_stop.py", {"session_id": SESSION})[1], "")
        rec = self.resolved()[-1]
        self.assertEqual((rec["kind"], rec["note"]), ("dismissed", "在讨论客户顾虑，不是立规矩"))
        self.assertNotIn("- 规则名", self.read(self.prefs))                 # 误判不往偏好表里写假规矩

    def test_dismiss_refuses_explicit_marker(self):
        self.hook("state_flag.py", {"prompt": "记一下：软考报名下周开始", "session_id": SESSION})
        rc, r = self.store("dismiss", "--session", SESSION, "--reason", "随手写的")
        self.assertEqual((rc, r["ok"], r["blocked"]), (1, False, True))
        self.assertEqual(len(self.pend()["items"]), 1)

    def test_explicit_wins_over_rule_words(self):
        """“记一下”与规矩类词同时命中（2026-12-08 审读修复）：标记仍记 explicit，dismiss 与 resolve 都拒绝，只能 rule 或 set 结案。"""
        self.hook("state_flag.py", {"prompt": "记一下：以后别动我的文件", "session_id": SESSION})
        self.assertEqual(self.pend()["items"][0]["kind"], "explicit")
        rc, r = self.store("dismiss", "--session", SESSION, "--reason", "随手写的")
        self.assertEqual((rc, r["ok"], r["blocked"]), (1, False, True))
        rc, r = self.store("resolve", "--session", SESSION, "--note", "核对过，无变更")
        self.assertEqual((rc, r["ok"], r["blocked"]), (1, False, True))
        self.assertEqual(len(self.pend()["items"]), 1)                    # 明确指令撤销不了，也放跑不了

    def test_dismiss_refuses_blank_reason(self):
        self.hook("state_flag.py", {"prompt": "不是价格问题，是信任问题", "session_id": SESSION})
        rc, r = self.store("dismiss", "--session", SESSION, "--reason", "   ")
        self.assertEqual((rc, r["ok"], r["blocked"]), (2, False, True))    # 只有空格不算理由
        self.assertEqual(len(self.pend()["items"]), 1)


class RuleTest(Base):
    """2026-12-06 记忆体系 2.0：长期规矩槽 rule——preferences.md 一行一条、同名原地覆盖。"""

    def test_add_then_replace_in_place(self):
        rc, r1 = self.store("rule", "--key", "规则甲", "--value", "口径一", "--basis", "用户原话")
        self.assertEqual((rc, r1["ok"], r1["old"], r1["where"]), (0, True, None, "added under 执行与架构铁律"))
        self.assertTrue(self.read(self.prefs).rstrip("\n").endswith(f"## 执行与架构铁律\n- 规则甲：口径一｜{date.today().isoformat()}｜用户原话"))
        rc, r2 = self.store("rule", "--key", "规则甲", "--value", "口径二")
        self.assertEqual((r2["old"], r2["where"]), ("口径一", "replaced"))
        self.assertEqual(self.read(self.prefs).count("- 规则甲："), 1)
        self.assertIn("- 规则甲：口径二｜", self.read(self.prefs))
        self.assertIn("- **教育背景**：测试", self.read(self.prefs))    # 必读层原样

    def test_existing_rule_keeps_its_section(self):
        self.store("rule", "--key", "规则乙", "--value", "三", "--section", "下一节")
        self.assertIn("## 下一节\n内容\n- 规则乙：三｜", self.read(self.prefs))
        rc, r = self.store("rule", "--key", "规则乙", "--value", "四")
        self.assertEqual((r["old"], r["where"]), ("三", "replaced"))
        self.assertIn("## 下一节\n内容\n- 规则乙：四｜", self.read(self.prefs))
        self.assertNotIn("## 执行与架构铁律", self.read(self.prefs))     # 同名覆盖不另建小节

    def test_rule_is_logged_and_settles_pending(self):
        self.hook("state_flag.py", {"prompt": "先不要直接编辑旧稿", "session_id": SESSION})
        self.assertIsNotNone(self.pend())
        rc, r = self.store("rule", "--key", "旧稿改动", "--value", "不许直接编辑", "--session", SESSION, "--tool", "ZCode")
        self.assertEqual((rc, r["ok"], r["pending_cleared"]), (0, True, 1))
        self.assertIsNone(self.pend())
        self.assertEqual(self.hook("state_stop.py", {"session_id": SESSION})[1], "")
        recs = [json.loads(x) for x in self.read(os.path.join(C.pending_dir(self.proj), "resolved.jsonl")).splitlines()]
        self.assertEqual(recs[-1]["kind"], "rule")
        lines = self.read(self.log).splitlines()
        self.assertTrue(lines[0].startswith("# 状态变更留痕"))
        self.assertEqual(len(lines), 2)
        parts = lines[1].split("｜")
        self.assertEqual((len(parts), parts[3], parts[4], parts[5]), (6, "[规则]旧稿改动", "（无） → 不许直接编辑", "用户原话"))
        # 自己刚改的偏好记进快照，下一轮不刷自己
        self.assertEqual(C.read_seen(self.proj, SESSION), {"prefs": C.file_stamp(self.prefs), "status": C.file_stamp(self.status)})

    def test_fields_are_sanitized_and_cap_warns(self):
        rc, r = self.store("rule", "--key", "注意：规则", "--value", "甲｜乙")
        self.assertEqual((r["key"], r["new"], r["sanitized"]), ("注意∶规则", "甲／乙", True))
        body = "# 偏好\n\n## 个人核心事实·必读层\n\n" + "\n".join(f"- 规则{i}：值" for i in range(104)) + "\n"
        self.put("prefs.md", body)
        rc, r = self.store("rule", "--key", "新规则", "--value", "值")
        self.assertIs(r["cap_warning"], True)


class SummaryTest(Base):
    """2026-12-06 记忆体系 2.0：summary 一次拉齐两份现行表全文（DSH 没有启动钩子，开工先跑这一条）。"""

    def test_json_prints_both_tables(self):
        rc, r = self.store("summary", "--json")
        self.assertEqual(rc, 0)
        self.assertIs(r["ok"], True)
        self.assertIn("- **教育背景**：测试", r["preferences"])
        self.assertIn("下一节", r["preferences"])       # 不再只取必读层一节
        self.assertIn("测试节点：甲", r["status"])

    def test_plain_text(self):
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_store.py"), "summary", "--project", self.proj],
                           capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.t)
        self.assertEqual(r.returncode, 0)
        self.assertIn(self.prefs + "（现行全文）", r.stdout)
        self.assertIn(self.status + "（现行全文）", r.stdout)
        self.assertIn("测试节点：甲", r.stdout)

    def test_company_zone_is_skipped(self):
        rc, r = self.raw("summary", "--project", self.company)
        self.assertEqual((rc, r.get("ok"), r.get("skipped")), (0, True, True))


class RefreshTest(Base):
    """2026-12-06 记忆体系 2.0：老会话跨窗口热刷新——别的窗口改了现行表，下一句补注全文；自己改的不刷。"""

    def flag(self, prompt="继续"):
        return self.hook("state_flag.py", {"prompt": prompt, "session_id": SESSION})

    def test_external_change_is_injected_once(self):
        self.inject()
        self.put("status.md", "# 现状\n\n## AI 工具与账号\n\n- 测试节点：乙乙｜2026-12-06｜用户原话｜已确认\n")
        rc, out = self.flag()
        ctx = self.ctx(out)
        self.assertEqual(self.obj(out)["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn(C.REFRESH_TITLE, ctx)
        self.assertIn("被其他窗口或工具改过：status", ctx)
        self.assertIn("--- " + self.status + " 现行全文 ---", ctx)
        self.assertIn("测试节点：乙乙", ctx)
        self.assertNotIn("状态对账", ctx)
        self.assertIsNone(self.pend())
        self.assertEqual(self.flag(), (0, ""))          # 刷过一次就不再刷

    def test_own_change_is_not_refreshed(self):
        self.inject()
        self.store("set", "--key", "测试节点", "--value", "乙", "--session", SESSION, "--tool", "ZCode")
        self.assertEqual(self.flag(), (0, ""))

    def test_session_without_snapshot_gets_tables_once(self):
        ctx = self.ctx(self.flag()[1])
        self.assertIn(C.REFRESH_TITLE, ctx)
        self.assertIn("本会话还没有快照", ctx)
        self.assertIn("- **教育背景**：测试", ctx)
        self.assertIn("测试节点：甲", ctx)
        self.assertEqual(self.flag(), (0, ""))

    def test_only_changed_table_is_attached(self):
        self.inject()
        with io.open(self.prefs, "a", encoding="utf-8", newline="\n") as f:
            f.write("\n- 新规矩：值｜2026-12-06｜测试\n")
        ctx = self.ctx(self.flag()[1])
        self.assertIn("--- " + self.prefs + " 现行全文 ---", ctx)
        self.assertIn("新规矩：值", ctx)
        self.assertNotIn(self.status + " 现行全文", ctx)

    def test_refresh_merges_with_keyword_reminder(self):
        self.inject()
        self.put("status.md", "# 现状\n\n## AI 工具与账号\n\n- 测试节点：乙乙｜2026-12-06｜用户原话｜已确认\n")
        ctx = self.ctx(self.flag("我已经把测试节点换成丙了")[1])
        self.assertIn(C.REFRESH_TITLE, ctx)
        self.assertIn("测试节点：乙乙", ctx)
        self.assertIn("状态对账", ctx)
        self.assertLess(ctx.index(C.REFRESH_TITLE), ctx.index("状态对账"))
        self.assertEqual(len(self.pend()["items"]), 1)

    def test_snapshot_is_not_a_pending_marker(self):
        self.inject()
        self.assertTrue(os.path.exists(C.seen_path(self.proj, SESSION)))
        self.assertEqual(self.hook("state_stop.py", {}), (0, ""))
        rc, r = self.store("pending")
        self.assertEqual((rc, r["count"]), (0, 0))


class ArchiveSaidTest(Base):
    """2026-12-06 记忆体系 2.0：用户原话改由状态层钩子存档（取代旧插件），文件读写都在 state_common 里。"""

    def test_hook_appends_once_per_sentence(self):
        self.hook("state_flag.py", {"prompt": "记一下：测试节点改为丙", "session_id": SESSION})
        self.assertEqual(self.said_entries(), 1)
        text = self.read(self.said)
        self.assertTrue(text.startswith(C.SAID_HEAD + "\n\n### "), text[:80])
        self.assertRegex(text, r"### \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · proj · " + SESSION[:40] + r" · [0-9a-f]{8}" + "\n记一下：测试节点改为丙\n$")
        # 没命中词表的普通消息同样存档；同一句重复不重复存
        self.hook("state_flag.py", {"prompt": "继续", "session_id": SESSION})
        self.hook("state_flag.py", {"prompt": "记一下：测试节点改为丙", "session_id": SESSION})
        self.assertEqual(self.said_entries(), 2)
        self.assertEqual(self.read(self.said).count("记一下：测试节点改为丙"), 1)

    def test_company_zone_and_empty_prompt_are_not_archived(self):
        self.hook("state_flag.py", {"prompt": "记一下：测试", "session_id": SESSION},
                  project=os.path.join(self.company, "子目录"))
        self.hook("state_flag.py", {"prompt": "", "session_id": SESSION})
        self.assertFalse(os.path.exists(self.said))

    def test_overlong_prompt_is_truncated_and_marked(self):
        self.hook("state_flag.py", {"prompt": "甲" * (C.SAID_MAX_CHARS + 1), "session_id": SESSION})
        self.assertIn("[超长截断：原文超过 50000 字符]", self.read(self.said))
        self.assertEqual(self.said_entries(), 1)

    def test_sweep_reads_hook_archive(self):
        for text in ("记一下：测试节点改为丙", "继续"):
            self.hook("state_flag.py", {"prompt": text, "session_id": SESSION})
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_sweep.py"), "--days", "30",
                            "--said", self.said, "--json"], capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.t)
        d = json.loads(r.stdout)
        self.assertEqual((d["ok"], d["stats"]["entries_total"], d["stats"]["flagged"]), (True, 2, 1))
        self.assertEqual((d["rows"][0]["zone"], d["rows"][0]["state"]), ("proj", "待处理中"))

    def test_antigravity_path_archives_too(self):
        p = {"conversationId": SESSION, "rootConversationId": SESSION, "cwd": "", "workspacePaths": [self.proj],
             "lastUserInput": "继续", "hookEventName": "PreInvocation", "invocationNum": 0}
        self.hook("agy_state.py", p, args=["flag"])
        self.assertEqual(self.said_entries(), 1)


class SweepTest(Base):
    def test_reports_unhandled_only(self):
        # 钩子现在也往存档追加条目，所以夹具要在跑完钩子之后再写
        self.hook("state_flag.py", {"prompt": "我已经换成丙了", "session_id": "sess_r3"})
        self.store("resolve", "--session", "sess_r3", "--note", "核对过，无变更")
        self.put("said.md", (
            "# 用户说过的话\n\n### 2026-12-04 17:00:00 · 工作区甲 · sess_r1 · aaaaaaaa\n我已经把甲换成乙了\n\n"
            "### 2026-12-04 17:01:00 · 工作区甲 · sess_r2 · bbbbbbbb\n继续\n\n"
            "### 2026-12-04 17:02:00 · 工作区甲 · sess_r3 · cccccccc\n我已经换成丙了\n\n"
            "### 2026-12-04 10:03:00 · 公司区 · sess_r4 · dddddddd\n我已经换成丁了\n\n"
            "### 2026-12-04 10:04:00 · 工作区甲 · sess_r5 · eeeeeeee\n知识库维护改为闲时任务\n\n"
            "### 2026-12-04 17:05:00 · 工作区甲 · sess_r6 · ffffffff\n[超长截断：原文超过 50000 字符]我已经买了X\n\n"))
        e = dict(self.env, STATE_GOV_FILE=self.gov)
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_sweep.py"), "--days", "30",
                            "--said", self.said, "--json"], capture_output=True, text=True, encoding="utf-8", env=e, cwd=self.t)
        d = json.loads(r.stdout)
        s = d["stats"]
        self.assertEqual((s["in_window"], s["company_skipped"], s["flagged"]), (5, 1, 4))
        self.assertEqual((s["resolved"], s["unhandled"], s["pre_live"], s["truncated"]), (1, 1, 1, 1))
        self.assertEqual([x["state"] for x in d["rows"]],
                         ["未处理", "已结案：noop", "上线前（历史句）", "超长截断（存档文本不完整，无法对账）"])

    def test_real_archive_calibration(self):
        """只读：在默认 user-said 存档上统计词表命中情况，供调词表；不作断言，没有存档就跳过。"""
        real = C.SAID_FILE
        if not os.path.exists(real):
            self.skipTest("默认存档不存在")
        e = dict(self.env)
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_sweep.py"), "--days", "400",
                            "--said", real, "--project", self.proj, "--json"], capture_output=True, text=True, encoding="utf-8", env=e, cwd=self.t)
        d = json.loads(r.stdout)
        print("\n[词表校准·真实存档只读] ", json.dumps(d["stats"], ensure_ascii=False))
        for x in d["rows"][:12]:
            print("   命中:", x["hits"], "|", x["excerpt"][:50])


class ReviewFixTest(Base):
    """独立审读后的修订（P2-1、P3-1 到 P3-6、P3-8）。"""

    def test_explicit_marker_requires_colon(self):
        self.inject()   # 先建快照，否则首句会补注一次现行表
        for chatter in ("让我记一下这个教训", "我记一下账", "你帮我记一下行吗"):
            self.assertEqual(self.hook("state_flag.py", {"prompt": chatter, "session_id": SESSION})[1], "", chatter)
        self.hook("state_flag.py", {"prompt": "记一下:半角冒号也算", "session_id": SESSION})
        self.assertEqual(self.pend()["items"][0]["kind"], "explicit")

    def test_fullwidth_bar_in_value_is_sanitized(self):
        rc, r = self.store("set", "--key", "某节点", "--value", "A｜B", "--basis", "依据｜带竖线")
        self.assertTrue(r["sanitized"])
        self.assertEqual((r["new"], r["old"]), ("A／B", None))
        rc, g = self.store("get", "--key", "某节点")
        self.assertEqual(g["node"]["value"], "A／B")
        self.assertEqual(sum(1 for x in self.read(self.status).split("\n") if x.startswith("# ")), 1)
        for line in self.read(self.log).splitlines()[1:]:
            self.assertEqual(len(line.split("｜")), 6, line)

    def test_fullwidth_colon_in_key_is_sanitized(self):
        self.store("set", "--key", "注意：紧急", "--value", "V2")
        rc, g = self.store("get", "--key", "注意∶紧急")
        self.assertEqual((g["found"], g["node"]["value"]), (True, "V2"))
        rc, g2 = self.store("get", "--key", "注意：紧急")
        self.assertEqual((g2["found"], g2["key"]), (True, "注意∶紧急"))

    def test_bom_does_not_duplicate_header(self):
        with io.open(self.status, "w", encoding="utf-8-sig", newline="\n") as f:
            f.write("# 现状\n\n## 测试\n\n- 甲：一｜2026-12-04｜测试｜已确认\n")
        self.store("set", "--key", "乙", "--value", "二")
        self.assertEqual(self.read(self.status).count("# 现状（只存现在的值"), 0)
        self.assertEqual(self.read(self.status).count("# 现状"), 1)

    def test_stale_lock_does_not_block(self):
        lock = self.status + ".lock"
        with io.open(lock, "w") as f:
            f.write("")
        old = time.time() - 60
        os.utime(lock, (old, old))
        rc, r = self.store("set", "--key", "丙", "--value", "三")
        self.assertTrue(r["ok"])
        self.assertFalse(os.path.exists(lock))

    def test_resolve_without_pending_is_ok(self):
        rc, r = self.store("resolve", "--session", "sess_none", "--note", "核对过，无变更")
        self.assertEqual((rc, r["ok"], r["cleared"]), (0, True, 0))
        recs = [json.loads(x) for x in self.read(os.path.join(C.pending_dir(self.proj), "resolved.jsonl")).splitlines()]
        self.assertEqual((recs[0]["kind"], recs[0]["items"]), ("noop", []))

    def test_stop_without_session_id_uses_newest_pending(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        o = self.obj(self.hook("state_stop.py", {})[1])
        self.assertIs(o["continue"], True)
        self.assertIn("no session_id", self.read(self.err))

    def test_session_defaults_to_env(self):
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        e = dict(self.env, CLAUDE_SESSION_ID=SESSION)
        r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, "state_store.py"), "--project", self.proj,
                            "set", "--key", "测试节点", "--value", "乙"], capture_output=True, text=True, encoding="utf-8", env=e, cwd=self.t)
        self.assertEqual(json.loads(r.stdout)["pending_cleared"], 1)
        self.assertIsNone(self.pend())


class ReminderTemplateTest(Base):
    """新会话实测发现的缺陷：钩子提醒把 --project 写在子命令后面，照抄执行报错。"""

    def test_project_accepted_after_subcommand(self):
        rc, r = self.raw("set", "--project", self.proj, "--key", "测试节点", "--value", "乙")
        self.assertEqual((rc, r.get("ok"), r.get("old")), (0, True, "甲"))
        rc, r = self.raw("pending", "--project", self.proj)
        self.assertEqual((rc, r.get("count")), (0, 0))
        rc, r = self.raw("resolve", "--project", self.proj, "--session", SESSION, "--note", "核对过，无变更")
        self.assertEqual((rc, r.get("ok")), (0, True))

    def test_project_before_subcommand_still_works(self):
        rc, r = self.raw("--project", self.proj, "set", "--key", "测试节点", "--value", "丙")
        self.assertEqual((rc, r.get("new")), (0, "丙"))

    def test_reminder_commands_run_verbatim(self):
        """提醒文字里的命令逐字执行，只把解释器与脚本路径换成测试环境的。"""
        self.hook("state_flag.py", {"prompt": "我已经把测试节点换成乙了", "session_id": SESSION})
        flag_ctx = self.ctx(self.hook("state_flag.py", {"prompt": "我已经把测试节点换成丙了", "session_id": SESSION})[1])
        stop_ctx = self.obj(self.hook("state_stop.py", {"session_id": SESSION})[1])["hookSpecificOutput"]["additionalContext"]
        for ctx in (flag_ctx, stop_ctx):
            results = []
            for line in ctx.splitlines():
                if "state_store.py" not in line:
                    continue
                tokens = shlex.split(line.strip())
                at = next(i for i, t in enumerate(tokens) if t.endswith("state_store.py"))
                results.append(self.raw(*tokens[at + 1:]))
            self.assertEqual([rc for rc, _ in results], [0, 0, 0, 0], results)   # 三选一加误判撤销：set、rule、resolve、dismiss
            self.assertTrue(all(r.get("ok") is True for _, r in results), results)
        self.assertIsNone(self.pend())
        # 两段提醒各执行一遍 rule：第二遍是同名原地覆盖，规则只留一行、留痕两行
        self.assertEqual(self.read(self.prefs).count("- 规则名：现行口径｜"), 1)
        self.assertEqual(sum(1 for line in self.read(self.log).splitlines() if "｜[规则]规则名｜" in line), 2)


class AgyStateTest(Base):
    """反重力适配器：载荷形状取自 2026-12-04 探针抓到的真实事件（无工作区会话 cwd 与 workspacePaths 均为空）。"""

    def payload(self, event, **kw):
        base = {"conversationId": SESSION, "rootConversationId": SESSION, "cwd": "", "workspacePaths": [],
                "lastUserInput": "", "hookEventName": event, "modelName": "gemini-test"}
        base.update(kw)
        return base

    def agy(self, mode, payload, **kw):
        return self.hook("agy_state.py", payload, args=[mode], **kw)

    def msg(self, out):
        return self.obj(out)["injectSteps"][0]["systemMessage"]["systemMessage"]

    def test_path_forms(self):
        # 盘符用示意盘符 X:，不指向任何真实机器路径
        self.assertEqual(agy_state.to_path("X:\\adir"), "X:\\adir")
        self.assertEqual(agy_state.to_path("file:///x%3A/adir"), "X:/adir")
        self.assertEqual(agy_state.to_path("/x:/adir"), "X:/adir")
        self.assertEqual(agy_state.to_path(""), "")
        self.assertEqual(agy_state.to_path(None), "")

    def test_inject_reads_global_files(self):
        rc, out = self.agy("inject", self.payload("SessionStart", workspacePaths=[self.proj]))
        self.assertEqual(rc, 0)
        self.assertIn("测试节点：甲", self.msg(out))
        self.assertIn("个人核心事实·必读层", self.msg(out))

    def test_workspace_comes_from_payload_not_environment(self):
        other = os.path.join(self.t, "other")
        os.makedirs(other)
        rc, out = self.agy("flag", self.payload("PreInvocation", invocationNum=0, workspacePaths=[other],
                                                lastUserInput="我已经把测试节点换成乙了"))
        self.assertEqual(rc, 0)
        self.assertIn("--tool Antigravity", self.msg(out))
        self.assertIsNone(self.pend())
        self.assertIsNotNone(C._read_json(C.pending_path(other, SESSION), None))

    def test_no_workspace_goes_to_fallback(self):
        fallback = os.path.join(self.t, "fallback")
        rc, out = self.agy("flag", self.payload("PreInvocation", invocationNum=0, lastUserInput="我已经把测试节点换成乙了"),
                           env=dict(self.env, AGY_STATE_FALLBACK=fallback))
        self.assertIn(f'--project "{fallback.replace(os.sep, "/")}"', self.msg(out))
        self.assertIsNotNone(C._read_json(C.pending_path(fallback, SESSION), None))

    def test_company_zone_is_skipped_in_any_form(self):
        # 公司区样例目录在临时目录里；file:/// 形式与百分号编码形式都指向它
        encoded = urllib.parse.quote(self.company.replace(os.sep, "/").rstrip("/"))
        forms = ([self.company], ["file:///" + encoded], ["untagged:" + urllib.parse.quote("公司区")])
        for ws in forms:
            p = self.payload("PreInvocation", invocationNum=0, workspacePaths=ws, lastUserInput="我已经把测试节点换成乙了")
            self.assertEqual(self.agy("flag", p), (0, ""), ws)
            self.assertEqual(self.agy("inject", dict(p, hookEventName="SessionStart")), (0, ""), ws)
        p = self.payload("PreInvocation", invocationNum=0, cwd=os.path.join(self.company, "子目录"), lastUserInput="记一下：测试")
        self.assertEqual(self.agy("flag", p), (0, ""))
        self.assertIsNone(self.pend())

    def test_subagent_sessions_are_skipped(self):
        kw = {"invocationNum": 0, "workspacePaths": [self.proj], "lastUserInput": "我已经把测试节点换成乙了"}
        root = "sess_root-0000-0000-0000-000000000000"
        for mode, event in (("flag", "PreInvocation"), ("inject", "SessionStart"), ("stop", "Stop")):
            rc, out = self.agy(mode, self.payload(event, rootConversationId=root, **kw))
            self.assertEqual((rc, out), (0, ""), mode)
        self.assertIsNone(self.pend())
        self.assertFalse(os.path.exists(self.err))

    def test_flag_once_per_sentence(self):
        p = self.payload("PreInvocation", workspacePaths=[self.proj], lastUserInput="我已经把测试节点换成乙了")
        self.assertEqual(self.agy("flag", dict(p, invocationNum=1)), (0, ""))
        self.assertIsNone(self.pend())
        rc, out = self.agy("flag", dict(p, invocationNum=0))
        self.assertIn(SESSION, self.msg(out))
        self.assertEqual(len(self.pend()["items"]), 1)
        # 催办续跑的回合：invocationNum 又从 0 起、lastUserInput 不变，不重复注入
        self.assertEqual(self.agy("flag", dict(p, invocationNum=0)), (0, ""))
        self.assertEqual(len(self.pend()["items"]), 1)
        self.store("resolve", "--session", SESSION, "--note", "核对过，无变更")
        self.assertEqual(self.agy("flag", dict(p, invocationNum=0)), (0, ""))
        self.assertIsNone(self.pend())

    def test_reentry_refreshes_only_when_tables_changed(self):
        """2026-12-06：催办重入的回合不重复抓话、不重复归档；别的窗口改了现行表才补注一次。"""
        p = self.payload("PreInvocation", workspacePaths=[self.proj], lastUserInput="我已经把测试节点换成乙了")
        self.assertIn("状态对账", self.msg(self.agy("flag", dict(p, invocationNum=0))[1]))
        self.assertEqual(self.agy("flag", dict(p, invocationNum=0)), (0, ""))
        self.put("status.md", "# 现状\n\n## AI 工具与账号\n\n- 测试节点：乙乙｜2026-12-06｜用户原话｜已确认\n")
        msg = self.msg(self.agy("flag", dict(p, invocationNum=0))[1])
        self.assertIn(C.REFRESH_TITLE, msg)
        self.assertIn("测试节点：乙乙", msg)
        self.assertNotIn("状态对账", msg)
        self.assertEqual(len(self.pend()["items"]), 1)      # 不重复抓话
        self.assertEqual(self.said_entries(), 1)            # 不重复归档
        self.assertEqual(self.agy("flag", dict(p, invocationNum=0)), (0, ""))

    def test_stop_blocks_until_resolved(self):
        self.agy("flag", self.payload("PreInvocation", invocationNum=0, workspacePaths=[self.proj],
                                      lastUserInput="我已经把测试节点换成乙了"))
        stop = self.payload("Stop", workspacePaths=[self.proj], executionNum=0, terminationReason="NO_TOOL_CALL",
                            fullyIdle=True, continuationActive=False)
        self.assertEqual(self.agy("stop", dict(stop, fullyIdle=False)), (0, ""))
        self.assertEqual(self.agy("stop", dict(stop, terminationReason="USER_CANCELED")), (0, ""))
        rc, out = self.agy("stop", stop)
        o = self.obj(out)
        self.assertEqual((rc, o["decision"]), (0, "continue"))
        self.assertIn("我已经把测试节点换成乙了", o["reason"])
        self.assertIn("--tool Antigravity", o["reason"])
        self.assertEqual(self.pend()["nudges"], 1)
        self.store("resolve", "--session", SESSION, "--note", "核对过，无变更")
        self.assertEqual(self.agy("stop", stop), (0, ""))

    def test_reminder_commands_run_verbatim(self):
        texts = []
        for text in ("我已经把测试节点换成乙了", "记一下：测试节点改为丙"):
            texts.append(self.msg(self.agy("flag", self.payload("PreInvocation", invocationNum=0, workspacePaths=[self.proj],
                                                               lastUserInput=text))[1]))
        texts.append(self.obj(self.agy("stop", self.payload("Stop", workspacePaths=[self.proj]))[1])["reason"])
        for text in texts:
            results = []
            for line in text.splitlines():
                if "state_store.py" not in line:
                    continue
                tokens = shlex.split(line.strip())
                at = next(i for i, t in enumerate(tokens) if t.endswith("state_store.py"))
                results.append(self.raw(*tokens[at + 1:]))
            self.assertEqual([rc for rc, _ in results], [0, 0, 0, 0], results)   # 三选一加误判撤销：set、rule、resolve、dismiss
            self.assertTrue(all(r.get("ok") is True for _, r in results), results)
        self.assertIsNone(self.pend())


class FailOpenTest(Base):
    def test_bad_stdin_does_not_crash(self):
        e = dict(self.env, AGY_STATE_FALLBACK=os.path.join(self.t, "fallback"))
        scripts = [(script, []) for script in ("state_inject.py", "state_flag.py", "state_stop.py", "agy_state.py")]
        scripts += [("agy_state.py", [mode]) for mode in ("inject", "flag", "stop")]
        for script, args in scripts:
            r = subprocess.run([PY, "-X", "utf8", os.path.join(HERE, script), *args], input="not json",
                               capture_output=True, text=True, encoding="utf-8", env=e, cwd=self.t)
            self.assertEqual(r.returncode, 0, (script, args, r.stderr[-300:]))
            if r.stdout.strip():
                self.assertIsInstance(json.loads(r.stdout), dict, (script, args))


if __name__ == "__main__":
    unittest.main()
