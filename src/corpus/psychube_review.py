"""Reproducible ascension preview. This does not publish psychube dossiers."""
from __future__ import annotations

from collections import Counter

from .core.manifest import digest, provenance, publish_manifest, require_empty, write_json
from .core.snapshot import Snapshot
from .parsers.psychube import INFOBOX, LIST, PSYCH_MAP, WIKI_PAGES, review_ascension
from .parsers.versions import VERSION
from .relations import export_registry, psychube_registry
from .times import export_times, psychube_times


LABELS = {"psychube": "心相", "experience_material": "经验材料",
          "amplification_material": "增幅材料", "outside_list": "列表范围外"}


def render_review(review):
    rules, records = review["rules"], review["records"]
    counts = Counter(r["kind"] for r in records)
    by_rule = Counter(r["rule_key"] for r in records)
    stages = sum(by_rule[key] * len(rows) for key, rows in rules.items())
    lines = [
        "# 心相升维材料核对稿", "",
        "[实体与物品反查](relations/README.md) · [日期与版本](audit/time.md) · [来源依赖](audit/dependencies.json)", "",
        f"快照 `{review['source_snapshot']}`，共 {len(records)} 条索引记录。" +
        "，".join(f"{label} {counts[key]} 条" for key, label in LABELS.items()) + "。", "",
        f"按原始稀有度 `rare` 关联 {len(rules)} 组配置，共匹配 {stages} 个升维阶段。强化经验和增幅消耗另计。", "",
        "## 消耗与来源", "",
        "| 原始 rare | 心相数 | 升维等级 | 材料 | 货币 | 模块内配置起始行 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for key, rows in rules.items():
        for row in rows:
            costs = " | ".join(f"{item['name']} ×{item['quantity']:,}" for item in row["materials"])
            lines.append(f"| {key} | {by_rule[key]} | Lv. {row['level']} | {costs} | {row['module_line']} |")
    lines.extend([
        "", "## 如何回查", "",
        f"列表范围为 `id < {review['list_id_limit_exclusive']}`。范围内两个材料标记均为 0 时，按 `rare` 查升维配置。",
        "在[结构化核对数据](review.json)中，用 `records[].rule_key` 查 `rules`，再按 `cost_ref`、"
        "`currency_ref` 和 `source_ref` 查 `sources`。", "",
    ])
    for title in (INFOBOX, LIST, PSYCH_MAP):
        source = review["sources"][title]
        lines.append(f"- `{title}`，修订 `{source['revision']}`，源文件 `{source['file']}` 第 {source['line']} 行。")
    lines.extend(["", "## 索引明细", "",
                  "| 编号 | 名称 | 归类 | rare | isExpEquip | isSpRefine | 规则键 |",
                  "| --- | --- | --- | --- | --- | --- | --- |"])
    for r in sorted(records, key=lambda r: (r["kind"] == "psychube", r["kind"], r["id"])):
        lines.append(f"| {r['id']} | {r['name']} | {LABELS[r['kind']]} | {r['rare']} | {r['isExpEquip']} | "
                     f"{r['isSpRefine']} | {r['rule_key'] or '—'} |")
    return "\n".join(lines) + "\n"


def build_review(root, out, build_name, build_date):
    require_empty(out)
    snapshot = Snapshot(root)
    titles = {VERSION, *WIKI_PAGES}
    for identifier in (snapshot.record(PSYCH_MAP) or {}).get("list") or []:
        page = snapshot.record(f"Data:Psych/{identifier}.json")
        if page and page.get("name"):
            titles.add(page["name"])
    snapshot.index("wikitext.jsonl", titles)
    review = review_ascension(snapshot)
    registry = psychube_registry(review)
    times = psychube_times(snapshot, review, registry)
    counts = Counter(r["kind"] for r in review["records"])
    manifest = {
        "schema": "corpus-v2-psychube-review/v1", "scope": "psychube-ascension-review",
        "build": build_name, "date": build_date, "source_snapshot": root.name, "counts": counts,
        "inputs": {name: digest(root / name) for name in ("data_pages.jsonl", "wikitext.jsonl")},
        "generator": provenance(("src/corpus/psychube_review.py",),
                                "Data:Psych/map.json + Equip/List + Equip/Infobox + 心相数据 + Version"),
    }
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "review.json", review)
    (out / "README.md").write_text(render_review(review), encoding="utf-8", newline="\n")
    manifest["registry"] = export_registry(registry, out)
    manifest["times"] = export_times(snapshot, out, times)
    publish_manifest(out, manifest)
    print("心相升维核对", dict(counts))
