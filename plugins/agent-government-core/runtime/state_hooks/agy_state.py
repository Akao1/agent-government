# -*- coding: utf-8 -*-
"""Antigravity（反重力）状态层钩子适配器：把它的钩子载荷转成 ZCode 形状，复用三个状态层脚本。

反重力的钩子配置在 ~/.gemini/config/hooks.json，改完即时生效，三个事件各挂一条命令：
  SessionStart   → agy_state.py inject   会话启动注入必读层与现状
  PreInvocation  → agy_state.py flag     回合内首次调模型前检查用户这句话（invocationNum 每回合从 0 起）
  Stop           → agy_state.py stop     回合结束仍有待处理标记时要求继续

与 ZCode 侧的差别：子代理会话（conversationId ≠ rootConversationId）不处理；工作区取自载荷的
workspacePaths，没有工作区的会话记在回退目录（默认 ~/.gemini，可用环境变量 AGY_STATE_FALLBACK 覆盖）；
同一句话只提醒一次；用户取消的回合、后台任务
未跑完时不催。输出按反重力契约：注入用 injectSteps，拦回用 decision。失败放行，公司区不读不写。
"""
import json
import os
import sys
import urllib.parse

import state_common as C
import state_flag
import state_inject
import state_stop

TOOL = "Antigravity"
FALLBACK_PROJECT = os.environ.get("AGY_STATE_FALLBACK") or os.path.join(os.path.expanduser("~"), ".gemini")


def to_path(value):
    """工作区字段按文档是绝对路径；也兼容 file:/// 盘符地址（如 file:///c%3A/xxx），统一成本地盘符路径形式。"""
    v = str(value or "").strip()
    if not v:
        return ""
    if v.lower().startswith("file:"):
        v = urllib.parse.unquote(urllib.parse.urlsplit(v).path)
    if len(v) > 2 and v[0] == "/" and v[2] == ":":
        v = v[1:]
    if len(v) > 1 and v[1] == ":":
        v = v[0].upper() + v[1:]
    return v


def _raw_fields(payload):
    ws = payload.get("workspacePaths") or []
    ws = [ws] if isinstance(ws, str) else [x for x in ws if isinstance(x, str)]
    return ws + [payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""]


def workspace_paths(payload):
    """载荷里的全部工作区：workspacePaths 在前，cwd 兜底；没有工作区时为空列表。"""
    out = []
    for item in _raw_fields(payload):
        p = to_path(item)
        if p and p not in out:
            out.append(p)
    return out


def mentions_company(payload):
    """格式认不出时的保险：原始字段里出现公司区目录名（含百分号编码）就当公司区。"""
    low = " ".join(_raw_fields(payload)).lower()
    for root in C.excluded_roots():
        name = str(root).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        if name and (name.lower() in low or urllib.parse.quote(name).lower() in low):
            return True
    return False


def context(payload):
    """返回状态层脚本认的 ZCode 形状数据；子代理会话或公司区返回 None。"""
    root = str(payload.get("rootConversationId") or "")
    if root and root != str(payload.get("conversationId") or ""):
        return None
    paths = workspace_paths(payload)
    if any(C.in_company(p) for p in paths) or mentions_company(payload):
        return None
    return {
        "session_id": str(payload.get("conversationId") or ""),
        "prompt": str(payload.get("lastUserInput") or ""),
        "cwd": paths[0] if paths else FALLBACK_PROJECT,
        "hook_event_name": payload.get("hookEventName") or "",
    }


def already_reminded(data):
    """这句话本会话提醒过（仍待处理或已结案）就不再重复：催办续跑、自动消息触发的回合里 lastUserInput 不变。"""
    session, project = C.session_id(data), data["cwd"]
    dg = C.digest(session, str(data["prompt"]).strip())
    pend = C.load_pending(project, session) or {}
    if any(it.get("digest") == dg for it in pend.get("items") or []):
        return True
    text = C.read_text(os.path.join(C.pending_dir(project), "resolved.jsonl")) or ""
    for line in text.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("session") == session \
                and any(isinstance(it, dict) and it.get("digest") == dg for it in rec.get("items") or []):
            return True
    return False


def _injected(out):
    """把状态层脚本的 additionalContext 包成反重力的注入格式。"""
    if not out:
        return None
    return {"injectSteps": [{"systemMessage": {"systemMessage": out["hookSpecificOutput"]["additionalContext"]}}]}


def inject(payload):
    data = context(payload)
    if data is None:
        return None
    return _injected(state_inject.handle(data, project=data["cwd"]))


def flag(payload):
    if payload.get("invocationNum") != 0:
        return None
    data = context(payload)
    if data is None:
        return None
    if already_reminded(data):
        # 同一回合催办重入：不重复抓话提醒、不重复归档原话，只在快照真变化时热刷新一次（2026-12-06 记忆体系 2.0）。
        return _injected(C.refresh_output(data["cwd"], C.session_id(data), C.event_name(data, "PreInvocation")))
    return _injected(state_flag.handle(data, TOOL, project=data["cwd"]))


def stop(payload):
    if payload.get("fullyIdle") is False or payload.get("terminationReason") == "USER_CANCELED":
        return None
    data = context(payload)
    if data is None:
        return None
    out = state_stop.handle(data, TOOL, project=data["cwd"])
    if not out:
        return None
    return {"decision": "continue", "reason": out["hookSpecificOutput"]["additionalContext"]}


MODES = {"inject": inject, "flag": flag, "stop": stop}


def main(argv):
    mode = MODES.get(argv[0] if argv else "")
    if mode is None:
        C.log_err("agy_state: no mode given")
        return
    try:
        out = mode(C.read_input())
        if out:
            C.emit(out)
    except Exception as e:  # fail-open
        C.log_err(f"agy {argv[0]} failed: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
