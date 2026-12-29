# -*- coding: utf-8 -*-
"""从 .xmind 反向生成大纲 Markdown（build_xmind.py 的逆操作）。

用法：
    python xmind_to_outline.py <文件.xmind> <输出.md>

用在用户于 XMind 里改过图之后：先把图读回成大纲，再继续用大纲驱动生成，
保持「大纲是唯一事实源」。只认新版格式（包里有 content.json）；
旧版 XMind 8 文件只有 content.xml，不支持。

节点、备注、概要、外框、联系线会原样读回。大纲语法表达不了的东西——标签、图标标记、超链接、图片、
自由主题、标注主题、折叠状态、自定义样式、其余标签页……不会悄悄丢掉：读不回来的逐项列在输出的
not_converted 里，带所在节点的路径。区间也是：和更早结束的区间交叉的（外框圈三个、概要括前两个），
大纲写不出，同样列进去而不写。
原大纲里的内部说明（依据素材、假设、待核实）不在 .xmind 文件里，回读后输出一个空架子，要从上一版大纲抄回来。
布局也不在大纲里：输出的 layout 是原文件用的布局，重新生成时照它传 --layout。
"""
import argparse
import datetime
import hashlib
import html
import io
import json
import re
import sys
import zipfile
from pathlib import Path

INTERNAL_MARK = "<!-- mindmap:internal -->"
LINKS_OPEN = "<!-- mindmap:links"
MARKER = {"boundary": "#>", "summary": "*>"}
MARK_NAME = {"boundary": "外框", "summary": "概要"}
# 主题上大纲表达不了的属性 → 输出里的叫法
UNSUPPORTED = {"labels": "标签", "markers": "图标标记", "href": "超链接", "image": "图片",
               "style": "自定义样式", "customWidth": "自定义宽度",
               "structureClass": "分支自定义布局", "extensions": "扩展"}
# attached、summary 以外的子主题 → 输出里的叫法（detached 是自由主题，单独处理）
OTHER_CHILDREN = {"callout": "标注主题"}
LAYOUTS = {"org.xmind.ui.map.unbalanced": "map", "org.xmind.ui.logic.right": "logic-right",
           "org.xmind.ui.org-chart.down": "org-chart"}
ARROW_END = "org.xmind.arrowShape.triangle"
MAX_BYTES = 50 * 1024 * 1024
MISSING = object()  # 联系线的某一端在图上找不到对应主题（与「找到了但不支持做端点」的 None 区分）


class ReadError(Exception):
    pass


def read_source(arg):
    """校验输入：必须是真实存在的 .xmind 文件，返回 (路径, 字节内容)。"""
    src = Path(arg).resolve(strict=True)
    if not src.is_file():
        raise ReadError("不是文件")
    if src.suffix.lower() != ".xmind":
        raise ReadError("只接受 .xmind 文件")
    if src.stat().st_size > MAX_BYTES:
        raise ReadError(f"文件过大（{src.stat().st_size} 字节）")
    return src, src.read_bytes()


def one_line(text):
    """标题压成一行：大纲是按行解析的。「<!--」改掉，免得被当成注释的开头。"""
    return " ".join(str(text or "").split()).replace("<!--", "‹!--")


def note_of(topic):
    """取备注并压成一行：结束符「-->」换掉，免得把备注注释提前关掉。"""
    notes = topic.get("notes") or {}
    for key in ("plain", "realHTML"):
        content = (notes.get(key) or {}).get("content")
        if content:
            text = html.unescape(re.sub(r"<[^>]+>", "", str(content))) if key == "realHTML" else str(content)
            return " ".join(text.split()).replace("<!--", "‹!--").replace("-->", "–›")
    return ""


def parse_range(value):
    m = re.fullmatch(r"\((\d+),(\d+)\)", str(value or ""))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    return (min(a, b), max(a, b))


class Reader:
    def __init__(self):
        self.lines = []
        self.paths = {}  # 主题 id → 标题路径（从一级分支起），联系线用；概要下面的子节点生成器不支持，不登记
        self.report = {"nodes": 0, "summaries": 0, "boundaries": 0, "relationships": 0, "layout": None,
                       "not_converted": [], "skipped_sheets": []}

    def skip(self, kind, topic, where, why=""):
        """登记一样读不回来的东西。where 是所在节点的路径，用户要回到 XMind 里找它时用。"""
        item = {"kind": kind, "topic": topic, "where": where}
        if why:
            item["why"] = why
        self.report["not_converted"].append(item)

    def register(self, topic, path):
        """记住主题 id 对应的标题路径；path 为 None 表示它在图上存在、但大纲不支持它做联系线端点。"""
        if topic.get("id"):
            self.paths[topic["id"]] = None if path is None else list(path)

    def unsupported(self, obj, where, what="", skip=()):
        """主题（或外框、概要对象）上大纲表达不了的属性。what 用来区分这是谁的样式；skip 是不算的属性。"""
        for key, name in UNSUPPORTED.items():
            if key not in skip and obj.get(key):
                self.skip(f"{what}样式" if key == "style" and what else name, one_line(obj.get("title")), where)
        if obj.get("branch") == "folded":
            self.skip("折叠状态", one_line(obj.get("title")), where)

    def other_children(self, children, where):
        """attached、summary 以外的子主题：自由主题、标注主题，大纲里没有对应的写法。"""
        for key, items in children.items():
            if key in ("attached", "summary") or not isinstance(items, list):
                continue
            name = "自由主题" if key == "detached" else OTHER_CHILDREN.get(key, f"其他子主题（{key}）")
            for t in items:
                self.skip(name, one_line(t.get("title")), where)
                self.register(t, None)

    def topic(self, t, depth, path, where, counted=True):
        """写一个主题：自己一行，然后逐个写子主题；区间末尾落标记行。
        path 是从一级分支起的标题路径，None 表示这一支不能做联系线端点（概要下面的子节点，生成器不支持）；
        counted=False 表示不计入节点数（概要下面的子节点，与生成器的口径一致）。where 是上级的显示位置。"""
        title = one_line(t.get("title")) or "（无标题）"
        loc = " > ".join(path + [title]) if path is not None else f"{where} > {title}"
        line = "  " * depth + "- " + title
        note = note_of(t)
        if note:
            line += f" <!-- note: {note} -->"
        self.lines.append(line)
        if counted:
            self.report["nodes"] += 1
        if path is not None:
            path = path + [title]
        self.register(t, path)
        self.unsupported(t, loc)
        children = t.get("children") or {}
        self.other_children(children, loc)
        marks = self.marks(t, children, loc)
        for i, child in enumerate(children.get("attached", [])):
            self.topic(child, depth + 1, path, loc, counted)
            self.emit_marks(marks.get(i, []), depth + 1, loc)

    def emit_marks(self, items, depth, loc):
        """标记行写在一段同级节点之后，缩进和它们相同；概要自己的子节点跟在它后面，再多缩进一级。"""
        for kind, _count, mark_title, mark_note, sub in items:
            mark = ("  " * depth + f"{MARKER[kind]}{_count} " + one_line(mark_title)).rstrip()
            if mark_note:
                mark += f" <!-- note: {mark_note} -->"
            self.lines.append(mark)
            for s in sub:
                self.topic(s, depth + 1, None, f"{loc} > {one_line(mark_title)}", counted=False)

    def marks(self, t, children, loc):
        """把父主题上的概要、外框折算成「写到第几个子主题后面」。区间一律带显式个数，保证回读后再生成不走样。
        大纲只能写出「从某个同级节点起、到这一段末尾止」的区间：超出子节点数的、和更早结束的区间交叉的，
        写出来再生成会报错，所以只登记、不写。"""
        attached = children.get("attached", [])
        summary_topics = {s.get("id"): s for s in children.get("summary", [])}
        found = []  # (起点, 终点, 类型, 标题, 备注, 概要的子节点)
        for s in t.get("summaries") or []:
            rng = parse_range(s.get("range"))
            st = summary_topics.get(s.get("topicId"))
            if not rng or st is None:
                self.skip("概要", one_line((st or s).get("title")), loc, "区间或概要主题缺失")
                continue
            self.unsupported(st, loc, "概要")
            self.register(st, None)
            sub = st.get("children") or {}
            self.other_children(sub, f"{loc} > {one_line(st.get('title'))}")
            found.append((rng[0], rng[1], "summary", st.get("title"), note_of(st), sub.get("attached") or []))
        for b in t.get("boundaries") or []:
            rng = parse_range(b.get("range"))
            if not rng:
                self.skip("外框", one_line(b.get("title")), loc, "区间缺失")
                continue
            self.unsupported(b, loc, "外框")
            if b.get("notes"):
                self.skip("外框备注", one_line(b.get("title")), loc)
            found.append((rng[0], rng[1], "boundary", b.get("title"), "", []))
        # 同一段上外框排在概要前面，和技能文档里示例的顺序一致。
        # 能不能写，看已经写出去的标记：标记之后一出现普通节点，下一段就从那个普通节点开始。
        out, written_end = {}, None
        for start, end, kind, title, note, sub in sorted(found, key=lambda r: (r[1], r[0], r[2] != "boundary")):
            if end >= len(attached):
                self.skip(MARK_NAME[kind], one_line(title), loc, f"区间超出了下面 {len(attached)} 个同级节点")
                continue
            if written_end is not None and end > written_end and start <= written_end:
                self.skip(MARK_NAME[kind], one_line(title), loc,
                          "和更早结束的区间交叉，大纲只能写出「到这一段末尾止」的区间")
                continue
            written_end = end
            self.report["summaries" if kind == "summary" else "boundaries"] += 1
            out.setdefault(end, []).append((kind, end - start + 1, title, note, sub))
        return out

    def relationships(self, sheet, where):
        out = []
        for r in sheet.get("relationships") or []:
            a, b = self.paths.get(r.get("end1Id"), MISSING), self.paths.get(r.get("end2Id"), MISSING)
            title = one_line(r.get("title")) or "（无说明）"
            if a is None or b is None:
                self.skip("联系线", title, where, "有一端是中心主题、概要或自由主题，大纲不支持它做联系线端点")
                continue
            if a is MISSING or b is MISSING:
                self.skip("联系线", title, where, "在导图里找不到这一端的节点")
                continue
            if any(">" in seg for seg in a + b):
                self.skip("联系线", title, where, "端点标题里有「>」，写不成路径")
                continue
            props = (r.get("style") or {}).get("properties") or {}
            if props.get("arrow-end-class", ARROW_END) != ARROW_END or any(k != "arrow-end-class" for k in props):
                self.skip("联系线样式", title, where, "线型、线宽、颜色没有读回，只保留终点箭头和说明")
            self.report["relationships"] += 1
            line = f"{' > '.join(a)} -> {' > '.join(b)}"
            if r.get("title"):
                line += f" : {one_line(r['title'])}"
            out.append(line)
        return out


def convert(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except Exception as e:
        raise ReadError(f"不是有效的 .xmind 压缩包：{e}")
    names = set(z.namelist())
    if "content.json" not in names:
        if "content.xml" in names or "/content.xml" in names:
            raise ReadError("这是旧版 XMind 8 格式（只有 content.xml），本脚本不支持；请在 XMind 里另存为新版再试")
        raise ReadError("压缩包里没有 content.json")
    try:
        content = json.loads(z.read("content.json").decode("utf-8"))
    except ValueError as e:
        raise ReadError(f"content.json 解析失败：{e}")
    if not isinstance(content, list) or not content or not isinstance(content[0], dict) \
            or not content[0].get("rootTopic"):
        raise ReadError("content.json 里没有导图")
    sheet = content[0]
    reader = Reader()
    root = sheet["rootTopic"]
    root_title = one_line(root.get("title")) or "（无标题）"
    reader.lines.append("# " + root_title)
    reader.report["nodes"] = 1
    reader.unsupported(root, root_title, skip=("structureClass",))  # 中心主题的 structureClass 是整图的布局，单独报告
    structure = root.get("structureClass")
    reader.report["layout"] = LAYOUTS.get(structure, structure)
    if sheet.get("theme"):
        reader.skip("主题样式", "（整张导图）", "导图", "配色、字体、线条样式没有读回")
    # 中心主题自己的子主题与标记：与 topic() 同一套写法，只是标题行已经写过
    children = root.get("children") or {}
    reader.register(root, None)
    reader.other_children(children, root_title)
    marks = reader.marks(root, children, root_title)
    for i, child in enumerate(children.get("attached", [])):
        reader.topic(child, 0, [], root_title)
        reader.emit_marks(marks.get(i, []), 0, root_title)
    for extra in content[1:]:
        if isinstance(extra, dict):
            reader.report["skipped_sheets"].append(one_line(extra.get("title")) or "（无标题）")
    links = reader.relationships(sheet, root_title)
    return reader, links


def main(argv=None):
    ap = argparse.ArgumentParser(description=".xmind → 大纲 Markdown")
    ap.add_argument("xmind")
    ap.add_argument("out")
    a = ap.parse_args(argv)
    try:
        src, data = read_source(a.xmind)
        reader, links = convert(data)
    except (ReadError, OSError) as e:
        print(f"[读取失败] {e}", file=sys.stderr)
        return 2
    lines = list(reader.lines)
    if links:
        lines += ["", LINKS_OPEN] + links + ["-->"]
    stamp = datetime.date.today().isoformat()
    lines += [
        "", INTERNAL_MARK, "",
        "## 依据素材", "",
        f"- 回读自 {src.name}（{stamp}）。", "",
        "## 假设", "",
        "- （原大纲的假设不在 .xmind 文件里，从上一版大纲抄回来。）", "",
        "## 待核实", "",
        "- （原大纲的待核实不在 .xmind 文件里，从上一版大纲抄回来。）", "",
    ]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    report = {"ok": True, "out": str(out), "source": str(src),
              "sha256": hashlib.sha256(data).hexdigest()[:16]}
    report.update(reader.report)
    report["warnings"] = []
    if report["not_converted"]:
        report["warnings"].append(
            f"有 {len(report['not_converted'])} 处内容大纲表达不了（见 not_converted）：它们只留在原 .xmind 里，"
            f"用这份大纲重新生成的文件中不会再有，逐类转告用户，由用户定要不要保留"
        )
    if report["skipped_sheets"]:
        report["warnings"].append(f"只读了第一张导图，跳过：{'、'.join(report['skipped_sheets'])}")
    layout = report["layout"]
    if layout in LAYOUTS.values():
        if layout != "logic-right":
            report["warnings"].append(
                f"原文件是 {layout} 布局，重新生成时要加 --layout {layout}，不加会变成默认的向右逻辑图")
    else:
        report["warnings"].append(
            f"原文件的布局「{layout or '未标明'}」生成器不支持，用这份大纲重新生成会变成三种布局之一；交付时向用户说明")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
