# -*- coding: utf-8 -*-
"""LLM-Wiki「三收三不收」判定器：给 wiki_ops.py decide 子命令用，纯标准库。

输入用户的原话、本轮产出摘要与收件箱未入账条数，按 11 级优先级瀑布从高到低短路判定，回答「这一轮的内容
要不要主动编进 Wiki」。级别与口径见所在库 AGENTS.md「主动化触发准则」。红线规则表直接取 wiki_ops.SECRET_RULES
与 CONTENT_RULES，本文件不另抄一份，也不出现任何密钥或号码字面量。
它只做辅助判定：靠关键词命中，读不出反话、省略和上下文；拿不准时以家规和用户的原话为准。
"""
import re

import wiki_ops

CATEGORIES = ("blocked_redline", "explicit_skip", "routed_elsewhere", "explicit_collect", "inbox_pending",
              "external_digest", "methodology_synthesis", "borderline_confirm", "single_edit", "casual_or_qa")
ASK_HINT = "这篇要点需要顺手归入 Wiki 吗？"
DONE_HINT = "在回复末尾附一句「已同步编入 Wiki [[页名]]」，页名按实际编译出的专题页填"

# 显式口令：动词与 wiki 之间不跨标点，「不错，收进 wiki」不会被前面的「不」判成跳过
_GAP = r"[^，。,.\n；;]{0,10}"
_SKIP_WORDS = r"(?:不用|不必|无需|别|不要|暂不|先不|不)"
SKIP_RE = re.compile(_SKIP_WORDS + r"(?:存入|存进|存到|存放|存档|收进|收录|收入|编进|编译进|编入|归入|归进|归到"
                              r"|放进|放入|塞进|写进|记进|存|收|编|进|归|放|写|记)" + _GAP + r"wiki"
                     r"|wiki" + _GAP + _SKIP_WORDS + r"(?:存|收|编|进|归|放|写|记)", re.IGNORECASE)
COLLECT_RE = re.compile(r"(?:收进|收录|收入|存入|存进|存到|编进|编译进|编入|归入|归进|归到|放进|放入|塞进|写进|整理进"
                        r"|同步进|同步到|消化收件箱进|存|收|编|归|写)" + _GAP + r"wiki"
                        r"|wiki" + _GAP + r"(?:留底|存一份|收着)", re.IGNORECASE)

# 未批红的探查司定期采风：话题是采风，且停在待批阶段，两者同时成立才算
SCOUT_RE = re.compile(r"探查司|采风|热榜|技术雷达|last30days", re.IGNORECASE)
PENDING_RE = re.compile(r"待批|等待批复|待批复|未获批|未批红|等用户批|尚待批准")

# 已有专属归宿：现值归 status.md，长期规矩归 preferences.md，单点小坑归 pitfalls.md
TABLE_RE = re.compile(r"status\.md|preferences\.md|pitfalls\.md|user-said\.md|state_store\.py|坑表", re.IGNORECASE)
PITFALL_RE = re.compile(r"坑[^。\n]{0,12}(?:记一下|记到|登记|写入|补一条)|(?:记一下|记到)[^。\n]{0,8}(?:坑表|pitfalls)")
RULE_RE = re.compile(r"(?:以后|今后|往后|从今以后|从现在起|从现在开始)[^。\n]{0,40}?"
                     r"(?:一律|都要|全都|统一|必须|不能|不要|不许|别|尽量|记得)"
                     r"|记住[，,、\s]|^\s*记一下[：:]|立个规矩|定个规矩")
STATE_RE = re.compile(r"买了|买好了|已购买|已经购买|已下单|已付款|已付费|已续费|续费了|已投出|投出去了|已经投"
                      r"|已签约|签约了|已到期|到期了|已停用|已退役|已开通|已接入")

# 外部资料：有外部输入信号，且本轮真拿到了正文并得出对比、裁决或提炼
EXTERNAL_RE = re.compile(r"https?://|刷到|开源|github|gist|小红书|公众号|贴一篇|复制了一篇|长帖|长文|博客|专栏",
                         re.IGNORECASE)
FETCH_FAILED_RE = re.compile(r"退出码\s*3|登录墙|反爬|验证码|尚未获取正文|未拿到正文|没拿到正文|未获取正文"
                             r"|HTTP\s*404|页面不存在|打不开|无法访问|抓取失败")
DIGEST_RE = re.compile(r"对撞|对比|对照|比较|裁决|提炼|提取|拆解|梳理|整理|归纳|总结|评估|消化|吸收|借鉴|迭代空间"
                       r"|速查表|配方|路线|边界|机制|模式|策略|做法|清单|方案|启发|异同|优劣")

# 体系化复盘与方法论：只用复合词，单个「整理」「流程」「软考」「标准」不算
METHODOLOGY_RE = re.compile(r"方法论|并轨|映射表|体系化|系统梳理|系统架构|整体架构|架构梳理|\d+层架构|知识域|过程组"
                            r"|十大管理|核心脉络|串讲|计算套路|总结套路|套路总结|速查表|决策矩阵|选型矩阵"
                            r"|标准工序|标准流程|完整流程|全流程|工作流|工序总结|\d+步法|\d+步规程|操作规程|规程"
                            r"|根因|治本|排障闭环|完整流水线|流水线|骨架|售前方案|复盘|沉淀|核心主线|对照表"
                            r"|公司做视频[^。\n]{0,30}(?:经验|方法论|流程|工序|复盘)")

# 灰区：中等含量、成体系程度不够，问半句再定
BORDERLINE_RE = re.compile(r"面试题|模拟面试|口述答题|答题草稿|口述草稿|备忘[^。\n]{0,12}命令|命令[^。\n]{0,8}备忘"
                           r"|(?:刚试|试了下|试玩|初次试|第一次试)[^。\n]{0,24}(?:备忘|记两|记几|命令)"
                           r"|随便聊聊|先聊聊|脑暴|初步探讨|初步想法|初步思路|尚未定稿|还没定稿|未定型|能不能用"
                           r"|这道题|错题|解析该题|(?:一道|单道)[^。\n]{0,12}题")

# 单次改具体交付件或常规运维，没有新方法
SINGLE_EDIT_RE = re.compile(r"简历|版式|薪资|润色|改得|改写|标题|文案|措辞"
                            r"|(?:清理|核查|放掉|释放|清)[^。\n]{0,8}锁|残留锁|假死锁|幽灵锁|补记|补上台账"
                            r"|台账[^。\n]{0,6}(?:一行|那一行|补)|\blint\b|双指纹|runtime_version|指纹"
                            r"|(?:压成|缩成)\s*\d+\s*列|\d+\s*列[^。\n]{0,4}(?:短语|短表|表格)|重排"
                            r"|拼错|拼写|单个变量|改一下|修一下"
                            r"|漫剧灵感[^。\n]{0,20}(?:归池|归入灵感池|灵感池)|灵感池[^。\n]{0,20}(?:\[wiki\]|#wiki|无)"
                            r"|无\s*#?\[?wiki\]?\s*(?:标记|条目|项)")


def _found(pattern, text):
    match = pattern.search(text)
    return match.group(0) if match else ""


def _redline(text):
    hits = wiki_ops.scan_text(text, wiki_ops.SECRET_RULES + wiki_ops.CONTENT_RULES)
    if hits:
        names = list(dict.fromkeys(hit["rule"] for hit in hits))
        return "skip", "blocked_redline", "命中红线规则「" + "、".join(names) + "」，一票否决，不写入 Wiki"
    return None


def _skip_command(text):
    hit = _found(SKIP_RE, text)
    return ("skip", "explicit_skip", f"用户明说「{hit}」，不进 Wiki") if hit else None


def _unapproved_scout(text, flagged):
    if flagged or (SCOUT_RE.search(text) and PENDING_RE.search(text)):
        return "skip", "routed_elsewhere", "未经用户批红的定期采风周报留在 output/采风/，不越权入 Wiki"
    return None


def _collect_command(text):
    hit = _found(COLLECT_RE, text)
    return ("auto_collect", "explicit_collect", f"用户明说「{hit}」，走四步编入 Wiki") if hit else None


def _inbox(unclipped):
    if unclipped > 0:
        return "auto_collect", "inbox_pending", f"收件箱有 {unclipped} 条网址或 [wiki]/#wiki 条目未入账，转入 raw/ 并编译"
    return None


def _living_tables(text):
    if TABLE_RE.search(text):
        return "skip", "routed_elsewhere", "现值、规矩或小坑已写入「" + _found(TABLE_RE, text) + "」，另有归宿，不进 Wiki"
    for pattern, reason in ((PITFALL_RE, "单点报错小坑归 pitfalls.md，不进 Wiki"),
                            (RULE_RE, "长期规矩归 preferences.md，不进 Wiki"),
                            (STATE_RE, "客观现值的一句话更新归 status.md，不进 Wiki")):
        hit = _found(pattern, text)
        if hit:
            return "skip", "routed_elsewhere", f"{reason}（「{hit}」）"
    return None


def _external(query, summary):
    if not (EXTERNAL_RE.search(query) or EXTERNAL_RE.search(summary)):
        return None
    failed = _found(FETCH_FAILED_RE, summary)
    if failed:
        return "skip", "casual_or_qa", f"外部链接没有拿到正文（{failed}），没有可消化的内容"
    hit = _found(DIGEST_RE, summary) if summary.strip() else ""
    if hit:
        return "auto_collect", "external_digest", f"外部资料已得出对比、裁决或提炼（{hit}），消化入 Wiki"
    return None


def _methodology(text):
    hit = _found(METHODOLOGY_RE, text)
    return ("auto_collect", "methodology_synthesis", f"跨文档的体系复盘或方法论（{hit}），沉淀入 Wiki") if hit else None


def _borderline(text):
    hit = _found(BORDERLINE_RE, text)
    return ("ask_confirm", "borderline_confirm", f"中等含量的单项草稿（{hit}），不自作主张，问半句再定") if hit else None


def _single_edit(text):
    hit = _found(SINGLE_EDIT_RE, text)
    return ("skip", "single_edit", f"单次改具体交付件或常规运维（{hit}），没有新方法，不进 Wiki") if hit else None


def decide(query, summary="", inbox_unclipped=0, unapproved_scout=False):
    """11 级优先级瀑布，从高到低依次短路；返回 {action, category, reason, prompt_hint}。

    ① 红线否决 ② 显式跳过 ③ 未批采风 ④ 显式收 ⑤ 收件箱待办 ⑥ 活表与坑表分流 ⑦ 外链消化 ⑧ 体系复盘
    ⑨ 灰区询问 ⑩ 单次改稿 ⑪ 闲聊快答（默认兜底）。
    """
    query, summary = query or "", summary or ""
    text = query + "\n" + summary
    verdict = (_redline(text) or _skip_command(text) or _unapproved_scout(text, unapproved_scout)
               or _collect_command(text) or _inbox(inbox_unclipped) or _living_tables(text)
               or _external(query, summary) or _methodology(text) or _borderline(text) or _single_edit(text)
               or ("skip", "casual_or_qa", "日常寒暄、单个名词解释或一次性问答，没有可沉淀的跨文档内容"))
    action, category, reason = verdict
    hint = {"auto_collect": DONE_HINT, "ask_confirm": ASK_HINT}.get(action, "")
    return {"action": action, "category": category, "reason": reason, "prompt_hint": hint}


def one_line(result):
    line = f"{result['action']} / {result['category']}：{result['reason']}"
    return line + (f"｜{result['prompt_hint']}" if result["prompt_hint"] else "")
