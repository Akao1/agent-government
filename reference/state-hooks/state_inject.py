# -*- coding: utf-8 -*-
"""SessionStart 钩子：把偏好全文（preferences.md，≤MAX_PREF_LINES 行）与现状（status.md）注入会话上下文，
并记下本会话的快照（供跨窗口热刷新比对）。失败放行，公司区不注入。
2026-12-06 记忆体系 2.0：由只取必读层一节改为全文注入，指引由二选一改为三选一。"""
import state_common as C

STORE = C.STORE_CMD   # 解释器与脚本路径见 state_common 的配置说明
RULE = (
    "【状态层规则】答“现在是什么”类问题（套餐、账号、工具、方向、在办事项）以上面的现状为准；"
    "节点缺失或标“待确认”就问用户，不从历史推断。用户的话落在下面三种出口之一，当场处理（会话编号在钩子的提醒文字里）：\n"
    f"① 改变了某节点的客观现值（套餐、账号、配置、主线进度）→ {STORE} set --project \"工作区根\" --session \"会话编号\" --key \"事项\" --value \"新值\" --basis \"用户原话\"\n"
    f"② 立了长期规矩、划了禁令边界或纠正了你的理解 → {STORE} rule --project \"工作区根\" --session \"会话编号\" --key \"规则名\" --value \"现行口径\" --basis \"用户原话\"\n"
    f"③ 普通任务指令，没改现值也没立新规 → {STORE} resolve --project \"工作区根\" --session \"会话编号\" --note \"核对过，无变更\"\n"
    f"核对后只是词撞上了、这句既没改现值也不是规矩或纠偏（误判）→ {STORE} dismiss --project \"工作区根\" --session \"会话编号\" --reason \"为什么不是\"\n"
    "规矩和纠偏不能拿 resolve 放跑（程序会拒绝规矩类标记）；误判用 dismiss 写明理由。"
)


def handle(data, project=None):
    """返回 ZCode 钩子输出；公司区或不适用时返回 None。Antigravity 适配器传入 project 复用这一段。"""
    project = project or C.project_dir(data)
    if C.in_company(project):
        return None
    parts = [f"[状态层自动注入 · 偏好全文与现状 · 来源 {C.PREFS_FILE} 与 {C.STATUS_FILE}]"]
    pref = C.whole_file(C.PREFS_FILE, C.MAX_PREF_LINES, "preferences.md")
    parts.append(pref if pref is not None else "[偏好文件不存在：" + C.PREFS_FILE + "]")
    status = C.whole_file(C.STATUS_FILE, C.MAX_STATUS_LINES, "status.md")
    parts.append(status if status is not None else "[现状文件不存在：" + C.STATUS_FILE + "]")
    parts.append(RULE)
    session = C.session_id(data)
    if session:
        C.write_seen(project, session)
    return {"hookSpecificOutput": {
        "hookEventName": C.event_name(data, "SessionStart"),
        "additionalContext": "\n\n".join(parts),
    }}


def main():
    try:
        out = handle(C.read_input())
        if out:
            C.emit(out)
    except Exception as e:  # fail-open
        C.log_err(f"inject failed: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
