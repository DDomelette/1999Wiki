"""Build and check a complete, indexed set of Huiji dossiers in an empty directory."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from scripts.audit_huiji_character_documents import audit, render_report
from scripts.build_huiji_character_document import (
    CHAR_MAP, DOCUMENT_SCHEMA, EXTRA_MODULE, MANIFEST, Snapshot, fields, render_markdown,
)
from src.corpus.dossier_media import export_bindings
from src.corpus.character_reuse import CharacterReuse
from src.corpus.core.manifest import digest, provenance, publish_manifest, read_baseline, require_empty, write_json
from src.corpus.core.registry import Registry
from src.corpus.core.source import references, resolve_path
from src.corpus.parsers.versions import VERSION, membership, parse_versions
from src.corpus.relations import add_character, export_registry
from src.corpus.times import character_time, export_times
from src.huiji_rag.source import resolve_raw_snapshot


SCRIPTS = ("scripts/build_huiji_character_document.py", "scripts/audit_huiji_character_documents.py",
           "scripts/build_huiji_character_corpus.py",
           "src/corpus/dossier_media.py", "src/corpus/dossier_markdown.py", "src/corpus/parsers/effects.py",
           "src/corpus/character_reuse.py", "scripts/index_huiji_media.py",
           "src/huiji_rag/normalizer.py")
INPUTS = ("data_pages.jsonl", "wikitext.jsonl", MANIFEST, "integrity_report.json", "incremental_report.json")


def check_reference(character, ref):
    title, path = ref["source"], ref["path"]
    source = character.src.sources[title]
    filename = source["file"]
    if filename == MANIFEST:
        if path != "$.sha1" or not re.fullmatch(r"[0-9a-f]{40}", source["sha1"]):
            raise ValueError("媒体哈希缺失")
        return "media_refs"
    content = character.src.cache[filename, title]
    if filename == "data_pages.jsonl":
        resolve_path(content, path)
        return "data_refs"
    if title == character.name and path.startswith("参数."):
        character.params[path.split(".")[1]]
        return "wiki_parameters"
    if title == EXTRA_MODULE:
        name, key = re.findall(r'\["(.*?)"\]', path)
        if name != character.name or key not in character.wiki_extra:
            raise ValueError(path)
        return "wiki_extra"
    if title == VERSION and (path != character.name or not membership(parse_versions(content), "character", path)["value"]):
        raise ValueError(path)
    return "wiki_sources"


def validate(character, doc, md, nodes, summary):
    role, identity = character.role, doc["character"]
    counts = Counter()
    if (summary["mechanism_gaps"] or re.search(r"\{\{|\}\}|\[\[|\]\]|\ufffd|\x00", md)
            or identity["id"] != summary["id"] or identity["name"] != summary["name"]):
        raise ValueError(f"{character.name} 机制、身份或正文检查失败 {summary['mechanism_gaps']}")
    for key in ("character", "sections", "voice_records", "pending_skill_definitions"):
        for ref in references(doc[key]):
            try:
                counts[check_reference(character, ref)] += 1
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise ValueError(f"{character.name} 来源路径无效 {ref}") from exc
    if identity["is_online"] != (summary["scope"] == "official"):
        raise ValueError(f"{character.name} 实装状态与导出范围不符")
    if identity["original_character_id"] != (role.get("oriHeroId") or None):
        raise ValueError(f"{character.name} 原始角色关系不符")
    if not all(identity[key] is not None for key in ("rarity", "afflatus_id", "damage_type_id", "character_type_id")):
        raise ValueError(f"{character.name} 基础属性缺失")
    records = doc["voice_records"]
    if [x["raw"] for x in records] != (role.get("character_voice") or []):
        raise ValueError(f"{character.name} 语音原始记录不一致")
    counts["voice_records"] = len(records)
    expected_voices = [i for i, r in enumerate(records) if re.sub(r"#[0-9.]+\|?", "", r["raw"].get("content") or "")]
    displayed = []
    variants = {}
    for node in nodes:
        kind, data = node.get("kind"), node.get("data", {})
        if kind == "voice":
            counts["voice_entries"] += 1
            displayed.extend(data["record_indices"])
            if not data["transcripts"].get("简中"):
                raise ValueError(f"{character.name} 简中语音为空 {node['title']}")
        elif "step_id" in data:
            step = resolve_path(role, node["source_refs"][0]["path"])
            if step.get("content") and not node["text"]:
                raise ValueError(f"{character.name} 荒原对白为空 {data['step_id']}")
        elif kind == "skill_variant":
            variants[data["skill_id"]] = node
            if "bindings" in data:
                counts["added_definitions"] += 1
                if data["resolution_status"] == "unverified":
                    counts["unverified_definitions"] += 1
        elif kind == "status_reference":
            counts["ambiguous_status_refs"] += 1
    if re.search(r"huiji(?:wiki|static)\.", md, re.I):
        raise ValueError(f"{character.name} 正文中包含灰机外链")
    if sorted(displayed) != expected_voices:
        raise ValueError(f"{character.name} 语音合并丢失关联")
    for kind in ("euphoria_effect", "reshape_effect"):
        links = [p for n in nodes if n.get("kind") == kind for p in n["data"]["skill_replacements"]]
        targets = {p["to_skill_id"] for p in links}
        counts[kind + "_links"] += len(links)
        for skill_id in targets:
            node = variants[skill_id]
            effect = node["entries"][0]
            if not effect["text"] or effect["data"]["effect_id"] != node["data"]["effect_id"]:
                raise ValueError(f"{character.name} 替换目标效果缺失 {skill_id}")
    covered = variants.keys() | {p["skill_id"] for p in doc["pending_skill_definitions"]}
    for code in fields(role.get("activeSkill")):
        for token in re.split("[#,]", code.partition("#")[2]):
            if token.isdecimal() and int(token) and int(token) not in covered:
                raise ValueError(f"{character.name} 基础技能引用遗漏 {token}")
    counts["field_refs"] = sum(len(n["source_refs"]) for n in nodes)
    counts["online"] = int(identity["is_online"])
    counts["documents"] = 1
    return counts


def inventory(snapshot, inputs):
    records = {}
    for (filename, title), info in snapshot.offsets.items():
        if filename != "data_pages.jsonl" or not re.fullmatch(r"Data:Char/\d+.json", title):
            continue
        row = snapshot.record(title)
        records[title] = {"line": info["line"], "revision": info["revision"], "sha256": info["digest"],
                          **{key: row.get(key) for key in ("id", "name", "isOnline")}}
    roster = snapshot.record(CHAR_MAP)["id"]
    expected = {f"Data:Char/{i}.json" for i in roster}
    return {"snapshot": snapshot.root.name, "inputs": inputs, "roster": roster, "records": records,
            "outside_roster": [{"source": t, **r} for t, r in records.items() if t not in expected]}


def build(root, out, build_name, build_date, *, media_locations=None, selected_ids=None,
          compare_to=None, incremental_from=None):
    require_empty(out)
    if selected_ids is not None:
        selected_ids = sorted(set(selected_ids))
    if compare_to and incremental_from:
        raise ValueError("增量构建会自动与基准批次对比，请只指定一份基准")
    previous = incremental_from or compare_to
    baseline = read_baseline(previous, "characters", selected_ids) if previous else None
    registry = Registry()
    times = []
    batches = {
        scope: {"counts": Counter(), "documents": [], "pending_by_character": [], "no_release_date": [],
                "targets": {"euphoria_effect": set(), "reshape_effect": set()}}
        for scope in ("official", "reference")
    }
    inputs = {name: digest(root / name) for name in INPUTS if (root / name).is_file()}
    generator = provenance(SCRIPTS, "Data:Char/map.json + isOnline=1, offline references separate, "
                                    "skip placeholders and reused records")
    if media_locations:
        inputs["media_locations"] = digest(media_locations)
    reuse = CharacterReuse(incremental_from, baseline, inputs, generator) if incremental_from else None
    snapshot = Snapshot(root, name=None, media_locations=media_locations)

    def save(character, doc, md, nodes, summary):
        scope = summary["scope"]
        batch = batches[scope]
        counts, documents, targets = batch["counts"], batch["documents"], batch["targets"]
        checked = validate(character, doc, md, nodes, summary)
        add_character(registry, doc, character.src, snapshot)
        counts.update(checked)
        for n in nodes:
            if n.get("kind") in targets:
                targets[n["kind"]].update(p["to_skill_id"] for p in n["data"]["skill_replacements"])
        identity = doc["character"]
        times.append(character_time(character, identity, scope))
        if not identity["release_date"]:
            batch["no_release_date"].append(character.id)
        stem = f"{character.id}-{character.name}"
        if "/" in stem or "\\" in stem:
            raise ValueError(f"角色档案名包含路径分隔符 {stem}")
        if scope == "reference":
            entity = f"reference/characters/{stem}.json"
            markdown = f"reference/characters/{stem}.md"
        else:
            entity = f"entities/characters/{stem}.json"
            markdown = f"documents/characters/{stem}.md"
        for folder in {(out / entity).parent, (out / markdown).parent}:
            folder.mkdir(parents=True, exist_ok=True)
        write_json(out / entity, doc)
        (out / markdown).write_text(md, encoding="utf-8", newline="\n")
        decoded = json.loads((out / entity).read_text(encoding="utf-8"))
        if decoded != doc or render_markdown(decoded) != (out / markdown).read_text(encoding="utf-8"):
            raise ValueError(f"{stem} 写入后复核失败")
        media, other, files = Counter(), summary["other_issues"], []
        for issue in doc["unresolved"]:
            if issue["source"] == MANIFEST:
                kind = "audio" if issue["path"].lower().endswith(".mp3") else "image"
                media[kind] += 1
                if kind == "image":
                    files.append(issue["path"])
        counts.update(media)
        counts.update(other=len(other), with_media_issues=int(bool(media)), with_nonmedia_issues=int(bool(other)))
        if media or other:
            batch["pending_by_character"].append(
                {"id": character.id, "media": dict(media), "other": other, "files": files}
            )
        release = next((n["text"] for n in nodes if n["title"] == "实装日期"), None)
        if not release and identity["release_version"]:
            release = f"版本收录 {identity['release_version']}（原页未填实装日期）"
        documents.append({"id": character.id, "name": character.name, "is_online": identity["is_online"],
                          "markdown": markdown, "entity": entity, "release": release, "rarity": identity["rarity"],
                          "media_pending": sum(media.values()), "other_pending": len(other),
                          "data_revision": doc["sources"][character.title]["revision"],
                          "wiki_revision": doc["sources"][character.name]["revision"]})
        if len(documents) % 25 == 0:
            print(f"已校验 {len(documents)} 份档案", flush=True)

    report = audit(root, on_document=save, snapshot=snapshot, selected_ids=selected_ids, reuse=reuse)
    placeholders = [r["id"] for r in report["roles"] if r["status"] == "placeholder"]
    reused = [r["id"] for r in report["roles"] if r["status"] == "reused"]
    official, reference = batches["official"], batches["reference"]
    exported = [r["id"] for batch in batches.values() for r in batch["documents"]]
    accounted = sorted(exported + placeholders + reused)
    if (not exported or (selected_ids is None and not official["documents"])
            or accounted != sorted(r["id"] for r in report["roles"])
            or (selected_ids is not None and sorted(exported) != selected_ids)):
        raise ValueError("角色索引与导出、排除编号不符")
    for batch in batches.values():
        batch["counts"].setdefault("documents", 0)
        for key, ids in batch.pop("targets").items():
            batch["counts"][key + "_targets"] = len(ids)
        batch["documents"].sort(key=lambda row: row["id"])
    manifest = {"schema": "corpus-v2-character-build/v4", "build": build_name, "source_snapshot": root.name,
                **({"selected_ids": selected_ids} if selected_ids is not None else {}),
                "date": build_date, "scope": "characters", "document_schema": DOCUMENT_SCHEMA,
                "generator": generator, "inputs": inputs, "counts": official["counts"],
                "documents": official.pop("documents"), "reference_documents": reference.pop("documents"),
                "reference_counts": reference["counts"],
                "excluded": {"placeholder": placeholders, "reused": reused,
                             "outside_index": report["unmapped_data_pages"]}}
    verification = {"source_snapshot": root.name, "placeholder_ids": placeholders, "reused_ids": reused,
                    "unindexed_data_pages": report["unmapped_data_pages"],
                    "unmatched_markup": 0, "render_mismatch": 0, "mechanism_gaps": 0,
                    "invalid_data_paths": 0, **official, "reference": reference}
    (out / "audit").mkdir(parents=True, exist_ok=True)
    write_json(out / "audit/source-inventory.json", inventory(snapshot, inputs))
    write_json(out / "audit/verification.json", verification)
    write_json(out / "audit/character-mechanism-audit.json", report)
    (out / "audit/character-mechanism-audit.md").write_text(render_report(report), encoding="utf-8", newline="\n")
    manifest["media"] = {
        scope: export_bindings(out, manifest[key], snapshot.media_catalog, scope=scope)
        for scope, key in (("official", "documents"), ("reference", "reference_documents"))
    }
    manifest["registry"] = export_registry(registry, out)
    manifest["times"] = export_times(snapshot, out, times)
    if reuse is not None:
        manifest["incremental"] = reuse.export(out, exported)
        print("增量核对", manifest["incremental"])
    write_index(out, manifest, verification)
    publish_manifest(out, manifest, baseline=baseline)
    print("正式档案", dict(official["counts"]))
    print("未实装参考", dict(reference["counts"]))


def write_index(out, manifest, verification):
    c = manifest["counts"]
    media = manifest["media"]["official"]
    reference_rows = manifest["reference_documents"]
    header = f"灰机快照 `{manifest['source_snapshot']}` · `{manifest['build']}` · {manifest['date']}"
    title = "全量目录"
    if "selected_ids" in manifest:
        title = "指定编号 " + "、".join(map(str, manifest["selected_ids"]))
        header += " · 统计仅限本次所选角色"
    index = [f"# 角色档案 · {title}", "", header, "",
             f"正式档案 {c['documents']} 份，按原始编号排序。" +
             (f"另有 {len(reference_rows)} 份未实装参考档案，单独列在文末。" if reference_rows else ""), "",
             "[核对记录](audit/review.md) · [战斗标签与角色](audit/character-mechanism-audit.md) · [构建清单](manifest.json)", "",
             "[实体与物品反查](relations/README.md) · [日期与版本](audit/time.md) · [来源依赖](audit/dependencies.json)" +
             (" · [增量重建记录](audit/rebuild.json)" if "incremental" in manifest else ""), "",
             f"[正式档案媒体绑定]({media['file']}) · {media['references']:,} 处引用，"
             f"{media['distinct_media']:,} 个不同来源哈希，其中 {media['distinct_local']:,} 项在建表时已核验本地文件。"
             "图片和语音标签仅描述用途。查找文件时需要用独立的位置表重新核验。", "",
             "有替换记录的角色可查阅「技能版本补充」。待核对配置的启用条件尚未确认。"
             "JSON 保留全部语音和关联，正文合并相同标题与简中台词。", "",
             "| 编号 | 角色档案 | 星级 | 实装日期与版本 | 原始字段与来源 |", "| ---: | --- | ---: | --- | --- |"]
    names = {}
    for row in manifest["documents"]:
        names[row["id"]] = row["name"]
        index.append(f"| {row['id']} | [{row['name']}]({row['markdown']}) | {row['rarity']} 星 | "
                     f"{row['release'] or '原页未填'} | [JSON]({row['entity']}) |")
    if reference_rows:
        ref_media = manifest["media"]["reference"]
        index.extend(["", "## 未实装参考档案", "", "单独保留供查阅，不计入正式角色、配队或技能统计。"
                      f"[参考档案媒体绑定]({ref_media['file']})共 {ref_media['references']:,} 处引用。", ""])
        for row in reference_rows:
            index.append(f"- {row['id']} · [{row['name']}]({row['markdown']}) · [JSON]({row['entity']})")
    review = ["# 角色档案核对记录", "", header, "", "[返回全量目录](../README.md) · [逐人核对数据](verification.json)", "",
              f"本批 {c['documents']} 份正式档案和 {len(reference_rows)} 份未实装参考档案均已回读并核对来源。"
              f"跳过占位记录 {len(verification['placeholder_ids'])} 条、复用记录 {len(verification['reused_ids'])} 条，"
              "见[身份核对](character-mechanism-audit.md#身份核对)。"
              f"另有 {len(verification['unindexed_data_pages'])} 个数字编号页未进入角色索引，"
              "见[源数据清单](source-inventory.json)。", "",
              "以下统计仅包含正式档案。未实装参考档案的校验结果保存在 `verification.json` 的 `reference`。", "",
              f"- 逐项解析 {c['data_refs']:,} 处 JSON 数据路径，检查 Wiki 外层参数和角色补充字段。"
              "模块中的函数名保留为来源说明，未执行 Lua。",
              f"- 狂想和流变分别涉及 {c['euphoria_effect_targets']:,} 和 {c['reshape_effect_targets']} 个去重替换目标，"
              f"均有技能和效果。补充技能定义 {c['added_definitions']:,} 条，其中 {c['unverified_definitions']} 条尚未确认启用条件。",
              f"- {c['ambiguous_status_refs']} 处同名状态保留候选定义，未强行选取。",
              f"- 语音原始记录 {c['voice_records']:,} 条，正文展示 {c['voice_entries']:,} 条。"
              "空白简中记录仅保留在 JSON。",
              *(["- 原页未提供实装日期的角色有" + "、".join(names[i] for i in verification["no_release_date"]) + "。"]
                if verification["no_release_date"] else []), "",
              "## 来源待核对", ""]
    for row in verification["pending_by_character"]:
        for issue in row["other"]:
            review.append(f"- **{names[row['id']]}** · `{issue['source']}` · `{issue['path']}` · {issue['message']}")
    review += ["", "## 媒体绑定", "",
               f"[{media['references']:,} 处媒体引用](../{media['file']})按角色和用途分别记录。"
               "下表前四个数字列按来源 SHA-1 去重，末列按缺失的源文件名去重。"
               "旧目录中的对象键尚未验证可读性。", "",
               "| 类别 | 本地已核验 | 仅旧目录 | 仅来源哈希 | 校验冲突 | 未匹配源文件名 |",
               "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for kind, label in (("image", "图片"), ("audio", "语音")):
        counts = media["distinct_by_type"][kind]
        review.append(f"| {label} | {counts.get('local_verified', 0):,} | {counts.get('catalog_only', 0):,} | "
                      f"{counts.get('source_only', 0):,} | {counts.get('conflict', 0):,} | "
                      f"{counts.get('unmatched', 0):,} |")
    review += ["", "## 资源清单未匹配", "",
               f"涉及 {c['with_media_issues']} 份档案的 {c['audio']:,} 条音频和 {c['image']} 条图片，"
               "未联网检查远端可用性。", "", "| 角色 | 音频 | 图片 | 图片原引用 |", "| --- | ---: | ---: | --- |"]
    for row in verification["pending_by_character"]:
        if m := row["media"]:
            review.append(f"| {names[row['id']]} | {m.get('audio', 0)} | {m.get('image', 0)} | "
                          f"{'、'.join(row['files']) or '—'} |")
    for path, lines in (("README.md", index), ("audit/review.md", review)):
        (out / path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--build-name")
    parser.add_argument("--media-index", type=Path, help="独立媒体位置索引，省略时只绑定快照来源哈希")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    build(resolve_raw_snapshot(args.raw_root), args.output_dir, args.build_name or args.output_dir.name,
          args.date.isoformat(), media_locations=args.media_index)


if __name__ == "__main__":
    main()
