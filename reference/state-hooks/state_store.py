# -*- coding: utf-8 -*-
"""状态读写命令行：set / rule / summary / get / list / resolve / dismiss / pending。

节点行格式：- 事项：现值｜生效日｜依据｜已确认或待确认        （status.md，客观现值）
规则行格式：- 规则名：现行口径｜生效日｜依据                  （preferences.md，长期规矩，2026-12-06 起）
变更留痕：status-log.md（一行一次；规则行的键名带 [规则] 前缀；默认在 ~/.agent-government/memory/，可用环境变量覆盖）
"""
import argparse
import io
import json
import os
import sys
from datetime import date

import state_common as C

HEADER = "# 现状（只存现在的值；旧值进 status-log.md）"


def out(obj, code=0):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def load_lines():
    text = C.read_text(C.STATUS_FILE)
    return text.split("\n") if text is not None else [HEADER, ""]


def parse(line):
    parts = line.split("｜")
    head = parts[0].split("：", 1)
    return {"key": head[0][2:].strip() if head[0].startswith("- ") else head[0].strip(),
            "value": head[1].strip() if len(head) > 1 else "",
            "conf": parts[-1].strip() if len(parts) >= 4 else ""}


def find_node(lines, key):
    for i, line in enumerate(lines):
        if line.startswith("- " + key + "："):
            return i
    return -1


def append_log(text):
    d = os.path.dirname(C.LOG_FILE)
    os.makedirs(d, exist_ok=True)
    new = not os.path.exists(C.LOG_FILE)
    with io.open(C.LOG_FILE, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("# 状态变更留痕：时间｜工具｜会话｜事项｜旧值 → 新值｜依据\n")
        f.write(text + "\n")


def cmd_set(a):
    key, value, basis = C.clean_field(a.key).replace("：", "∶"), C.clean_field(a.value), C.clean_field(a.basis)
    sanitized = (key, value, basis) != (a.key, a.value, a.basis)
    conf = "待确认" if a.unconfirmed else "已确认"
    node = f"- {key}：{value}｜{date.today().isoformat()}｜{basis}｜{conf}"
    # 读—改—写全程持锁，避免多个会话同时写状态文件时丢节点。
    with C.exclusive_lock(C.STATUS_FILE):
        lines = load_lines()
        if not lines or not lines[0].startswith("# "):
            lines = [HEADER, ""] + lines
        idx = find_node(lines, key)
        if idx >= 0:
            old = parse(lines[idx])["value"]
            lines[idx] = node
            where = "replaced"
        else:
            old = None
            head = "## " + a.section
            si = next((i for i, line in enumerate(lines) if line.strip() == head), -1)
            if si < 0:
                if lines and lines[-1].strip():
                    lines.append("")
                lines.append(head)
                si = len(lines) - 1
            j = si + 1
            while j < len(lines) and not lines[j].startswith("## "):
                j += 1
            while j > si + 1 and lines[j - 1].strip() == "":
                j -= 1
            lines.insert(j, node)
            where = "added under " + a.section
        C.write_text_atomic(C.STATUS_FILE, "\n".join(lines).rstrip("\n") + "\n")
    append_log(f"{C.now_stamp()}｜{a.tool}｜{a.session or '-'}｜{key}｜{old if old is not None else '（无）'} → {value}｜{basis}")
    cleared = C.clear_pending(a.project, a.session, "set", f"{key} → {value}") if a.session else 0
    if a.session:
        C.write_seen(a.project, a.session)   # 自己刚改的，记进本会话快照，下一轮不刷自己
    n = len([line for line in lines if line.strip()])
    out({"ok": True, "key": key, "old": old, "new": value, "where": where, "sanitized": sanitized,
         "pending_cleared": cleared, "nonblank_lines": n, "cap_warning": n > C.MAX_STATUS_LINES})


def cmd_get(a):
    # 与 set 同样清洗事项名，按原写法（含全角冒号）也能查到。
    key = C.clean_field(a.key).replace("：", "∶")
    line = next((x for x in load_lines() if x.startswith("- " + key + "：")), None)
    if line is None:
        out({"ok": False, "key": key, "found": False}, 1)
    out({"ok": True, "key": key, "found": True, "node": parse(line)})


def cmd_list(a):
    section, rows = "", []
    for line in load_lines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif line.startswith("- "):
            rows.append({"section": section, **parse(line)})
    out({"ok": True, "count": len(rows), "nodes": rows})


def cmd_resolve(a):
    # 规矩／纠偏类标记不能拿 resolve 放跑（家规早已写明，2026-12-08 起程序拦）：立了规矩用 rule 登记，确属误判用 dismiss。
    pend = C.load_pending(a.project, a.session) if a.session else None
    rules = [it for it in (pend or {}).get("items", []) if C.is_rule_item(it)]
    if rules:
        out({"ok": False, "blocked": True, "cleared": 0, "rule_items": len(rules),
             "excerpts": [str(it.get("excerpt", "")) for it in rules[:5]],
             "hint": "这些是规矩／纠偏类标记，resolve 不能放跑：立了规矩或纠了偏用 rule 登记现行口径；确属误判用 dismiss 并写明理由"}, 1)
    # 没有待处理标记也算结案成功：照写留痕，不返回失败。
    n = C.clear_pending(a.project, a.session, "noop", a.note)
    out({"ok": True, "cleared": n, "session": a.session})


def cmd_dismiss(a):
    """误判撤销：钩子只认词，一句话只是词撞上了、核对后既不是现值变更也不是规矩或纠偏时用它结案。
    必须写明理由，留痕种类 dismissed 供周体检复核；“记一下：”是明确要求记下的指令，不能用它撤销。
    按会话结案：该会话里若还有别的规矩类标记，先逐条核对是不是误判，是真规矩就用 rule 登记。"""
    if not str(a.reason).strip():
        out({"ok": False, "blocked": True, "cleared": 0, "hint": "撤销误判必须写明理由，不能只有空格"}, 2)
    pend = C.load_pending(a.project, a.session) if a.session else None
    explicit = [it for it in (pend or {}).get("items", []) if it.get("kind") == "explicit"]
    if explicit:
        out({"ok": False, "blocked": True, "cleared": 0, "explicit_items": len(explicit),
             "excerpts": [str(it.get("excerpt", "")) for it in explicit[:5]],
             "hint": "“记一下：”是明确要求记下的指令，不能撤销：改了现值用 set，立了规矩用 rule"}, 1)
    n = C.clear_pending(a.project, a.session, "dismissed", a.reason)
    out({"ok": True, "cleared": n, "session": a.session})


def cmd_pending(a):
    d = C.pending_dir(a.project)
    rows = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if name.endswith(".json") and not name.startswith(".seen-"):
                pend = C._read_json(os.path.join(d, name), {}) or {}
                for it in pend.get("items", []):
                    rows.append({"file": name, "nudges": pend.get("nudges", 0), **it})
    out({"ok": True, "count": len(rows), "items": rows})


DEFAULT_RULE_SECTION = "执行与架构铁律"


def cmd_rule(a):
    """长期规矩槽（preferences.md）：一行一条、同名原地覆盖，不再散文式只追加（2026-12-06 记忆体系 2.0）。"""
    key = C.clean_field(a.key).replace("：", "∶")
    value, basis = C.clean_field(a.value), C.clean_field(a.basis)
    sanitized = (key, value, basis) != (a.key, a.value, a.basis)
    section = C.clean_field(a.section) or DEFAULT_RULE_SECTION
    node = f"- {key}：{value}｜{date.today().isoformat()}｜{basis}"
    # 读—改—写全程持锁，与 status.md 同法。
    with C.exclusive_lock(C.PREFS_FILE):
        text = C.read_text(C.PREFS_FILE)
        lines = text.split("\n") if text is not None else ["# 偏好与长期规矩（活表：一行一条、原地覆盖；旧口径进 status-log.md）", ""]
        idx = find_node(lines, key)
        if idx >= 0:
            old = parse(lines[idx])["value"]
            lines[idx] = node                      # 同名规则全文件只留一行，保持在它原来所在的小节
            where = "replaced"
        else:
            old = None
            head = "## " + section
            si = next((i for i, line in enumerate(lines) if line.strip() == head), -1)
            if si < 0:                              # 小节不存在就新建到文件末尾
                if lines and lines[-1].strip():
                    lines.append("")
                lines.append(head)
                si = len(lines) - 1
            j = si + 1
            while j < len(lines) and not lines[j].startswith("## "):
                j += 1
            while j > si + 1 and lines[j - 1].strip() == "":
                j -= 1
            lines.insert(j, node)
            where = "added under " + section
        C.write_text_atomic(C.PREFS_FILE, "\n".join(lines).rstrip("\n") + "\n")
    append_log(f"{C.now_stamp()}｜{a.tool}｜{a.session or '-'}｜[规则]{key}｜{old if old is not None else '（无）'} → {value}｜{basis}")
    cleared = C.clear_pending(a.project, a.session, "rule", f"[规则]{key} → {value}") if a.session else 0
    if a.session:
        C.write_seen(a.project, a.session)
    n = len([line for line in lines if line.strip()])
    out({"ok": True, "key": key, "old": old, "new": value, "where": where, "sanitized": sanitized,
         "pending_cleared": cleared, "nonblank_lines": n, "cap_warning": n > C.MAX_PREF_LINES})


def cmd_summary(a):
    """只读：一次拉齐 preferences.md 与 status.md 现行全文（DSH 没有启动钩子，开工先跑这一条）。"""
    if C.in_company(a.project):
        out({"ok": True, "skipped": True, "reason": "公司工作区不读个人状态文件"})
    prefs = C.whole_file(C.PREFS_FILE, C.MAX_PREF_LINES, "preferences.md")
    status = C.whole_file(C.STATUS_FILE, C.MAX_STATUS_LINES, "status.md")
    if a.json:
        out({"ok": True, "preferences": prefs, "status": status})
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(f"=== {C.PREFS_FILE}（现行全文）===")
    print(prefs if prefs is not None else "[文件不存在：" + C.PREFS_FILE + "]")
    print(f"\n=== {C.STATUS_FILE}（现行全文）===")
    print(status if status is not None else "[文件不存在：" + C.STATUS_FILE + "]")
    sys.exit(0)


def main():
    ap = argparse.ArgumentParser(description="记忆状态层读写")
    ap.add_argument("--project", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(),
                    help="工作区根路径（待处理标记所在区），写在子命令前后均可")
    sub = ap.add_subparsers(dest="cmd", required=True)
    # 钩子提醒里的命令把 --project 写在子命令后面，子命令也要认，否则照抄执行会报错。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", default=argparse.SUPPRESS)
    p = sub.add_parser("set", parents=[common])
    p.add_argument("--key", required=True)
    p.add_argument("--value", required=True)
    p.add_argument("--basis", default="用户原话")
    p.add_argument("--section", default="未分类")
    p.add_argument("--session", default=os.environ.get("CLAUDE_SESSION_ID") or "",
                   help="本会话编号（钩子提醒里有）；不给则不清待处理标记")
    p.add_argument("--tool", default="未知")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--confirmed", action="store_true")
    g.add_argument("--unconfirmed", action="store_true")
    p.set_defaults(fn=cmd_set)
    p = sub.add_parser("get")
    p.add_argument("--key", required=True)
    p.set_defaults(fn=cmd_get)
    p = sub.add_parser("list")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("resolve", parents=[common])
    p.add_argument("--session", default=os.environ.get("CLAUDE_SESSION_ID") or "")
    p.add_argument("--note", default="核对过，无变更")
    p.set_defaults(fn=cmd_resolve)
    # 2026-12-08：规矩／纠偏类标记 resolve 放不走；确属词撞上的误判用 dismiss，理由必填并进留痕。
    p = sub.add_parser("dismiss", parents=[common])
    p.add_argument("--session", default=os.environ.get("CLAUDE_SESSION_ID") or "",
                   help="本会话编号（钩子提醒里有）")
    p.add_argument("--reason", required=True, help="为什么这句不是规矩或纠偏（必填，写进留痕）")
    p.add_argument("--tool", default="未知")
    p.set_defaults(fn=cmd_dismiss)
    p = sub.add_parser("pending", parents=[common])
    p.set_defaults(fn=cmd_pending)
    # 2026-12-06 记忆体系 2.0：长期规矩走 rule（原地覆盖 preferences.md 的规则槽），summary 供无启动钩子的端开工拉齐。
    p = sub.add_parser("rule", parents=[common])
    p.add_argument("--key", required=True, help="规则名；同名规则原地覆盖")
    p.add_argument("--value", required=True, help="现行口径")
    p.add_argument("--basis", default="用户原话")
    p.add_argument("--section", default=DEFAULT_RULE_SECTION, help="新规则落在哪个二级标题；不给落「执行与架构铁律」")
    p.add_argument("--session", default=os.environ.get("CLAUDE_SESSION_ID") or "",
                   help="本会话编号（钩子提醒里有）；不给则不清待处理标记")
    p.add_argument("--tool", default="未知")
    p.set_defaults(fn=cmd_rule)
    p = sub.add_parser("summary", parents=[common])
    p.add_argument("--json", action="store_true", help="输出 JSON；默认输出纯文本")
    p.set_defaults(fn=cmd_summary)
    a = ap.parse_args()
    try:
        a.fn(a)
    except SystemExit:
        raise
    except Exception as e:
        out({"ok": False, "error": f"{type(e).__name__}: {e}"}, 1)


if __name__ == "__main__":
    main()
