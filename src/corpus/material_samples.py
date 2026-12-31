"""Independent material samples built from a verified review and its two source batches."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

from .core.batches import load_registry
from .core.manifest import digest, provenance, publish_manifest, require_empty, write_json
from .core.registry import DATA, WIKI, Registry, version
from .core.snapshot import MANIFEST, Snapshot
from .dossier_media import document_images, export_bindings
from .har_previews import HarPreviews
from .material_dossier import ITEM_INFOBOX, ITEM_LINK
from .material_sections import dossier, register_recipes
from .media_index import read_rows
from .parsers.material_catalog import ITEM_LIST, item_key
from .parsers.material_detail import PROBABILITY, recipes
from .parsers.psychube import INFOBOX, LIST
from .parsers.versions import VERSION
from .psychube_dossier import SCRIPTS as DOSSIER_SCRIPTS, save_dossier
from .psychube_sections import CHARACTER_INFOBOX


SCRIPTS = (*DOSSIER_SCRIPTS, "src/corpus/core/batches.py", "src/corpus/material_samples.py",
           "src/corpus/material_sections.py", "src/corpus/parsers/material_catalog.py",
           "src/corpus/parsers/material_detail.py")
INVENTORY = "audit/material-inventory.json"


class Captures:
    """Resolve across captures, keeping the input number alongside each response number."""
    def __init__(self, paths):
        self.sources = [HarPreviews(path) for path in paths]

    def match(self, source):
        previews = {}
        for index, capture in enumerate(self.sources):
            if result := capture.match(source):
                content, evidence = result
                pair = content, {**evidence, "input": index}
                if evidence["kind"] == "original":
                    return pair
                previews.setdefault(evidence["sha256"], pair)
        if len(previews) == 1:
            return next(iter(previews.values()))


def select_samples(report, identifiers, unreferenced):
    rows = {r["entity_id"]: r for r in report["records"] if r["status"] == "candidate"}
    unused = report["differences"]["without_usage"]
    if set(unused) != {key for key, r in rows.items() if not r["usage_count"]}:
        raise ValueError("无引用列表与材料清单不一致")
    keys = dict.fromkeys([*identifiers, *(unused if unreferenced else [])])
    if not keys:
        raise ValueError("没有选中材料样本")
    if unknown := keys.keys() - rows.keys():
        raise ValueError("清单中没有这些候选 " + "、".join(sorted(unknown)))
    return {key: rows[key] for key in keys}


def load_inventory(root, folder):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    if (manifest["scope"] != "material-review" or manifest["source_snapshot"] != root.name
            or manifest["artifacts"].get(INVENTORY) != digest(folder / INVENTORY)):
        raise ValueError("材料清单与批次或快照不一致")
    report = json.loads((folder / INVENTORY).read_text(encoding="utf8"))
    if (report["schema"] != "corpus-v2-material-inventory/v1" or report["source_snapshot"] != root.name
            or report["builds"] != manifest["builds"] or report["counts"] != manifest["counts"]):
        raise ValueError("材料清单版本或输入批次不一致")
    inputs = {name: digest(root / name) for name in (DATA, WIKI, MANIFEST)}
    if any(data != manifest["inputs"][name] for name, data in inputs.items()):
        raise ValueError("材料清单的快照文件已变化")
    inputs["inventory"] = {"build": manifest["build"], "manifest": digest(folder / "manifest.json"),
                           "report": manifest["artifacts"][INVENTORY]}
    return report, inputs


def _register_samples(src, registry, selected):
    for key, row in selected.items():
        title, name = row["data_page"], row["name"]
        data = src.record(title)
        if not data or data["name"] != name or version(row["data_source"]) != version(src.sources[title]):
            raise ValueError(f"材料来源已变化 {key}")
        if not src.record(name, wiki=True) or version(row["wiki_source"]) != version(src.sources[name]):
            raise ValueError(f"材料页面已变化 {key}")
        if row["kind"] == "item":
            expected = item_key(data["id"])
        else:
            kind = {(1, 0): "experience_material", (0, 1): "amplification_material"}.get(
                (data["isExpEquip"], data["isSpRefine"]))
            if not kind or kind != row["kind"]:
                raise ValueError(f"心相材料分类冲突 {key}")
            expected = f"psych:{data['id']}"
        if key != expected:
            raise ValueError(f"档案编号与原始材料不一致 {key}")
        registry.register(key, name, row["kind"], title, src.sources[title])


def _import_uses(src, registry, report, selected, folders):
    uses = defaultdict(list)
    for scope, folder in folders.items():
        batch = report["builds"][scope]
        if digest(folder / "manifest.json") != batch["manifest"]:
            raise ValueError(f"材料清单的 {scope} 来源批次不一致")
        meta, records, _ = load_registry(folder, scope)
        if meta["source_snapshot"] != src.root.name or meta["build"] != batch["build"]:
            raise ValueError(f"{scope} 来源快照不一致")
        expected = {(key, line) for key, row in selected.items() for group in row["usage"]
                    if group["build"] == scope for line in group["link_lines"]}
        for line, edge in enumerate(read_rows(folder / "relations/links.jsonl"), 1):
            key = edge["object"]
            if key not in selected or edge["predicate"] not in ("consumes", "refine_material"):
                continue
            if (key, line) not in expected or registry.entities[key] != records[key]:
                raise ValueError(f"材料引用与清单不一致 {key} {line}")
            expected.remove((key, line))
            owner = records[edge["subject"]]
            title = owner["source"]
            if not src.record(title) or version(src.sources[title]) != version(owner):
                raise ValueError(f"主体来源不一致 {title}")
            registry.register(owner["id"], owner["name"], owner["kind"], title,
                              src.sources[title], scope=owner.get("scope"))
            for field, ref in edge.items():
                if field.endswith("_ref") and ref["source"] not in src.sources:
                    src.record(ref["source"], wiki=ref["source"].startswith("模块:"))
            enriched = {**edge, "origin": {"build": batch["build"], "link_line": line}}
            registry.link(edge["subject"], edge["predicate"], key,
                          **{k: v for k, v in enriched.items() if k not in ("subject", "predicate", "object")})
            uses[key].append(enriched)
        if expected:
            raise ValueError(f"缺少 {scope} 的材料引用")
    for key, row in selected.items():
        if len(uses[key]) != row["usage_count"]:
            raise ValueError(f"材料用途数与清单不一致 {key}")
    return uses


def render_index(manifest):
    docs = manifest["documents"]
    lines = ["# 材料档案样本", "", f"快照 `{manifest['source_snapshot']}` · {len(docs)} 件材料", "",
             "[图片绑定](media/material-bindings.jsonl) · [实体](relations/entities.jsonl) · "
             "[关系](relations/links.jsonl) · [核对记录](audit/verification.json)", ""]
    for unused, title in ((True, "无已登记消耗或增幅引用"), (False, "有已登记消耗或增幅引用")):
        subset = [r for r in docs if (r["usage_count"] == 0) == unused]
        if not subset:
            continue
        lines.extend([f"## {title}（{len(subset)} 件）", "",
                      "| 材料 | 分类 | 编号 | 结构化档案 |", "| --- | --- | --- | --- |"])
        for row in sorted(subset, key=lambda r: r["category"]):
            lines.append(f"| [{row['name']}]({row['markdown']}) | {row['category']} | "
                         f"`{row['entity_id']}` | [JSON]({row['entity']}) |")
        lines.append("")
    return "\n".join(lines)


def build_samples(root, out, build_name, build_date, *, inventory, identifiers, unreferenced,
                  characters, psychubes, image_hars=(), media_locations=None, media_roots=None):
    require_empty(out)
    folders = {"characters": characters, "psychube": psychubes}
    if any(out.resolve().is_relative_to(p.resolve())
           for p in (root, inventory, *folders.values(), *(media_roots or {}).values())):
        raise ValueError("材料样本须存放在输入目录之外")
    report, inputs = load_inventory(root, inventory)
    selected = select_samples(report, identifiers, unreferenced)
    src = Snapshot(root, media_locations=media_locations)
    if media_locations:
        inputs["media_locations"] = digest(media_locations)
    modules = {ITEM_LIST, ITEM_INFOBOX, ITEM_LINK, LIST, INFOBOX, CHARACTER_INFOBOX, VERSION, PROBABILITY}
    src.index(WIKI, modules | {r["name"] for r in selected.values()})
    for title in sorted(modules):
        if not src.record(title, wiki=True):
            raise ValueError(f"材料来源缺失 {title}")
    registry = Registry()
    _register_samples(src, registry, selected)
    uses = _import_uses(src, registry, report, selected, folders)
    formulas = register_recipes(src, registry, recipes(src, report["records"], selected))
    src.resources = src.media_index()
    capture = Captures(image_hars)
    inputs["image_hars"] = [c.digest for c in capture.sources]
    documents, missing_previews = [], []
    for key, row in selected.items():
        doc = dossier(src, registry, row, formulas[key], uses[key])
        saved = save_dossier(out, doc, src, registry, media_roots, capture)
        for image in document_images(doc):
            if image["ref_id"] not in saved["previews"]:
                missing_previews.append({k: image[k] for k in ("ref_id", "filename", "media_id", "role")})
        documents.append({**saved, "category": row["category"], "usage_count": len(uses[key]),
                          "sections": [s["key"] for s in doc["sections"]], "unresolved": doc["unresolved"]})
    media = export_bindings(out, documents, src.media_catalog, scope="material")
    counts = {"documents": len(documents), "without_usage": sum(not r["usage_count"] for r in documents),
              "usage_links": sum(len(v) for v in uses.values()), "preview_links": sum(len(r["previews"]) for r in documents),
              "categories": dict(Counter(r["category"] for r in documents))}
    manifest = {"schema": "corpus-v2-material-samples/v1", "scope": "material-samples", "source_snapshot": root.name,
                "build": build_name, "date": build_date, "inputs": inputs, "builds": report["builds"],
                "selected_ids": list(selected), "selection": {"requested": identifiers, "include_unreferenced": unreferenced},
                "generator": provenance(SCRIPTS, "material inventory sample"), "documents": documents,
                "registry": registry.export(out), "media": media, "counts": counts}
    write_json(out / "audit/verification.json", {"counts": counts, "documents": documents,
                                                "missing_previews": missing_previews, "issues": src.issues})
    (out / "README.md").write_text(render_index(manifest), encoding="utf8", newline="\n")
    publish_manifest(out, manifest)
    print("材料样本", counts, manifest["registry"]["links"], media["by_status"])
