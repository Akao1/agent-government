# -*- coding: utf-8 -*-
"""UserPromptSubmit 钩子：用户的消息命中词表或“记一下”时，写待处理标记并注入一句提醒。

不判断语义，只认词。2026-12-06 记忆体系 2.0 起每轮还做两件事：
① 把这句话原样交给 state_common.archive_said 存档（公司区不存）；
② 跨窗口热刷新——别的窗口或别的工具改过 status.md／preferences.md 就补注现行表全文。
2026-12-08 起，命中规矩类口语（纠偏／禁令／定规）的标记记为 rule：这类标记 resolve 放不走，要用 rule 登记，
确属词撞上的误判用 dismiss 写明理由。带“记一下：”的句子仍记 explicit（明确指令，dismiss 不能撤销）。文件读写都在 state_common 里，本脚本不碰文件。失败放行，公司区不处理。
"""
import state_common as C

CMD = C.STORE_CMD   # 解释器与脚本路径见 state_common 的配置说明


def handle(data, tool="ZCode", project=None):
    """返回 ZCode 钩子输出；没有可注入的内容或公司区返回 None。Antigravity 适配器以 tool="Antigravity" 复用。"""
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        return None
    project = project or C.project_dir(data)
    if C.in_company(project):
        return None
    session = C.session_id(data)
    event = C.event_name(data, "UserPromptSubmit")
    C.archive_said(session, project, tool, prompt)
    refresh = C.refresh_output(project, session, event)
    hits = C.find_hits(prompt)
    explicit = C.is_explicit(prompt)
    if not hits and not explicit:
        return refresh
    # “记一下：”是明确指令，排在规矩类词前面：两者同时命中仍记 explicit——dismiss 只拒 explicit，明确指令就撤销不了；
    # resolve 那条拦截同时看命中标签，照样拒绝。（2026-12-08 审读修复：原先规矩类优先，混合句能被 dismiss 放掉）
    kind = "explicit" if explicit else ("rule" if C.rule_like(hits) else "keyword")
    C.add_flag(session, project, prompt, hits, kind)
    pj = project.replace("\\", "/")
    shown = "、".join(hits) if hits else "无（固定说法）"
    source = {"rule": "规矩／纠偏类口语", "explicit": "固定说法"}.get(kind, "词表")
    text = (
        f"[状态对账·程序提醒] 本句可能改变了某个节点的现值、立了规矩或纠了偏"
        f"（命中：{shown}；类型：{source}；本会话编号 {session or '未知'}）。\n"
        f"按实际情况三选一，在本轮内运行：\n"
        f"- 改了客观现值（套餐、账号、配置、主线进度）：\n"
        f"  {CMD} set --project \"{pj}\" --session \"{session}\" --tool {tool} --key \"事项\" --value \"新值\" --basis \"用户本句原话\"\n"
        f"- 立了长期规矩、划了禁令边界或纠正了你的理解：\n"
        f"  {CMD} rule --project \"{pj}\" --session \"{session}\" --tool {tool} --key \"规则名\" --value \"现行口径\" --basis \"用户本句原话\"\n"
        f"- 都没有，只是普通指令：\n"
        f"  {CMD} resolve --project \"{pj}\" --session \"{session}\" --note \"核对过，无变更\"\n"
        f"核对后只是词撞上了、这句既没改现值也不是规矩或纠偏（误判）：\n"
        f"  {CMD} dismiss --project \"{pj}\" --session \"{session}\" --reason \"为什么不是\"\n"
        "规矩和纠偏类标记不能拿 resolve 放跑（程序会拒绝）；误判用 dismiss 写明理由。未处理的话，本轮回答结束时会再次被要求处理。"
    )
    if refresh:
        text = refresh["hookSpecificOutput"]["additionalContext"] + "\n\n" + text
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def main():
    try:
        out = handle(C.read_input())
        if out:
            C.emit(out)
    except Exception as e:  # fail-open
        C.log_err(f"flag failed: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
