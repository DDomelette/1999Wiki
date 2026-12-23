"""Check identity and source consistency across two completed builds, without parsing a snapshot."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.corpus.core.manifest import digest, require_empty, write_json
from src.corpus.core.registry import DEPENDENCIES, SCHEMA
from src.corpus.media_index import read_rows


def load(folder, scope):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    if manifest["scope"] != scope or "selected_ids" in manifest:
        raise ValueError(f"需要完整的 {scope} 批次 {folder}")
    for file in ("relations/entities.jsonl", "relations/links.jsonl", DEPENDENCIES):
        if manifest["artifacts"].get(file) != digest(folder / file):
            raise ValueError(f"批次文件与清单不一致 {folder / file}")
    index = json.loads((folder / DEPENDENCIES).read_text(encoding="utf8"))
    if index["schema"] != SCHEMA:
        raise ValueError("来源依赖表版本不支持")
    entities = {}
    for row in read_rows(folder / "relations/entities.jsonl"):
        if row["id"] in entities:
            raise ValueError(f"实体重复 {row['id']}")
        entities[row["id"]] = row
    return manifest, entities, index["pages"]


def audit(characters, psychubes):
    left, roles, first = load(characters, "characters")
    right, review, second = load(psychubes, "psychube-ascension-review")
    if left["source_snapshot"] != right["source_snapshot"] or any(
        left["inputs"][k] != right["inputs"][k] for k in ("data_pages.jsonl", "wikitext.jsonl")
    ):
        raise ValueError("两个批次必须使用同一快照及相同的源文件")
    shared = roles.keys() & review.keys()
    for key in shared:
        if roles[key] != review[key]:
            raise ValueError(f"跨领域实体身份或修订冲突 {key}")

    entities = {**roles, **review}
    dependencies = defaultdict(set)
    versions = {}
    missing = {}
    for page in first + second:
        key = (page["file"], page["title"])
        if versions.setdefault(key, page["version"]) != page["version"]:
            raise ValueError(f"来源修订不一致 {key}")
        dependencies[key].update(page["owners"])
        if page["version"] is None:
            missing[page["title"]] = page["owners"]
    recommended = defaultdict(set)
    usage = defaultdict(set)
    costs = defaultdict(Counter)
    for folder in (characters, psychubes):
        for edge in read_rows(folder / "relations/links.jsonl"):
            owner, target = edge["subject"], edge["object"]
            if owner not in entities or target not in entities:
                raise ValueError(f"悬空引用 {owner} → {target}")
            if edge["predicate"] == "recommends":
                if target not in review or review[target]["kind"] != "psychube":
                    raise ValueError(f"推荐对象未在心相索引中确认 {target}")
                recommended[target].add(owner)
            elif edge["predicate"] == "consumes":
                usage[target].add(owner)
                if edge["section"] == "psychube-ascension":
                    costs[owner][target] += edge["quantity"]
            else:
                continue
            if owner not in dependencies["data_pages.jsonl", entities[target]["source"]]:
                raise ValueError(f"关联缺少直接来源 {owner} → {target}")

    def names(keys):
        return "、".join(entities[k]["name"] for k in sorted(keys)) or "—"

    lines = ["# 角色、心相与材料交叉核对", "",
             f"快照 `{left['source_snapshot']}`。共核对 {len(shared)} 个跨领域共用编号。"
             "推荐取自角色页，未列出推荐角色的心相仍可能适用。升维合计不含强化与增幅。", "",
             "## 心相反查", "", "| 心相 | 推荐此心相的角色 | 完成全部升维的消耗 |", "| --- | --- | --- |"]
    for key, row in sorted(review.items()):
        if row["kind"] == "psychube":
            if not costs[key]:
                raise ValueError(f"心相缺少升维记录 {key}")
            total = "、".join(f"{entities[k]['name']} ×{v:,}" for k, v in costs[key].items())
            lines.append(f"| {row['name']} | {names(recommended.get(key, []))} | {total} |")
    lines.extend(["", "## 物品的使用范围", "", "分栏按使用者编号去重，完整清单见[核对数据](verification.json)。", "",
                  "| 物品 | 正式角色 | 参考角色 | 心相 |", "| --- | ---: | ---: | ---: |"])
    for key, owners in sorted(usage.items()):
        counts = Counter(entities[k].get("scope", entities[k]["kind"]) for k in owners)
        lines.append(f"| {entities[key]['name']} | {counts['official']} | {counts['reference']} | {counts['psychube']} |")
    lines.extend(["", "## 缺失的来源页", "", "| 来源 | 涉及档案 |", "| --- | --- |"])
    for title, owners in sorted(missing.items()):
        lines.append(f"| `{title}` | {names(owners)} |")
    report = {
        "source_snapshot": left["source_snapshot"], "builds": [left["build"], right["build"]],
        "shared": sorted(shared), "entities": entities,
        "recommended_by": {k: sorted(v) for k, v in recommended.items()},
        "consumed_by": {k: sorted(v) for k, v in usage.items()}, "missing": missing,
    }
    return report, "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--characters", type=Path, required=True)
    parser.add_argument("--psychubes", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if any(out.is_relative_to(root.resolve()) for root in (args.characters, args.psychubes)):
        parser.error("请将核对结果放在两个输入批次之外")
    require_empty(out)
    report, markdown = audit(args.characters, args.psychubes)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "verification.json", report)
    (out / "README.md").write_text(markdown, encoding="utf8", newline="\n")
    print(f"已核对 {len(report['shared'])} 个共用编号，详见 {out}")


if __name__ == "__main__":
    main()
