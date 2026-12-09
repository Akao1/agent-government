# -*- coding: utf-8 -*-
"""周体检：扫近 N 天的用户原话存档（user-said.md），列出命中词表却未处理的条目。

只读，不改状态文件。处理留痕取各区 .workspace-memory/state-pending/resolved.jsonl。
user-said 覆盖 ZCode 与 Antigravity 会话（2026-12-06 起由状态层钩子归档，此前只有 ZCode 的旧插件存档）；DSH 的原话不在其中，如实计入覆盖缺口。
钩子上线（HOOK_LIVE_TS）之前的命中属历史句，单独归类，不算漏办。
"""
import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta

import state_common as C

HEAD = re.compile(r"^### (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) · (.+?) · (\S+) · ([0-9a-f]{8})\s*$")
TRUNC_MARK = "[超长截断："


def out(obj):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def parse_said(path):
    """按条目标题切分存档；返回 {ts, zone, session, text} 列表。"""
    text = C.read_text(path)
    if text is None:
        return []
    entries, cur = [], None
    for line in text.split("\n"):
        m = HEAD.match(line)
        if m:
            cur = {"ts": f"{m.group(1)} {m.group(2)}", "zone": m.group(3), "session": m.group(4), "lines": []}
            entries.append(cur)
        elif cur is not None:
            cur["lines"].append(line)
    for e in entries:
        e["text"] = "\n".join(e.pop("lines")).strip()
    return entries


def project_dirs(extra):
    dirs = [d for d in extra if d]
    try:
        with io.open(C.GOV_FILE, "r", encoding="utf-8") as f:
            for w in json.load(f).get("workspaces") or []:
                if isinstance(w, dict) and w.get("path"):
                    dirs.append(w["path"])
    except Exception:
        pass
    seen, uniq = set(), []
    for d in dirs:
        k = os.path.normcase(os.path.normpath(d))
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    return uniq or [os.getcwd()]


def collect(dirs):
    """返回 (已结案摘要 → 类型, 仍在标记里的摘要)。"""
    resolved, pending = {}, set()
    for d in dirs:
        rl = os.path.join(C.pending_dir(d), "resolved.jsonl")
        if os.path.exists(rl):
            with io.open(rl, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    for it in rec.get("items") or []:
                        if it.get("digest"):
                            resolved[it["digest"]] = rec.get("kind", "?")
        pd = C.pending_dir(d)
        if os.path.isdir(pd):
            for name in os.listdir(pd):
                # .seen-*.json 是跨窗口热刷新的会话快照，不是待处理标记
                if name.endswith(".json") and not name.startswith(".seen-"):
                    for it in (C._read_json(os.path.join(pd, name), {}) or {}).get("items") or []:
                        if it.get("digest"):
                            pending.add(it["digest"])
    return resolved, pending


def main():
    ap = argparse.ArgumentParser(description="状态层周体检（只读）")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--said", default=C.SAID_FILE)
    ap.add_argument("--project", action="append", default=[], help="额外的工作区根路径，可重复")
    ap.add_argument("--json", action="store_true", help="输出 JSON 而非文字报表")
    a = ap.parse_args()
    try:
        since = datetime.now() - timedelta(days=a.days)
        entries = parse_said(a.said)
        resolved, pending = collect(project_dirs(a.project))
        stats = {"entries_total": len(entries), "in_window": 0, "company_skipped": 0, "flagged": 0,
                 "resolved": 0, "pending": 0, "unhandled": 0, "pre_live": 0, "truncated": 0}
        rows = []
        for e in entries:
            try:
                if datetime.strptime(e["ts"], "%Y-%m-%d %H:%M:%S") < since or not e["text"]:
                    continue
            except Exception:
                continue
            if e["zone"] in C.company_zone_names():
                stats["company_skipped"] += 1
                continue
            stats["in_window"] += 1
            hits = C.find_hits(e["text"])
            if not hits:
                continue
            stats["flagged"] += 1
            if TRUNC_MARK in e["text"]:
                stats["truncated"] += 1
                state = "超长截断（存档文本不完整，无法对账）"
            else:
                dg = C.digest(e["session"], e["text"])
                if dg in resolved:
                    stats["resolved"] += 1
                    state = "已结案：" + resolved[dg]
                elif dg in pending:
                    stats["pending"] += 1
                    state = "待处理中"
                elif e["ts"] < C.HOOK_LIVE_TS:
                    stats["pre_live"] += 1
                    state = "上线前（历史句）"
                else:
                    stats["unhandled"] += 1
                    state = "未处理"
            rows.append({"ts": e["ts"], "zone": e["zone"], "hits": hits[:6], "state": state,
                         "excerpt": e["text"].replace("\n", " ")[:100]})
        result = {"ok": True, "days": a.days, "said": a.said, "stats": stats,
                  "coverage_gap": "user-said 覆盖 ZCode 与 Antigravity 会话（2026-12-06 起由状态层钩子归档）；DSH 原话不在其中",
                  "rows": rows}
        if a.json:
            out(result)
            return
        print(f"状态层周体检：近 {a.days} 天，存档 {stats['entries_total']} 条，窗口内 {stats['in_window']} 条，"
              f"公司区跳过 {stats['company_skipped']} 条")
        print(f"命中词表 {stats['flagged']} 条：已结案 {stats['resolved']}，待处理中 {stats['pending']}，"
              f"未处理 {stats['unhandled']}，上线前历史句 {stats['pre_live']}，超长截断 {stats['truncated']}")
        print("覆盖缺口：" + result["coverage_gap"])
        for r in rows:
            print(f"- {r['ts']}｜{r['zone']}｜{r['state']}｜{r['excerpt']}")
        sys.exit(0)
    except Exception as e:
        out({"ok": False, "error": f"{type(e).__name__}: {e}"})
        sys.exit(1)


if __name__ == "__main__":
    main()
