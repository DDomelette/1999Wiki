"""Build all or selected psychube dossiers and their audit tables from a single fixed snapshot."""
from __future__ import annotations

import json
import re
from collections import Counter
from copy import deepcopy
from functools import partial

from .core.manifest import digest, provenance, publish_manifest, require_empty, write_json
from .core.registry import DATA, WIKI
from .core.snapshot import MANIFEST, Snapshot
from .core.source import references, resolve_path
from .dossier_media import bind_document, document_images, export_bindings
from .har_previews import HarPreviews
from .material_dossier import ITEM_INFOBOX, ITEM_LINK, material_dossiers
from .media_preview import export_image_previews
from .parsers.effects import plain
from .parsers.psychube import INFOBOX, WIKI_PAGES, review_ascension
from .parsers.psychube_detail import (
    CHAR_MAP, acquisitions, amplification, profile, recommendations, register_links, section_titles,
    version_titles,
)
from .parsers.psychube_growth import KEY_MAP, growth, growth_rules
from .parsers.versions import VERSION, parse_versions
from .psychube_markdown import (
    material_stem, render_body, render_dossier, render_index, render_material, render_material_body,
)
from .psychube_sections import CHARACTER_INFOBOX, sections
from .relations import export_registry, psychube_registry
from .times import export_times, psychube_times


SCRIPTS = ("src/corpus/psychube_dossier.py", "src/corpus/psychube_markdown.py", "src/corpus/dossier_media.py",
           "src/corpus/psychube_sections.py", "src/corpus/material_dossier.py", "src/corpus/dossier_markdown.py",
           "src/corpus/parsers/psychube_growth.py", "src/corpus/parsers/psychube_detail.py",
           "src/corpus/parsers/effects.py", "src/corpus/media_preview.py", "src/corpus/har_previews.py")


def select_records(review, identifiers):
    records = {r["id"]: r for r in review["records"] if r["kind"] == "psychube"}
    if identifiers is None:
        identifiers = records.keys()
    missing = sorted(set(identifiers) - records.keys())
    if missing or not identifiers:
        raise ValueError(f"请选择心相列表中的心相编号，材料及范围外编号不适用 {missing}")
    return [records[key] for key in sorted(set(identifiers))]


def _totals(growth_data, ascensions):
    totals = {}
    for stage in ascensions:
        for item in stage["materials"]:
            key = f"item:{item['type']}/{item['item_id']}"
            totals.setdefault(key, {"name": item["name"], "quantity": 0})["quantity"] += item["quantity"]
    last = growth_data["levels"][-1]
    currencies = {f"item:{i['type']}/{i['item_id']}" for s in ascensions for i in s["materials"]
                  if "currency_ref" in i}
    if len(currencies) != 1 or totals[next(iter(currencies))]["name"] != "利齿子儿":
        raise ValueError("升维货币与强化货币需要重新核对")
    return {"ascension": totals, "strengthen_exp": last["total_exp"], "strengthen_coins": last["total_coins"],
            "combined_coins": last["total_coins"] + totals[next(iter(currencies))]["quantity"]}


def _verify_evidence(snapshot, registry, doc):
    owner = (doc.get("psychube") or doc["material"])["entity_id"]
    titles = {CHAR_MAP, KEY_MAP} if "psychube" in doc else set()
    for ref in references(doc):
        title = ref["source"]
        if title not in snapshot.sources:
            raise ValueError(f"{owner} 缺少引用页 {title}")
        source = snapshot.sources[title]
        if source["file"] == DATA:
            resolve_path(snapshot.cache[DATA, title], ref["path"])
        elif source["file"] == MANIFEST:
            if not re.fullmatch(r"[a-f0-9]{40}", source["sha1"]):
                raise ValueError(f"媒体哈希缺失 {title}")
        titles.add(title)
    for title in sorted(titles):
        source = snapshot.sources[title]
        doc["sources"][title] = {k: v for k, v in source.items() if k != "url"}
        if source["file"] != MANIFEST:
            registry.depend(owner, source["file"], title, source)


def save_dossier(out, doc, src, registry, media_roots, capture, *, link_materials=False):
    _verify_evidence(src, registry, doc)
    bind_document(doc, src.media_catalog)
    images = list(document_images(doc))
    doc["unresolved"] = [{"filename": i["filename"], "ref_id": i["ref_id"], "media_status": i["media_status"]}
                         for i in images if i["media_status"] in ("unmatched", "conflict")]
    previews = export_image_previews(out, images, src.media_catalog, media_roots,
                                     capture=capture, sources=src.sources)
    if "material" in doc:
        identity = doc["material"]
        stem = material_stem(identity["entity_id"], identity["name"])
        domain, render = "materials", render_material
    else:
        identity = doc["psychube"]
        stem = f"{identity['id']}-{identity['name']}"
        domain, render = "psychubes", partial(render_dossier, link_materials=link_materials)
    if re.search(r'[\\/:*?"<>|]', stem):
        raise ValueError(f"档案名包含路径保留字符 {stem}")
    entity = f"entities/{domain}/{stem}.json"
    markdown = f"documents/{domain}/{stem}.md"
    for folder in ((out / entity).parent, (out / markdown).parent):
        folder.mkdir(parents=True, exist_ok=True)
    write_json(out / entity, doc)
    text = render(doc, previews=previews)
    if text.count("](../../media/previews/") != len(previews):
        raise ValueError(f"档案预览链接与图片引用数量不一致 {stem}")
    if re.search(r"huijiwiki|https?://|\{\{|<span\b|\[\[", text, re.I):
        raise ValueError(f"档案含未解析的模板或外链 {stem}")
    (out / markdown).write_text(text, encoding="utf8", newline="\n")
    decoded = json.loads((out / entity).read_text(encoding="utf8"))
    if decoded != doc or render(decoded, previews=previews) != (out / markdown).read_text(encoding="utf8"):
        raise ValueError(f"{stem} 写入后复核失败")
    row = {"entity_id": identity["entity_id"], "name": identity["name"], "entity": entity, "markdown": markdown,
           "capture_previews": dict(Counter(i["preview"]["kind"] for i in images if "preview" in i)),
           "previews": previews, "media": dict(Counter(i["media_status"] for i in images))}
    if domain == "materials":
        uses = next((group["entries"] for group in doc["sections"] if group["key"] == "used_by"), [])
        return {**row, "kind": identity["kind"], "used_by": len({u["data"]["subject"] for u in uses})}
    effects = doc["amplification"]["effects"]
    return {**row, "id": identity["id"], "stars": identity["stars"],
            "version": doc["time"]["version_membership"]["value"],
            "effects": len(effects), "levels": len(doc["growth"]["levels"]),
            "raw_amplify": identity["raw"]["amplify"],
            "bonus": list(doc["growth"]["bonus_ranges"][-1]["percent"]) if doc["growth"]["bonus_ranges"] else [],
            "acquisitions": len(doc["acquisitions"]), "recommendations": len(doc["recommended_by"]),
            "mentions": [m["name"] for m in doc["amplification"]["mentions"]],
            "secondary": len(doc["amplification"]["unverified_baseDesc2"]),
            "wording_changes": [pair["to_level"] for pair in doc["amplification"]["changes"]
                                if pair["wording_changed"]]}


def _material_usage(registry):
    owners = {}
    for link in registry.links:
        if link["predicate"] in ("consumes", "refine_material"):
            key = (link["object"], link["predicate"])
            owners.setdefault(key, set()).add(link["subject"])
    return [{"entity_id": key, "name": registry.entities[key]["name"], "predicate": predicate,
             "used_by": len(subjects)} for (key, predicate), subjects in owners.items()]


def build_dossiers(root, out, build_name, build_date, *, selected_ids=None, media_locations=None, media_roots=None,
                   preview_har=None, include_materials=False):
    require_empty(out)
    if any(out.resolve().is_relative_to(path.resolve()) for path in (media_roots or {}).values()):
        raise ValueError("请将加工结果保存在媒体根目录之外")
    capture = HarPreviews(preview_har) if preview_har else None
    src = Snapshot(root, media_locations=media_locations)
    src.index(WIKI, WIKI_PAGES | {VERSION, KEY_MAP, CHARACTER_INFOBOX, ITEM_LINK, ITEM_INFOBOX})
    full = review_ascension(src)
    selected = select_records(full, selected_ids)
    review = {**full, "records": selected}
    registry = psychube_registry(review)
    versions = {v.code: v for v in parse_versions(src.record(VERSION, wiki=True))}
    pages = {r["name"] for r in selected}
    pages.update(name for v in versions.values() for name in version_titles(v))
    src.index(WIKI, pages)
    times = psychube_times(src, review, registry)
    lua = src.record(INFOBOX, wiki=True)
    rules = growth_rules(lua)
    headings = section_titles(lua)
    names = {r["name"]: r["id"] for r in full["records"] if r["kind"] == "psychube"}
    if len(names) != sum(r["kind"] == "psychube" for r in full["records"]):
        raise ValueError("心相名称重复，需要核对版本收录和增幅引用")
    materials = [src.record(r["source_ref"]["source"]) for r in full["records"]
                 if r["kind"] == "amplification_material"]
    recommended = recommendations(src, [r["id"] for r in selected])
    docs = []
    for record, time in zip(selected, times, strict=True):
        title = record["source_ref"]["source"]
        data = src.record(title)
        stages = deepcopy(review["rules"][record["rule_key"]])
        progression = growth(src, data, title, rules, stages)
        amp = amplification(src, data, title, names, materials)
        roles = recommended[record["id"]]
        register_links(registry, src, time["subject"], roles, amp)
        version = versions.get(time["version_membership"]["value"])
        doc = {
            "schema": "corpus-v2-psychube/v4", "source_snapshot": root.name,
            "section_titles": headings,
            "psychube": profile(src, data, title), "time": time, "acquisitions": acquisitions(src, data, version),
            "impression": {"text": plain(data["desc"]), "raw": data["desc"], "source_ref": src.ref(title, "$.desc")},
            "growth": progression, "ascensions": stages, "totals": _totals(progression, stages),
            "amplification": amp, "recommended_by": roles, "sources": {},
        }
        doc["sections"] = sections(src, doc, registry)
        docs.append(save_dossier(out, doc, src, registry, media_roots, capture, link_materials=include_materials))
    usage = _material_usage(registry)
    material_docs = []
    if include_materials:
        for doc in material_dossiers(src, registry):
            material_docs.append(save_dossier(out, doc, src, registry, media_roots, capture))
    counts = {"documents": len(docs), "materials": len(material_docs),
              "stars": dict(Counter(str(d["stars"]) for d in docs)),
              "preview_links": sum(len(d["previews"]) for d in docs + material_docs),
              "levels": sum(d["levels"] for d in docs), "effects": sum(d["effects"] for d in docs),
              "acquisitions": sum(bool(d["acquisitions"]) for d in docs),
              "recommendations": sum(d["recommendations"] for d in docs)}
    inputs = {name: digest(root / name) for name in (DATA, WIKI, MANIFEST) if (root / name).exists()}
    if media_locations:
        inputs["media_locations"] = digest(media_locations)
    if capture:
        inputs["preview_har"] = capture.digest
    selection = ("all" if selected_ids is None else "selected") + " psychubes from Equip/List"
    if include_materials:
        selection += " and referenced materials"
    manifest = {
        "scope": "psychube" if selected_ids is None else "psychube-samples",
        "schema": "corpus-v2-psychube-build/v4",
        "source_snapshot": root.name, "selected_ids": [d["id"] for d in docs],
        "build": build_name, "date": build_date, "inputs": inputs, "counts": counts, "documents": docs,
        "materials": material_docs, "material_usage": usage, "media_roots": sorted(media_roots or {}),
        "generator": provenance(SCRIPTS, selection),
        "media": export_bindings(out, docs, src.media_catalog, scope="psychube"),
        "registry": export_registry(registry, out), "times": export_times(src, out, times),
    }
    if material_docs:
        manifest["material_media"] = export_bindings(out, material_docs, src.media_catalog, scope="material")
    write_json(out / "audit/verification.json", {"documents": docs, "materials": material_docs,
                                                 "source_issues": src.issues})
    for preview, rows, render in (("body-preview.md", docs, render_body),
                                  ("material-body-preview.md", material_docs, render_material_body)):
        if not rows:
            continue
        with (out / "audit" / preview).open("w", encoding="utf8", newline="\n") as stream:
            for entry in rows:
                document = json.loads((out / entry["entity"]).read_text(encoding="utf8"))
                stream.write(render(document) + "\n")
    (out / "README.md").write_text(render_index(manifest), encoding="utf8", newline="\n")
    publish_manifest(out, manifest)
    print("心相档案", counts, manifest["media"]["by_status"])
