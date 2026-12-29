# -*- coding: utf-8 -*-
"""Stop 钩子：本会话有待处理的状态标记时要求继续。

输出 continue 为 true，原因文字经 hookSpecificOutput.additionalContext 进上下文（应用内置的会话邮箱钩子同一写法）。
催 MAX_NUDGES 次仍未处理则结案为 over_limit 并放行，留给周体检。失败放行，公司区不处理。
"""
import state_common as C

CMD = C.STORE_CMD   # 解释器与脚本路径见 state_common 的配置说明


def handle(data, tool="ZCode", project=None):
    """返回 ZCode 钩子输出；没有待处理标记、超过次数或公司区返回 None。Antigravity 适配器以 tool="Antigravity" 复用。"""
    project = project or C.project_dir(data)
    if C.in_company(project):
        return None
    session = C.session_id(data)
    if not session:
        C.log_err("stop payload has no session_id; falling back to newest pending file")
    pend = C.load_pending(project, session)
    items = (pend or {}).get("items") or []
    if not pend or not items:
        return None
    real = pend.get("session") or session
    n = int(pend.get("nudges", 0))
    if n >= C.MAX_NUDGES:
        C.clear_pending(project, real, "over_limit", f"催 {C.MAX_NUDGES} 次仍未处理，转周体检")
        return None
    pend["nudges"] = n + 1
    C._write_json(C.pending_path(project, real), pend)
    pj = project.replace("\\", "/")
    excerpts = "\n".join("- " + str(it.get("excerpt", "")) for it in items[:5])
    reason = (
        f"[状态对账·第 {n + 1} 次提醒] 本会话有 {len(items)} 条消息可能改变了现值、立了规矩或纠了偏，尚未处理：\n"
        f"{excerpts}\n"
        f"按实际情况三选一，处理完才能结束：\n"
        f"- 改了客观现值：{CMD} set --project \"{pj}\" --session \"{real}\" --tool {tool} --key \"事项\" --value \"新值\" --basis \"用户原话\"\n"
        f"- 立了长期规矩、划了禁令边界或纠正了理解：{CMD} rule --project \"{pj}\" --session \"{real}\" --tool {tool} --key \"规则名\" --value \"现行口径\" --basis \"用户原话\"\n"
        f"- 都没有：{CMD} resolve --project \"{pj}\" --session \"{real}\" --note \"核对过，无变更\"\n"
        f"- 核对后只是词撞上了（误判）：{CMD} dismiss --project \"{pj}\" --session \"{real}\" --reason \"为什么不是\"\n"
        "规矩和纠偏类标记不能拿 resolve 放跑（程序会拒绝）；误判用 dismiss 写明理由。"
    )
    return {"continue": True, "reason": "状态对账未处理", "hookSpecificOutput": {
        "hookEventName": C.event_name(data, "Stop"), "additionalContext": reason}}


def main():
    try:
        out = handle(C.read_input())
        if out:
            C.emit(out)
    except Exception as e:  # fail-open
        C.log_err(f"stop failed: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
