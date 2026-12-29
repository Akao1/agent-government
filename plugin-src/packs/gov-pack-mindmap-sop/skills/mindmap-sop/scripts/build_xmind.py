# -*- coding: utf-8 -*-
"""大纲 Markdown → .xmind 文件（XMind 2020 及以后版本的 JSON 格式）。

用法：
    python build_xmind.py <大纲.md> <输出.xmind> [--layout map|logic-right|org-chart]

大纲约定（与 render_png.py、xmind_to_outline.py 共用同一份文件）：
    # 中心主题
    - 一级分支
      - 二级
        - 叶子
        #> 〈外框标题〉
        *> 〈概要标题〉
    - 一级分支

    <!-- mindmap:links
    一级分支 > 二级 -> 另一个一级分支 > 二级 : 联系线上的说明
    -->

    <!-- mindmap:internal -->
    此注释之后的内容不进导图（依据素材、假设、待核实等内部说明）。

外框 `#>` 和概要 `*>` 写在它上面那一段同级节点的末尾：这一段从上一个标记之后出现的第一个
普通节点算起，到标记所在的位置为止。不带个数＝管整段；`#>3 标题`＝只管这段的最后 3 个
（个数紧跟标记，中间不留空格）。连续几行标记说的是同一段。
概要可以带备注、下面可以挂子节点；外框只是圈，不能带备注，下面不能挂节点。
联系线用「>」连出从一级分支到目标节点的标题路径，两端都必须能唯一找到。

脚本做三件事：把列表层级原样转成主题树；写 .xmind；回读校验。
另外按技能规则提醒超标（单节点超过 24 字、中心主题以下超过四层、总数超过三百、
向右逻辑图下一级分支过多、外框过多、一级分支少于两个、标题里带「>」），只提醒不拦。
节点写法有问题时直接报错并指出行号，不猜着修。
"""
import argparse
import hashlib
import json
import re
import sys
import uuid
import zipfile
from pathlib import Path

LAYOUTS = {
    # 放射状导图：适合梳理思路、汇报结构；一级分支多时用它，左右分布不会排得很长
    "map": "org.xmind.ui.map.unbalanced",
    # 向右逻辑图：适合需求清单、功能清单这类要逐条看的树
    "logic-right": "org.xmind.ui.logic.right",
    # 组织结构图（向下）：适合角色、组织层级
    "org-chart": "org.xmind.ui.org-chart.down",
}
LIST_ITEM = re.compile(r"^( *)[-*+] +(.*)$")
MARKER = re.compile(r"^( *)(\*>|#>)(\d+(?=\s))?\s*(.*?)\s*$")  # 个数后面必须是空白，免得把「3个模块」这种标题拆错
NOTE = re.compile(r"<!--\s*note:\s*(.*?)\s*-->", re.S)
LINK_LINE = re.compile(r"^(.*?)\s*->\s*(.*?)(?:\s+:\s+(.*\S))?$")
LINKS_OPEN = "<!-- mindmap:links"
INTERNAL_MARK = "<!-- mindmap:internal -->"
ARROW_END = "org.xmind.arrowShape.triangle"
MAX_TITLE_WARN = 24  # 单节点字数硬上限，与预览图的截断位置一致
MAX_NODES_WARN = 300  # 节点总数超过这个数：提醒拆图
MAX_DEPTH_WARN = 5  # 含中心主题的层数；规则是「中心主题以下四层封顶」
MANY_BRANCHES_WARN = 7  # 向右逻辑图下一级分支达到这个数：提醒换放射布局
MANY_BOUNDARIES_WARN = 2  # 外框超过这个数：提醒克制（规则是每图一两个）
MARKER_NAME = {"boundary": "外框", "summary": "概要"}


class OutlineError(Exception):
    pass


def digest(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:26]


def clean_title(text):
    """去掉 Markdown 强调符号和备注注释，只留纯文本。"""
    text = NOTE.sub("", text)
    text = re.sub(r"(\*\*|__|~~|`)(.+?)\1", r"\2", text)
    return text.strip()


def split_note(body):
    """把一行节点拆成 (标题, 备注)。"""
    m = NOTE.search(body)
    return clean_title(body), (" ".join(m.group(1).split()) if m else "")


def has_marker(nodes):
    return any("kind" in n or has_marker(n.get("children", [])) for n in nodes)


def path_segments(text, no):
    segs = [s.strip() for s in text.split(">")]
    if not segs or any(not s for s in segs):
        raise OutlineError(f"第 {no} 行：联系线路径「{text[:30]}」有空段，用「>」逐级写出标题")
    return segs


def parse_link(text, no):
    m = LINK_LINE.match(text)
    if not m:
        raise OutlineError(f"第 {no} 行：联系线要写成「起点路径 -> 终点路径 : 说明」，找到「{text[:30]}」")
    return {"from": path_segments(m.group(1), no), "to": path_segments(m.group(2), no),
            "label": (m.group(3) or "").strip(), "line": no}


def resolve_markers(node):
    """把节点里的标记行折算成区间。区间下标指向这个节点保留下来的普通子节点。"""
    kept, run, prev_marker, pending = [], [], False, []
    for item in node["children"]:
        if "kind" not in item:
            # 标记后面再出现普通节点，就开始新的一段
            if prev_marker:
                run = []
            prev_marker = False
            run.append(item)
            kept.append(item)
            continue
        prev_marker = True
        count = item["count"]
        if count is not None and (count < 1 or count > len(run)):
            raise OutlineError(
                f"第 {item['line']} 行：{MARKER_NAME[item['kind']]}管上面 {count} 个节点，但上面只有 {len(run)} 个同级节点"
            )
        target = run if count is None else run[-count:]
        if not target:
            raise OutlineError(f"第 {item['line']} 行：{MARKER_NAME[item['kind']]}上面没有同级节点")
        if item["kind"] == "boundary" and item["children"]:
            raise OutlineError(f"第 {item['line']} 行：外框下面不能再挂节点")
        if item["kind"] == "boundary" and item["note"]:
            raise OutlineError(
                f"第 {item['line']} 行：外框不能带备注（XMind 的外框没有备注），说明写进外框标题，或者写到它圈的节点上"
            )
        if item["kind"] == "summary" and has_marker(item["children"]):
            raise OutlineError(f"第 {item['line']} 行：概要下面不能再加概要或外框")
        pending.append((item, target))
    pos = {id(c): i for i, c in enumerate(kept)}
    node["children"] = kept
    node["summaries"] = []
    node["boundaries"] = []
    for item, target in pending:
        record = {"title": item["title"], "note": item["note"], "line": item["line"],
                  "start": pos[id(target[0])], "end": pos[id(target[-1])]}
        if item["kind"] == "summary":
            record["children"] = item["children"]
            node["summaries"].append(record)
        else:
            node["boundaries"].append(record)
    for child in kept:
        resolve_markers(child)


def parse(path):
    """读大纲，返回 (根节点, 提醒, 联系线)。节点是嵌套字典：
    {title, note, children, summaries, boundaries, line}。"""
    raw = Path(path).read_text(encoding="utf-8-sig")
    root = None
    stack = []
    warnings = []
    links = []
    mode = "tree"
    for no, line in enumerate(raw.splitlines(), 1):
        if mode == "links":
            if INTERNAL_MARK in line:
                raise OutlineError(f"第 {no} 行：上面的联系线区块没有用「-->」收尾")
            if line.strip().startswith("<!--"):  # 块里夹的整行注释不算联系线，也不结束区块
                continue
            text = line.split("-->", 1)[0].strip()
            if text:
                links.append(parse_link(text, no))
            if "-->" in line:
                mode = "tree"
            continue
        if INTERNAL_MARK in line:
            break
        if LINKS_OPEN in line:
            rest = line.split(LINKS_OPEN, 1)[1]
            if "-->" in rest:  # 单行写法：<!-- mindmap:links A -> B -->
                text = rest.split("-->", 1)[0].strip()
                if text:
                    links.append(parse_link(text, no))
            else:
                mode = "links"
            continue
        if not line.strip() or line.lstrip().startswith("<!--"):
            continue
        if root is None:
            m = re.match(r"^# (.+)$", line)
            if not m:
                raise OutlineError(f"第 {no} 行：中心主题之前只允许空行和注释，找到「{line.strip()[:30]}」")
            root = {"title": clean_title(m.group(1)), "note": "", "children": [], "line": no}
            continue
        if "\t" in line:
            raise OutlineError(f"第 {no} 行：缩进请用空格，不要用 Tab")
        mk = MARKER.match(line)
        if mk:
            indent, token, count, body = mk.groups()
            title, note = split_note(body)
            if count is None and re.match(r"^\d+\s", title):
                raise OutlineError(
                    f"第 {no} 行：个数要紧跟标记写成「{token}2 标题」，中间不留空格；"
                    f"标题本身就是数字加空格开头的，在前面加个字（找到「{title[:20]}」）"
                )
            node = {"kind": "boundary" if token == "#>" else "summary",
                    "count": int(count) if count else None, "title": title, "note": note,
                    "children": [], "line": no}
        elif line.lstrip().startswith("#"):
            raise OutlineError(f"第 {no} 行：导图正文里不要再用 # 标题，层级统一用 - 列表表示（「{line.strip()[:30]}」）")
        else:
            m = LIST_ITEM.match(line)
            if not m:
                raise OutlineError(
                    f"第 {no} 行：无法转成节点（表格、引用、代码块不能进导图），找到「{line.strip()[:30]}」"
                )
            indent, body = m.group(1), m.group(2)
            title, note = split_note(body)
            if not title:
                raise OutlineError(f"第 {no} 行：节点没有文字")
            if ">" in title:
                warnings.append(f"第 {no} 行：节点「{title[:24]}」的标题里有「>」，这个节点做不了联系线的端点")
            node = {"title": title, "note": note, "children": [], "line": no}
        if len(indent) % 2:
            raise OutlineError(f"第 {no} 行：缩进 {len(indent)} 个空格，不是 2 的倍数")
        if len(node["title"]) > MAX_TITLE_WARN:
            warnings.append(
                f"第 {no} 行：节点「{node['title'][:MAX_TITLE_WARN]}…」共 {len(node['title'])} 字，"
                f"超过 {MAX_TITLE_WARN} 字，拆成子节点或把细节写进 note"
            )
        depth = len(indent) // 2
        if depth > len(stack):
            raise OutlineError(
                f"第 {no} 行：从第 {len(stack)} 级直接跳到第 {depth + 1} 级，中间缺一级（「{node['title'][:30]}」）"
            )
        if depth == 0:
            root["children"].append(node)
            stack = [node]
        else:
            del stack[depth:]
            stack[depth - 1]["children"].append(node)
            stack.append(node)
    if root is None:
        raise OutlineError("没找到中心主题：文件第一个非空行应是「# 主题」")
    if not root["children"]:
        raise OutlineError("中心主题下没有任何分支：导图至少要有一个一级分支")
    resolve_markers(root)
    return root, warnings, links


def outline_size(nodes):
    """这些节点连同它们的后代一共有几个。"""
    return sum(1 + outline_size(n["children"]) for n in nodes)


def walk(nodes, depth=1):
    """逐个产出 (节点, 深度)，不含概要主题。一级分支深度为 1。"""
    for n in nodes:
        yield n, depth
        yield from walk(n["children"], depth + 1)


def walk_marks(nodes):
    """逐个产出 (类型, 记录, 所属节点)。"""
    for n in nodes:
        for kind in ("summaries", "boundaries"):
            for record in n.get(kind, []):
                yield kind, record, n
        yield from walk_marks(n["children"])


def build_topic(node, parent_id, index, is_root, path, ids):
    tid = digest(parent_id, index, node["title"])
    if path:
        ids.setdefault(path, []).append(tid)  # 联系线按「标题路径」找节点
    topic = {"id": tid, "title": node["title"]}
    if is_root:
        topic["class"] = "topic"
    if node.get("note"):
        topic["notes"] = {"plain": {"content": node["note"]}}
    children = node.get("children", [])
    summaries = node.get("summaries", [])
    if children or summaries:
        topic["children"] = {}
    if children:
        topic["children"]["attached"] = [
            build_topic(c, tid, i, False, path + (c["title"],), ids) for i, c in enumerate(children)
        ]
    if summaries:
        # 概要主题是真实主题，挂在父主题的 children.summary 下；区间存在父主题的 summaries 里
        topic["summaries"] = []
        topic["children"]["summary"] = []
        for i, s in enumerate(summaries):
            sid = digest(tid, "summary", i)
            topic["summaries"].append(
                {"id": digest(tid, "summary-info", i), "range": f"({s['start']},{s['end']})", "topicId": sid}
            )
            summary_topic = {"id": sid, "title": s["title"]}
            if s.get("note"):
                summary_topic["notes"] = {"plain": {"content": s["note"]}}
            if s.get("children"):
                summary_topic["children"] = {"attached": [
                    build_topic(c, sid, k, False, (), ids) for k, c in enumerate(s["children"])
                ]}
            topic["children"]["summary"].append(summary_topic)
    if node.get("boundaries"):
        topic["boundaries"] = []
        for i, b in enumerate(node["boundaries"]):
            boundary = {"id": digest(tid, "boundary", i), "range": f"({b['start']},{b['end']})"}
            if b["title"]:
                boundary["title"] = b["title"]
            topic["boundaries"].append(boundary)
    return topic


def resolve_endpoint(ids, segments, line):
    found = ids.get(tuple(segments))
    if not found:
        deeper = sorted({k[len(segments)] for k in ids if k[: len(segments)] == tuple(segments)})
        hint = (f"；它下面还有：{'、'.join(deeper[:6])}，要一直写到目标那一级" if deeper
                else "；节点标题里带「>」的做不了联系线端点，换个端点或改标题")
        raise OutlineError(f"第 {line} 行：联系线找不到节点「{' > '.join(segments)}」{hint}")
    if len(found) > 1:
        raise OutlineError(
            f"第 {line} 行：联系线节点「{' > '.join(segments)}」有 {len(found)} 个同名节点，把路径写到能区分的那一级"
        )
    return found[0]


def build(root_node, layout, links):
    """按 XMind 26 自己保存文件时的字段形态写。少写 revisionId、zones 这些字段，或把
    layoutEngineVersion 写成旧值，XMind 打开时就会补全并把文档标成「已编辑」。"""
    ids = {}
    root = build_topic(root_node, "root", 0, True, (), ids)
    root["structureClass"] = LAYOUTS[layout]
    sheet_id = digest("sheet", root_node["title"])
    sheet = {
        "id": sheet_id,
        "revisionId": str(uuid.uuid4()),
        "class": "sheet",
        "rootTopic": root,
        "title": root_node["title"],
        "arrangeableLayerOrder": [root["id"]],
        "topicPositioning": "fixed",
        "zones": [],
        "theme": {},
    }
    if links:
        sheet["relationships"] = []
        for i, link in enumerate(links):
            a = resolve_endpoint(ids, link["from"], link["line"])
            b = resolve_endpoint(ids, link["to"], link["line"])
            if a == b:
                raise OutlineError(f"第 {link['line']} 行：联系线的起点和终点是同一个节点")
            sheet["relationships"].append({
                "id": digest("relationship", i, a, b),
                "end1Id": a,
                "end2Id": b,
                "title": link["label"],
                "style": {"id": digest("relationship-style", i, a, b), "properties": {"arrow-end-class": ARROW_END}},
            })
    content = [sheet]
    metadata = {
        "dataStructureVersion": "2",
        "creator": {"name": "mindmap-sop", "version": "1.1"},
        "layoutEngineVersion": "5",
        "activeSheetId": sheet_id,
    }
    manifest = {"file-entries": {"content.json": {}, "metadata.json": {}}}
    return content, metadata, manifest


def write_xmind(out, content, metadata, manifest):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("content.json", json.dumps(content, ensure_ascii=False, indent=1))
        z.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=1))
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    tmp.replace(out)
    return out


def topic_size(topic):
    """这个主题连同它下面挂的子主题一共有几个。"""
    return 1 + sum(topic_size(c) for c in (topic.get("children") or {}).get("attached", []))


def readback(path):
    """重新打开 .xmind，数一遍主题、层数和三种标记，确认文件结构没有在写入时走样。
    概要主题和它下面的子主题在 XMind 里也算主题，单独计数。"""
    with zipfile.ZipFile(path) as z:
        names = sorted(z.namelist())
        content = json.loads(z.read("content.json").decode("utf-8"))
    counts = {"nodes": 0, "summaries": 0, "summary_topics": 0, "boundaries": 0}
    deepest = [0]

    def visit(topic, depth):
        counts["nodes"] += 1
        deepest[0] = max(deepest[0], depth)
        counts["boundaries"] += len(topic.get("boundaries", []))
        children = topic.get("children") or {}
        for child in children.get("attached", []):
            visit(child, depth + 1)
        for st in children.get("summary", []):
            counts["summaries"] += 1
            counts["summary_topics"] += topic_size(st)

    sheet = content[0]
    visit(sheet["rootTopic"], 1)
    counts["relationships"] = len(sheet.get("relationships", []))
    counts["depth"] = deepest[0]
    counts["zip_entries"] = names
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description="大纲 Markdown → .xmind")
    ap.add_argument("outline")
    ap.add_argument("out")
    ap.add_argument("--layout", choices=sorted(LAYOUTS), default="logic-right")
    a = ap.parse_args(argv)
    try:
        root_node, warnings, links = parse(a.outline)
    except OutlineError as e:
        print(f"[大纲有问题] {e}", file=sys.stderr)
        return 2
    tops = root_node["children"]
    items = list(walk(tops))
    count = 1 + len(items)
    depth = max((d for _, d in items), default=0) + 1 if items else 1
    marks = {"summaries": 0, "boundaries": 0}
    summary_children = 0  # 概要下面挂的子节点（含更深层），XMind 里它们都算主题
    for kind, record, _ in walk_marks([root_node]):
        marks[kind] += 1
        if kind == "summaries":
            summary_children += outline_size(record["children"])
    xmind_topics = count + marks["summaries"] + summary_children  # XMind 右下角「主题」应显示的数
    if len(tops) < 2:
        warnings.append(f"一级分支只有 {len(tops)} 个，导图通常至少两个分支")
    if count > MAX_NODES_WARN:
        warnings.append(f"共 {count} 个节点，超过 {MAX_NODES_WARN} 个读起来吃力，按端或按模块拆成多张图")
    if depth > MAX_DEPTH_WARN:
        warnings.append(
            f"做到中心主题以下第 {depth - 1} 层，规则是四层封顶；把最深层的内容上提一级（并进上一层节点或写进它的 note），"
            f"仍超就按端、按模块拆成多张图"
        )
    if len(tops) >= MANY_BRANCHES_WARN and a.layout == "logic-right":
        warnings.append(
            f"一级分支有 {len(tops)} 个，向右逻辑图会排得很长；考虑加 --layout map 换成放射布局（左右分布）"
        )
    if marks["boundaries"] > MANY_BOUNDARIES_WARN:
        warnings.append(f"外框有 {marks['boundaries']} 个，规则是每图一两个，只用在分组不明显的地方")
    try:
        content, metadata, manifest = build(root_node, a.layout, links)
    except OutlineError as e:
        print(f"[大纲有问题] {e}", file=sys.stderr)
        return 2
    out = write_xmind(a.out, content, metadata, manifest)
    rb = readback(out)
    ok = (rb["nodes"] == count and rb["depth"] == depth and rb["summaries"] == marks["summaries"]
          and rb["boundaries"] == marks["boundaries"] and rb["relationships"] == len(links)
          and rb["summary_topics"] == marks["summaries"] + summary_children)
    result = {
        "ok": ok,
        "out": str(out),
        "layout": a.layout,
        "nodes": count,
        "depth": depth,
        "top_branches": len(tops),
        "summaries": marks["summaries"],
        "summary_children": summary_children,
        "xmind_topics": xmind_topics,
        "boundaries": marks["boundaries"],
        "relationships": len(links),
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "warnings": warnings,
    }
    if not ok:
        result["error"] = (
            f"回读到 {rb['nodes']} 个节点、{rb['depth']} 层、{rb['summaries']} 个概要、{rb['summary_topics']} 个概要主题、"
            f"{rb['boundaries']} 个外框、{rb['relationships']} 条联系线；大纲是 {count} 个节点、{depth} 层、"
            f"{marks['summaries']} 个概要、{marks['summaries'] + summary_children} 个概要主题、"
            f"{marks['boundaries']} 个外框、{len(links)} 条联系线"
        )
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
