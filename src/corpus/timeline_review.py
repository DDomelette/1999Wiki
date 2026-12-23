"""Opt-in review of dates outside dossiers. This is not a complete event or story index."""
import json
from collections import Counter

from .core.manifest import digest, provenance, publish_manifest, require_empty, write_json
from .core.registry import WIKI
from .core.snapshot import Snapshot
from .media_index import write_rows
from .parsers.timeline import POOLS, STORY, activity_windows, pool_windows, story_clocks


def activity_titles(path):
    # Discover names first, then let Snapshot select the latest revision even if
    # the revision which introduced the template is no longer the current one.
    needle = "活动数据".encode()
    with path.open("rb") as stream:
        for line in stream:
            if needle in line or b"\\u6d3b\\u52a8\\u6570\\u636e" in line:
                title = json.loads(line)["title"]
                if ":" not in title and title != "常用模板":
                    yield title


def render(rows):
    labels = {"activity": "活动", "pool": "卡池"}
    lines = ["# 活动、卡池与剧情时间核对", "",
             "[结构化记录](timeline.jsonl) · [来源修订](sources.json)", "",
             "按活动数据模板的起止字段和征集系统的具名卡池行取样。活动的 default 与 gl 字段分开。"
             "不补时区，不以商店开放时间代替活动时间。常驻、时间不定及纯正文描述未纳入。", "",
             "卡池年份取同表年标题。结束月早于开始月且未写年份时保留原文。"
             "表中的日期顺序异常和不完整记录暂不用于时间范围筛选。", ""]
    windows = [r for r in rows if r["kind"] in labels]
    for ok, heading in [(False, "待复核"), (True, "起止时间可比较")]:
        lines += [f"## {heading}", "", "| 类型 | 名称 | 开始 | 结束 | 来源行 |",
                  "| --- | --- | --- | --- | ---: |"]
        for row in windows:
            window = row["window"]
            if bool(window and window["status"] == "ok") != ok:
                continue
            label = labels[row["kind"]]
            if row.get("variant") == "gl":
                label += "（gl）"
            name = row["name"] + (f"（{row['subscript']}）" if row.get("subscript") else "")
            a, b = ((window[k]["value"] or window[k]["raw"] or "—") if window else "—" for k in ("start", "end"))
            lines.append(f"| {label} | {name} | {a} | {b} | {row['source_ref']['line']} |")
        lines.append("")
    lines.extend(["## 剧情页的纪年", "", "按页面图例保留三个时间字段。相对年、模糊年代和暴雨跨度保留原文。"
                  "无标题节点用原页行号定位，页面顺序不用于推断先后。", "",
                  "| 节点 | 暴雨纪年 | 阿派朗岛纪年 | 外界时空反映的年代 | 来源行 |",
                  "| --- | --- | --- | --- | ---: |"])
    for row in rows:
        if row["kind"] != "story":
            continue
        values = [row["clocks"].get(k, {}).get("raw", "—") for k in ("暴雨纪年", "阿派朗岛纪年", "外界时空反映的年代")]
        lines.append(f"| {row['name'] or '—'} | {' | '.join(values)} | {row['source_ref']['line']} |")
    return "\n".join(lines) + "\n"


def build_review(root, out, build_name, build_date):
    require_empty(out)
    snapshot = Snapshot(root, index_data=False)
    titles = set(activity_titles(root / WIKI))
    snapshot.index(WIKI, titles | {POOLS, STORY})
    rows = []
    for name in sorted(titles):
        rows.extend(activity_windows(name, snapshot.record(name, wiki=True) or ""))
    rows.extend(pool_windows(snapshot.record(POOLS, wiki=True) or ""))
    rows.extend(story_clocks(snapshot.record(STORY, wiki=True) or ""))
    for kind, title in (("pool", POOLS), ("story", STORY)):
        if not any(row["kind"] == kind for row in rows):
            raise ValueError(f"{title} 未能解析任何时间记录，请核对快照和页面结构")
    counts = Counter()
    for row in rows:
        if row["kind"] == "story":
            status = "mapped" if row["clocks"] else "unmapped"
        else:
            status = (row["window"] or {}).get("status", "unparsed")
        counts[f"{row['kind']}_{status}"] += 1
    sources = {name: {k: v for k, v in data.items() if k != "url"} for name, data in snapshot.sources.items()}
    out.mkdir(parents=True, exist_ok=True)
    write_rows(out / "timeline.jsonl", rows)
    write_json(out / "sources.json", sources)
    (out / "README.md").write_text(render(rows), encoding="utf8", newline="\n")
    publish_manifest(out, {"schema": "corpus-v2-timeline-review/v1", "scope": "timeline-review",
                           "build": build_name, "date": build_date, "source_snapshot": root.name,
                           "counts": dict(counts), "issues": snapshot.issues, "inputs": {WIKI: digest(root / WIKI)},
                           "generator": provenance(("src/corpus/timeline_review.py", "src/corpus/parsers/timeline.py"),
                                                   "活动数据 begin/end + 征集系统 + 剧情时间线")})
    print("时间核对", dict(counts))
