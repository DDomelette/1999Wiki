"""Audit the local Huiji roster, battle tags, and character document coverage."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_huiji_character_document import (
    BATTLE_TAGS, CHAR_MAP, MANIFEST, STATUS_TEMPLATE, CharacterDocument, Snapshot, character_scopes,
    fields, render_markdown,
)
from src.huiji_rag.source import resolve_raw_snapshot


def entries(rows):
    for row in rows:
        yield row
        yield from entries(row.get("entries", []))


def coverage_gaps(character, nodes, section_counts):
    titles = {node["title"] for node in nodes}
    required_titles = {
        "hero_upgrade_breaklevel": "升华神秘术",
        "character_rank_replace": "洞悉后神秘术",
        "powerMax": "灵光上限",
    }
    gaps = [
        title for key, title in required_titles.items()
        if character.role.get(key) and title not in titles
    ]
    for key, section in ((3123, "weapons"), (3124, "assassin-abilities")):
        if character.id == key and not section_counts.get(section):
            gaps.append(section)
    if device := character.role.get("fight_device"):
        groups = [n for n in nodes if n.get("kind") == "fight_device"]
        if len(groups) != 1 or groups[0]["data"].get("id") != device.get("id"):
            gaps.append("术具配置")
        else:
            cards = {item["entries"][0]["data"]["skill_id"]: item["data"].get("quantity")
                     for item in entries(groups) if item.get("kind") == "skill_group"}
            for field in ("powerSkill", "specialPowerSkill"):
                for code in fields(device.get(field)):
                    identifier, quantity = map(int, fields(code, "#"))
                    if cards.get(identifier) != quantity:
                        gaps.append(f"术具配置 {field} 的卡牌 {identifier} 或张数不符")
    if character.skill_sets and not {"SET A", "SET B"}.issubset(titles):
        gaps.append("SET A / SET B")
    emitted = {node["data"]["skill_id"] for node in nodes if node.get("kind") == "skill_variant"}
    expected = set(map(int, character.role.get("skill", {})))
    for key, field in (("character_destiny_facets", "exchangeSkills"), ("destiny_facets_ex_level", "exchangeSkill")):
        for levels in (character.role.get(key) or {}).values():
            for row in levels:
                for code in fields(row.get(field)):
                    expected.add(int(code.split("#")[-1]))
    if missing := expected - emitted:
        gaps.append(f"内嵌或替换目标技能缺失 {sorted(missing)}")
    for key, value in character.params.items():
        if re.fullmatch(r"(?:extraCard|euphoriaCard)\w*", key) and value:
            ids = {int(part) for part in re.split(r"[/#,]", value) if part.strip().isdecimal()}
            if missing := ids - emitted:
                gaps.append(f"{key} 缺少神秘术 {sorted(missing)}")
    for node in nodes:
        if node.get("kind") == "skill_variant" and (missing := set(node["data"].get("choice_ids", [])) - emitted):
            gaps.append(f"神秘术 {node['data']['skill_id']} 缺少可选神秘术 {sorted(missing)}")
    return list(dict.fromkeys(gaps))


def audit(root, *, on_document=None, snapshot=None, selected_ids=None, reuse=None):
    snapshot = snapshot or Snapshot(root, name=None)
    mapping = snapshot.record(CHAR_MAP)["id"]
    scopes = character_scopes(snapshot)
    # Identity matching needs the whole roster even when only one document is requested.
    selected = mapping
    if selected_ids is not None:
        requested = set(selected_ids)
        if not requested:
            raise ValueError("请至少指定一个角色编号")
        for identifier in sorted(requested):
            if identifier not in scopes:
                raise ValueError(f"角色索引缺少编号 {identifier}")
            if scopes[identifier]["scope"] in {"placeholder", "reused"}:
                raise ValueError(f"角色 {identifier} 是占位或复用记录，不能单独生成档案")
        selected = {key: name for key, name in mapping.items() if int(key) in requested}
    snapshot.index_characters(selected.values())
    source_tags = snapshot.record(BATTLE_TAGS)
    tag_catalog = {tag["id"]: {**tag, "characters": []} for tag in source_tags.values()}
    data_titles = {
        title for filename, title in snapshot.offsets
        if filename == "data_pages.jsonl" and re.fullmatch(r"Data:Char/[0-9]+\.json", title)
    }
    shared_sources = {title: snapshot.sources[title] for title in (CHAR_MAP, BATTLE_TAGS)}
    results = []
    for identifier, name in selected.items():
        title = f"Data:Char/{identifier}.json"
        decision = scopes[int(identifier)]
        scope = decision["scope"]
        actor = snapshot.for_character()
        record = actor.record(title)
        summary = {
            "id": int(identifier), "name": name, "source": actor.sources[title],
            "is_online": record["isOnline"], **decision,
        }
        if scope in {"placeholder", "reused"}:
            results.append({**summary, "status": scope})
            continue
        tag_ids = list(dict.fromkeys(fields(record.get("battleTag"), "#")))
        feature_fields = (
            "hero_upgrade_breaklevel", "character_rank_replace", "fight_device", "powerMax",
            "character_destiny", "destiny_facets_ex_level",
        )
        summary["battle_tag_ids"] = tag_ids
        summary["structure"] = [field for field in feature_fields if record.get(field)]
        try:
            character = CharacterDocument(actor, name)
            summary["card_parameters"] = [
                key for key, value in character.params.items()
                if value and re.fullmatch(r"(?:extraCard|euphoriaCard)\w*", key)
            ]
            document = reuse(character, scope) if reuse is not None else None
            if document is None:
                document = character.build()
            markdown = render_markdown(document)
            nodes = [node for section in document["sections"] for node in entries(section["entries"])]
            issues = document["unresolved"]
            section_counts = {section["key"]: sum(1 for _ in entries(section["entries"]))
                              for section in document["sections"]}
            referenced = sorted({
                match[1] for effect in (character.role.get("skill_effect") or {}).values()
                for match in STATUS_TEMPLATE.finditer(str(effect.get("desc") or ""))
            })
            summary.update(
                status="generated" if scope == "official" else "reference",
                section_counts=section_counts,
                skill_variant_count=sum(node.get("kind") == "skill_variant" for node in nodes),
                adaptive_skill_groups=sum(node["title"] == "可选神秘术" for node in nodes),
                markdown_chars=len(markdown),
                status_names_in_embedded_effects=referenced,
                media_issues=sum(issue["source"] == MANIFEST for issue in issues),
                other_issues=[issue for issue in issues if issue["source"] != MANIFEST],
                mechanism_gaps=coverage_gaps(character, nodes, section_counts),
            )
            if on_document:
                on_document(character, document, markdown, nodes, summary)
            if scope == "official":
                for tag in tag_ids:
                    if tag in tag_catalog:
                        tag_catalog[tag]["characters"].append(name)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, StopIteration) as error:
            if on_document:
                raise
            summary.update(status="failed", error=f"{type(error).__name__}: {error}")
        results.append(summary)
    return {
        "snapshot": root.name,
        **({"selected_ids": sorted(requested)} if selected_ids is not None else {}),
        "source_index": shared_sources,
        "numeric_data_pages": len(data_titles),
        "unmapped_data_pages": sorted(data_titles - {f"Data:Char/{key}.json" for key in mapping}),
        "battle_tag_catalog": list(tag_catalog.values()),
        "roles": results,
    }


def render_report(report):
    roles = report["roles"]
    tags = report["battle_tag_catalog"]
    names = {tag["tagName"] for tag in tags if tag["characters"]}
    mechanics = [tag for tag in tags if tag["typeid"] == "3"]
    generated = [role for role in roles if role["status"] == "generated"]
    outcomes = Counter(role["status"] for role in roles)
    subset = "selected_ids" in report
    scope = "本次选取" if subset else "灰机角色索引含"
    lines = [
        "# 指定角色机制与生成检查" if subset else "# 灰机全量角色机制与生成检查", "",
        f"快照 `{report['snapshot']}`。共 {report['numeric_data_pages']} 个数字编号 Data 页，"
        f"{scope} {len(roles)} 条记录。正式档案 {outcomes['generated']} 份，"
        f"未实装参考档案 {outcomes['reference']} 份，复用记录 {outcomes['reused']} 条，"
        f"占位 {outcomes['placeholder']} 条，失败 {outcomes['failed']} 条。", "",
        "战斗标签、机制和文档统计仅包含正式档案。", "",
        f"角色实际使用了 {len(names)} 个去重后的战斗标签名称。"
        f"下表列出标签表中 `typeid = 3` 的 {len(mechanics)} 个标签，"
        f"其中 {sum(bool(tag['characters']) for tag in mechanics)} 个在{'所选角色' if subset else '角色索引'}中已使用。"
        "同一角色可以同时拥有多个标签。JSON 包含全部标签以及逐角色结果。", "",
        "| 标签 | 角色数 | 角色 |", "| --- | ---: | --- |",
    ]
    for tag in mechanics:
        characters = tag["characters"]
        lines.append(f"| {tag['tagName']} | {len(characters)} | {'、'.join(characters) or '—'} |")
    lines.extend(["", "## 影响文档结构的源字段", "",
                  "| 数据结构 | 角色数 |", "| --- | ---: |"])
    structures = Counter(field for role in generated for field in role.get("structure", []))
    for field, number in sorted(structures.items()):
        lines.append(f"| `{field}` | {number} |")
    lines.extend([
        f"| 普通页声明额外卡牌 | {sum('extraCard' in role.get('card_parameters', []) for role in generated)} |",
        f"| 普通页声明狂想额外卡牌 | {sum(any(key.startswith('euphoriaCard') for key in role.get('card_parameters', [])) for role in generated)} |",
        f"| 生成可选神秘术 | {sum(bool(role.get('adaptive_skill_groups')) for role in generated)} |",
    ])
    lines.extend([
        "", "## 生成结果", "",
        f"Markdown 长度介于 {min(role['markdown_chars'] for role in generated):,} 与 "
        f"{max(role['markdown_chars'] for role in generated):,} 字符之间。" if generated else "本次未生成正式角色档案。",
        "字符数包含媒体链接与来源记录。各栏目条目数和神秘术记录数见 JSON。", "",
        f"有 {sum(bool(role['media_issues']) for role in generated)} 份文档含媒体待核对项，"
        f"{sum(bool(role['other_issues']) for role in generated)} 份含其他待核对项。", "",
    ])
    lines.extend(["## 身份核对", "", "同名或共用模型只作为核对线索。匹配字段不建立别名或形态关系。", ""])
    for role in roles:
        if role["status"] == "failed":
            lines.append(f"- {role['name']}（{role['id']}）生成失败，{role['error']}")
        if role["status"] == "placeholder":
            lines.append(f"- `{role['name']}`（{role['id']}）未实装且无正式名称，归为占位。")
        if role["status"] == "reference":
            lines.append(f"- {role['name']}（{role['id']}）未实装，保留独立参考档案。")
        if role["status"] == "reused":
            lines.append(f"- {role['name']}（{role['id']}）未实装，缺少 SP 关联、独立档案和语音，复用下列配置，仅留审计。")
        for match in role["matches"]:
            indent = "" if role["status"] == "generated" else "  "
            lines.append(f"{indent}- {role['name']}（{role['id']}）与{match['name']}（{match['id']}）"
                         f"相同的字段有 {'、'.join(match['fields'])}。")
        if role.get("mechanism_gaps"):
            lines.append(f"- {role['name']}的机制核对项包括{'、'.join(role['mechanism_gaps'])}。")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = audit(resolve_raw_snapshot(args.raw_root))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    target = args.output_dir / "character-mechanism-audit"
    target.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    target.with_suffix(".md").write_text(render_report(report), encoding="utf-8")
    print(Counter(role["status"] for role in report["roles"]))
    print(target.with_suffix(".md").resolve())
    return int(any(role["status"] == "failed" or role.get("mechanism_gaps") for role in report["roles"]))


if __name__ == "__main__":
    raise SystemExit(main())
