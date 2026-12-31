"""Offline candidate inventory. Separate snapshot identity, observed pages and actual uses."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from .core.batches import load_registry
from .core.manifest import digest, provenance, publish_manifest, require_empty, write_json
from .core.registry import DATA, WIKI, entity_id, version
from .core.snapshot import MANIFEST, Snapshot, file_title
from .har_previews import HarPreviews
from .media_index import read_rows
from .parsers.material import item_record
from .parsers.material_catalog import (ITEM_INFOBOX, ITEM_LIST, ITEM_MAP, PSYCH_CATEGORIES,
                                       capture_index, item_key, item_rules, portrait_rule)
from .parsers.psychube import PSYCH_MAP, WIKI_PAGES, review_ascension


SCRIPTS = ("src/corpus/material_review.py", "src/corpus/core/batches.py",
           "src/corpus/parsers/material_catalog.py", "src/corpus/har_previews.py")
USAGES = {"insight-materials": "洞悉", "resonance-materials": "共鸣", "patterns": "调频",
          "euphoria": "狂想", "portraits": "塑造", "stats": "满级升级",
          "psychube-ascension": "心相升维", "refine_material": "增幅适用"}
SCOPES = {"official": "正式角色", "reference": "参考角色", "psychube": "心相"}


def _relations(snapshot, inputs, characters, psychubes, psych_ids):
    """Keep counts and evidence positions. Do not compute costs from reverse references."""
    entities = defaultdict(dict)
    usages = defaultdict(list)
    builds = {}
    media = {}
    for scope, folder in (("characters", characters), ("psychube", psychubes)):
        manifest, records, _ = load_registry(folder, scope)
        if manifest["source_snapshot"] != snapshot or any(
                manifest["inputs"].get(f) != inputs[f] for f in (DATA, WIKI, MANIFEST)):
            raise ValueError(f"{scope} 批次与原始快照不一致")
        if scope == "psychube" and sorted(manifest.get("selected_ids", [])) != sorted(psych_ids):
            raise ValueError("心相批次未覆盖快照中的全部心相")
        builds[scope] = {"build": manifest["build"], "manifest": digest(folder / "manifest.json")}
        media[scope] = manifest["inputs"].get("media_locations")
        for key, record in records.items():
            if key.startswith(("character:", "psych:")) and record["kind"] in ("character", "psychube"):
                if any(previous != record for previous in entities[key].values()):
                    raise ValueError(f"跨领域引用主体的名称或修订不一致 {key}")
            entities[key][scope] = record
        counts = Counter()
        for line, edge in enumerate(read_rows(folder / "relations/links.jsonl"), 1):
            owner, key, predicate = edge["subject"], edge["object"], edge["predicate"]
            counts[predicate] += 1
            if owner not in records or key not in records:
                raise ValueError(f"悬空引用 {owner} → {key}")
            if predicate not in ("consumes", "refine_material"):
                continue
            if not re.fullmatch(r"item:\d+/\d+|psych:\d+", key):
                raise ValueError(f"无法识别材料编号 {key}")
            group = records[owner].get("scope", records[owner]["kind"])
            if (group not in SCOPES or edge.get("scope", group) != group
                    or (scope == "psychube") != (group == "psychube")):
                raise ValueError(f"引用范围不一致 {owner}")
            if predicate == "refine_material" and (group != "psychube" or not key.startswith("psych:")):
                raise ValueError(f"增幅材料引用不一致 {owner} → {key}")
            section = edge["section"] if predicate == "consumes" else predicate
            usages[key].append((owner, group, section, line))
        if counts != manifest["registry"]["links"]:
            raise ValueError(f"{scope} 关系数量与清单不符")
    if media["characters"] != media["psychube"]:
        raise ValueError("两个批次的媒体位置表不一致")
    return builds, entities, usages


def _summary(uses):
    result = []
    for group, section in sorted({(g, s) for _, g, s, _ in uses}):
        entries = [(owner, line) for owner, g, s, line in uses if (g, s) == (group, section)]
        result.append({"scope": group, "section": section, "label": USAGES.get(section, section),
                       "predicate": "refine_material" if section == "refine_material" else "consumes",
                       "subjects": sorted({owner for owner, _ in entries}),
                       "build": "psychube" if group == "psychube" else "characters",
                       "link_lines": [line for _, line in entries]})
    return result


def _image(src, site, filename, captures):
    result = {"filename": filename, "status": "missing"}
    resource = src.resource(site, filename, "image") if filename else None
    if not resource:
        return result
    record = src.sources[resource["source_ref"]["source"]]
    record = {**record, "size": int(record["size"]) if record["size"] is not None else None}
    result.update(status="source_only", media_id="media:sha1:" + record["sha1"], manifest_line=record["line"])
    for i, capture in enumerate(captures):
        match = capture.match(record)
        if match:
            _, evidence = match
            result.update(status=evidence["kind"], evidence={"input": i, **evidence})
            if evidence["kind"] == "original":
                break
    return result


def _dependencies(items, included):
    """Index direct dependencies without treating a box or recipe as a consumption event."""
    pending = defaultdict(list)
    for key in sorted(included):
        data = items.get(key) or {}
        for i, code in enumerate(filter(None, data.get("boxOpen", "").split("|"))):
            pending[item_key(code.replace("#", "/"))].append({"owner": key, "field": "boxOpen", "index": i})
        for i, formula in enumerate(data.get("formula") or []):
            for field in ("costMaterial", "costScore"):
                for part in filter(None, formula.get(field, "").split("|")):
                    code = part.rsplit("#", 1)[0]
                    target = item_key(code.replace("#", "/"))
                    pending[target].append({"owner": key, "field": f"formula[{i}].{field}"})
    return [{"entity_id": key, "name": (items.get(key) or {}).get("name"), "references": refs}
            for key, refs in sorted(pending.items()) if key not in included]


def _page_info(row):
    if not row:
        return None
    page = row["page"]
    return {"name": row["name"], "category": row["category"], "template": page["template"],
            "id": page["id"], "file": page["file"], "entry": page["entry"], "icon": row["icon"],
            "snapshot_revision": row.get("snapshot_revision")}


def _source(src, title):
    return {k: v for k, v in src.sources[title].items() if k != "url"}


def _review_row(src, key, data, kind, category, origins, page, registry, uses, rules, captures):
    is_item = key.startswith("item:")
    code = key.split(":", 1)[1]
    title = f"Data:Item/{code}.json" if is_item else f"Data:Psych/{code}.json"
    name = (data or {}).get("name") or (page or {}).get("name") or key
    row = {"entity_id": key, "kind": kind, "category": category, "name": name, "origins": sorted(origins),
           "capture": _page_info(page), "usage": _summary(uses), "usage_count": len(uses),
           "data_page": title, "conflicts": [], "status": "candidate"}
    issues = row["conflicts"]
    if not data:
        row["registered_sources"] = registry.get(key, {})
        if (DATA, title) in src.offsets:
            issues.append("数据页编号或内容异常")
        row["status"] = "conflict" if issues else "missing_snapshot"
        return row
    row["data_source"] = _source(src, title)
    row["source_type"] = int(code.split("/")[0]) if is_item else None
    row["subtype"] = data.get("subType")
    if not is_item:
        row["flags"] = {k: data[k] for k in ("isExpEquip", "isSpRefine")}
    if not data.get("name") or not category:
        issues.append("材料名称或分类待核实")
    if any(section == "refine_material" and kind != "amplification_material"
           for _, _, section, _ in uses):
        issues.append("增幅引用的目标未标记为增幅材料")
    if not is_item and kind not in PSYCH_CATEGORIES:
        issues.append("心相索引未将该编号列为材料")
    expected = {"name": name, "kind": kind, "source": title, **version(src.sources[title])}
    for domain, registered in registry.get(key, {}).items():
        if any(registered.get(k) != v for k, v in expected.items()):
            issues.append(f"{domain} 实体名称、类型或来源修订不一致")
            row.setdefault("conflicting_records", {})[domain] = registered
    template = "物品数据" if is_item else "心相数据"
    text = src.record(name, wiki=True, report_missing=False)
    row["wiki_source"] = _source(src, name) if text else None
    if text and not re.match(r"\{\{\s*" + template + r"\s*(?:\||\}\})", text):
        issues.append("快照模板不一致")
    prefix = ("CurrencyItem-" if code.startswith("2/") else "Item-") if is_item else "Equipment_suit-"
    filename = f"{prefix}{data['icon']}.png" if data.get("icon") else None
    if page:
        if (page["name"], page["template"], page["category"]) != (name, template, category):
            issues.append("页面名称、模板或分类不一致")
        if file_title(page["icon"]) != file_title(filename or ""):
            issues.append("页面主图标识不一致")
        if page.get("snapshot_revision") != (row["wiki_source"] or {}).get("revision"):
            issues.append("页面清单与快照修订不一致")
    row["image"] = _image(src, expected["site"], filename, captures)
    subtype, modulus = rules
    if is_item and data.get("subType") == subtype:
        owner = entity_id("character", int(code.split("/")[1]) % modulus)
        role = registry.get(owner, {}).get("characters")
        row["related_character"] = {"entity_id": owner, "name": (role or {}).get("name"),
                                    "scope": (role or {}).get("scope")}
        if not role or {actor for actor, _, section, _ in uses if section == "portraits"} != {owner}:
            issues.append("造像的相关角色与塑造消耗不一致")
    if issues:
        row["status"] = "conflict"
    return row

def inventory(src, plan, characters, psychubes, inputs, captures):
    if plan["snapshot"] != src.root.name:
        raise ValueError("页面清单与原始快照不一致")
    pages = capture_index(plan)
    index = src.record(ITEM_MAP) or {}
    codes = index.get("list", [])
    if not codes or not isinstance(index.get("id"), dict) or len(codes) != len(set(codes)):
        raise ValueError("物品索引缺失或编号重复")
    items = {item_key(code): item_record(src, code) for code in codes}
    titles = {record["name"] for record in items.values() if record and record.get("name")}
    for identifier in (src.record(PSYCH_MAP) or {}).get("list", []):
        data = src.record(f"Data:Psych/{identifier}.json")
        if data and data.get("name"):
            titles.add(data["name"])
    src.index(WIKI, titles | WIKI_PAGES | {ITEM_LIST, ITEM_INFOBOX, "物品列表"} |
              {p["name"] for p in pages.values()})
    for title in ("物品列表", ITEM_LIST, ITEM_INFOBOX):
        if not src.record(title, wiki=True):
            raise ValueError(f"快照缺少 {title}")
    categories, excluded = item_rules(src.record(ITEM_LIST, wiki=True))
    rules = portrait_rule(src.record(ITEM_INFOBOX, wiki=True))
    psych = review_ascension(src)
    for title, revision in plan["modules"].items():
        if src.sources.get(title, {}).get("revision") != revision:
            raise ValueError(f"页面清单模块修订不一致 {title}")
    kinds = {entity_id("psych", r["id"]): r["kind"] for r in psych["records"]}
    ids = [r["id"] for r in psych["records"] if r["kind"] == "psychube"]
    builds, entities, usages = _relations(src.root.name, inputs, characters, psychubes, ids)
    origins = defaultdict(set)
    for key, item in items.items():
        if not item:
            origins[key].add("unresolved_index")
        elif key.startswith("item:1/") and item.get("subType") in categories and item["id"] not in excluded:
            origins[key].add("item_list")
    for key, kind in kinds.items():
        if kind in PSYCH_CATEGORIES:
            origins[key].add("psych_list")
    for key, uses in usages.items():
        origins[key].update("psychube" if group == "psychube" else "character" for _, group, _, _ in uses)
    for key in pages:
        origins[key].add("capture")
    rows = []
    for key in sorted(origins):
        code = key.split(":", 1)[1]
        if key.startswith("item:"):
            if key not in items:
                items[key] = item_record(src, code, report_missing=False)
            data = items[key]
            kind = "item"
            category = "货币" if code.startswith("2/") else categories.get((data or {}).get("subType"))
        else:
            data = src.record(f"Data:Psych/{code}.json", report_missing=False)
            kind = kinds.get(key)
            category = PSYCH_CATEGORIES.get(kind)
        row = _review_row(src, key, data, kind, category, origins[key], pages.get(key),
                          entities, usages.get(key, []), rules, captures)
        if data and kind == "item":
            if code not in codes or code in excluded or index["id"].get(code) != data["name"]:
                row["conflicts"].append("物品未在列表中收录或名称不一致")
                row["status"] = "conflict"
        rows.append(row)
    candidates = [r for r in rows if r["status"] == "candidate"]
    dependencies = _dependencies(items, {r["entity_id"] for r in candidates})
    counts = {
        "captured": len(pages), "candidates": len(candidates), "referenced": len(usages),
        "item_index": len(codes), "psych_index": len(kinds),
        "usage_by_scope": Counter(g for uses in usages.values() for _, g, _, _ in uses),
        "usage_by_section": Counter(s for uses in usages.values() for _, _, s, _ in uses),
        "captured_candidates": sum(bool(r["capture"]) for r in candidates),
        "categories": Counter(r["category"] for r in candidates),
        "images": Counter(r["image"]["status"] for r in candidates),
        "portraits": sum("related_character" in r for r in candidates),
        "external_dependencies": len(dependencies),
    }
    differences = {
        "missing_snapshot": [r["entity_id"] for r in rows if r["status"] == "missing_snapshot"],
        "conflicts": [r["entity_id"] for r in rows if r["conflicts"]],
        "missing_capture": [r["entity_id"] for r in candidates if not r["capture"]],
        "missing_wiki": [r["entity_id"] for r in candidates if not r["wiki_source"]],
        "without_usage": [r["entity_id"] for r in candidates if not r["usage"]],
        "without_original": [r["entity_id"] for r in candidates if r["image"]["status"] != "original"],
    }
    for label, keys in differences.items():
        counts[label] = len(keys)
    sources = {t: _source(src, t) for t in sorted(WIKI_PAGES | {ITEM_LIST, ITEM_INFOBOX, ITEM_MAP,
                                                                PSYCH_MAP, "物品列表"})}
    return {"schema": "corpus-v2-material-inventory/v1", "source_snapshot": src.root.name,
            "builds": builds, "sources": sources, "counts": counts, "differences": differences,
            "records": rows, "external_dependencies": dependencies, "issues": src.issues}


def render_review(report):
    counts = report["counts"]
    names = {r["entity_id"]: r["name"] for r in report["records"]}
    lines = ["# 材料清单与差异核对", "",
             f"快照 {report['source_snapshot']} · [结构化清单](audit/material-inventory.json)", "",
             f"页面清单 {counts['captured']} 件，其中 {counts['captured_candidates']} 件与快照匹配。"
             f"共 {counts['candidates']} 件候选，{counts['referenced']} 个消耗或增幅引用目标。", "",
             f"已核验主图原件 {counts['images'].get('original', 0)} 件。"
             f"清单外的匣子或配方依赖另列 {counts['external_dependencies']} 件。", "",
             "## 待核对与范围差异", "", "| 项目 | 数量 | 材料 |", "| --- | ---: | --- |"]
    labels = {"missing_snapshot": "缺快照数据", "conflicts": "身份或来源冲突", "missing_capture": "缺详情抓包",
              "missing_wiki": "缺快照页面", "without_usage": "无已登记消耗或增幅引用",
              "without_original": "未核验主图原件"}
    for key, label in labels.items():
        values = report["differences"][key]
        lines.append(f"| {label} | {len(values)} | {'、'.join(names[k] for k in values) or '—'} |")
    lines.extend(["", "## 分类统计", "", "| 分类 | 候选数 |", "| --- | ---: |"])
    for label, count in sorted(counts["categories"].items()):
        lines.append(f"| {label} | {count} |")
    lines.extend(["", "## 引用统计", "", "| 用途 | 关系记录数 |", "| --- | ---: |"])
    for section, count in sorted(counts["usage_by_section"].items()):
        lines.append(f"| {USAGES.get(section, section)} | {count:,} |")
    lines.extend(["", "## 候选明细", "",
                  "用途后的数字为关系记录数，含参考角色的条目单独标注。增幅适用关系不代表实际消耗。", "",
                  "| 编号 | 材料 | 分类 | 详情抓包 | 主图 | 登记用途 | 相关角色 |",
                  "| --- | --- | --- | --- | --- | --- | --- |"])
    images = {"original": "原图已核验", "thumbnail": "仅缩略图", "source_only": "仅来源", "missing": "缺记录"}
    for row in sorted(report["records"], key=lambda r: (r["category"] or "", r["entity_id"])):
        if row["status"] != "candidate":
            continue
        uses = "、".join(f"{SCOPES[u['scope']]}·{u['label'].removeprefix('心相')} {len(u['link_lines'])}"
                        for u in row["usage"])
        lines.append(f"| {row['entity_id']} | {row['name']} | {row['category']} | "
                     f"{'有' if row['capture'] else '缺'} | {images[row['image']['status']]} | "
                     f"{uses or '—'} | {row.get('related_character', {}).get('name') or '—'} |")
    lines.extend(["", "## 暂不纳入候选", ""])
    for row in report["records"]:
        if row["status"] != "candidate":
            reason = "、".join(row["conflicts"]) or "快照缺少数据页"
            lines.append(f"- {row['name']}（{row['entity_id']}） · {reason}")
    lines.extend(["", "## 清单外的匣子或配方依赖", ""])
    for dep in report["external_dependencies"]:
        lines.append(f"- {dep['name'] or '名称待核'}（{dep['entity_id']}） · 被引用 {len(dep['references'])} 次")
    return "\n".join(lines) + "\n"


def build_review(root, out, build_name, build_date, *, characters, psychubes, capture_plan, image_hars=()):
    require_empty(out)
    if any(out.resolve().is_relative_to(folder.resolve()) for folder in (root, characters, psychubes)):
        raise ValueError("请在快照和输入批次之外生成材料清单")
    inputs = {name: digest(root / name) for name in (DATA, WIKI, MANIFEST)}
    inputs["capture_plan"] = digest(capture_plan)
    plan = json.loads(capture_plan.read_text(encoding="utf-8-sig"))
    captures = [HarPreviews(path) for path in image_hars]
    inputs["image_hars"] = [h.digest for h in captures]
    report = inventory(Snapshot(root), plan, characters, psychubes, inputs, captures)
    manifest = {
        "schema": report["schema"], "scope": "material-review", "source_snapshot": root.name,
        "build": build_name, "date": build_date, "counts": report["counts"], "inputs": inputs,
        "builds": report["builds"], "generator": provenance(SCRIPTS, "Item/List + Equip/List + usage + capture"),
    }
    (out / "audit").mkdir(parents=True, exist_ok=True)
    write_json(out / "audit/material-inventory.json", report)
    (out / "README.md").write_text(render_review(report), encoding="utf-8", newline="\n")
    publish_manifest(out, manifest)
    print("材料清单", report["counts"])
