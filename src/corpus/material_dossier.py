"""Material identities come from the shared registry, never a name match."""
from __future__ import annotations

from collections import defaultdict

from .core.registry import entity_id
from .dossier_media import asset, item_images, material_images, with_media
from .parsers.effects import entry, fields, plain
from .parsers.psychube import INFOBOX


ITEM_LINK = "模块:Item/Link"
ITEM_INFOBOX = "模块:Item/Infobox"
JUMP = "Data:Jump.json"


def referenced_materials(doc):
    """Give every use a stable target. Stages have already been copied from the shared rule."""
    unique = set()
    for stage in doc["ascensions"]:
        for item in stage["materials"]:
            key = entity_id("item", item["type"], item["item_id"])
            item["entity_id"] = key
            unique.add(key)
            if "currency_ref" in item:
                doc["growth"]["currency_entity_id"] = key
    for item in doc["amplification"]["materials"]:
        unique.add(item["entity_id"])
    return sorted(unique)


def material_entry(src, record):
    """The same icon and source evidence can be bound in a consumer or in the material itself."""
    key, title, kind = record["id"], record["source"], record["kind"]
    data = src.record(title)
    if kind == "item":
        expected = entity_id("item", *map(int, data["id"].split("/")))
    elif kind == "amplification_material" and (data["isExpEquip"], data["isSpRefine"]) == (0, 1):
        expected = entity_id("psych", data["id"])
    else:
        raise ValueError(f"材料分类不符 {key}")
    if expected != key or data["name"] != record["name"]:
        raise ValueError(f"材料身份与来源不一致 {key}")
    refs = [src.ref(title, "$")]
    specs = []
    if data.get("icon") and data.get("rare") is not None:
        refs.extend([src.ref(title, "$.icon"), src.ref(title, "$.rare")])
        if src.record(ITEM_LINK, wiki=True, report_missing=False):
            refs.extend([src.ref(ITEM_LINK, "prefix_map"), src.ref(ITEM_LINK, "generateItemIcon")])
        if kind == "item":
            specs = material_images(data, *map(int, data["id"].split("/")))
        else:
            specs = item_images(data, "Equipment_icon-", psych_id=data["id"])
            specs.append(asset(f"Equipment_suit-{data['icon']}.png", "psychube_cover",
                               data["name"] + "立绘", psych_id=data["id"]))
            refs.append(src.ref(INFOBOX, "Equipment_suit-"))
    if "useDesc" in data:
        refs.append(src.ref(title, "$.useDesc"))
    node = entry(data["name"], plain(data.get("useDesc")), kind=kind, refs=refs, material_entity_id=key)
    return with_media(src, title, node, specs)


def _item_sources(src, title, data):
    """Resolve plain jump IDs only. Do not drop probabilities or infer stages for complex sources."""
    if not data.get("sources"):
        return
    lua = src.record(ITEM_INFOBOX, wiki=True) or ""
    jumps = src.record(JUMP) or {}
    if not all(rule in lua for rule in ("mw.text.split(sources, '|')", "jump[tonumber(source_split[1])]")):
        raise ValueError("请核对物品获取途径规则")
    for code in fields(data["sources"]):
        target = jumps.get(code)
        if not code.isdecimal() or not target or not target.get("name") or target.get("param", "").startswith("4#"):
            raise ValueError(f"物品来源需要复核 {title} {code}")
        yield entry("获取途径", plain(target["name"]), kind="acquisition", jump_id=int(code),
                    refs=[src.ref(title, "$.sources"), src.ref(ITEM_INFOBOX, "generateSourceInfo"),
                          src.ref(JUMP, f'$["{code}"]')])


def material_dossiers(src, registry):
    """Reverse only the evidenced links of this build, preserving the original stage and rule."""
    usages = defaultdict(list)
    for link in registry.links:
        if link["predicate"] not in ("consumes", "refine_material"):
            continue
        owner = registry.entities[link["subject"]]
        refs = [src.ref(owner["source"], "$.name")]
        refs.extend(value for field, value in link.items() if field.endswith("_ref"))
        details = {k: link[k] for k in ("subject", "predicate", "level", "quantity", "via") if k in link}
        text = f"{link['level']} 级升维 ×{link['quantity']:,}" if "level" in link else "可用于增幅"
        usages[link["object"]].append(entry(owner["name"], text, kind="material_usage", refs=refs, **details))

    for key in sorted(usages):
        record = registry.entities[key]
        title = record["source"]
        data = src.record(title)
        profile = [{**material_entry(src, record), "title": "用途", "kind": "use_description"}]
        if data.get("desc"):
            profile.append(entry("描述", plain(data["desc"]), kind="description", refs=[src.ref(title, "$.desc")]))
        if record["kind"] == "item":
            profile.extend(_item_sources(src, title, data))
        yield {
            "schema": "corpus-v2-material/v2", "source_snapshot": src.root.name,
            "material": {"entity_id": key, "kind": record["kind"], "name": record["name"],
                         "name_en": data.get("name_en"), "raw": data, "source_ref": src.ref(title, "$")},
            "sections": [{"key": "profile", "title": "基本信息", "entries": profile},
                         {"key": "used_by", "title": "关联心相", "entries": usages[key]}],
            "sources": {},
        }
