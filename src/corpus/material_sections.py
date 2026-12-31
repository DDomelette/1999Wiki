"""Build the independent material view from typed records, never from rendered Markdown."""
from __future__ import annotations

from collections import defaultdict

from .core.registry import entity_id
from .core.snapshot import file_title
from .dossier_media import asset, with_media
from .material_dossier import ITEM_INFOBOX, ITEM_LINK, material_entry
from .parsers.effects import entry, fields, plain
from .parsers.material import item_record
from .parsers.material_catalog import ITEM_LIST, item_key, portrait_rule
from .parsers.material_detail import JUMP, box_contents, engraving, source_rows
from .parsers.psychube import INFOBOX, LIST
from .parsers.psychube_detail import gallery, section_titles
from .parsers.versions import VERSION, membership, parse_versions
from .psychube_sections import CHARACTER_INFOBOX


def section(key, title, nodes):
    return {"key": key, "title": title, "entries": list(nodes)}


def register_item(src, registry, code):
    data = item_record(src, code)
    if not data:
        raise ValueError(f"物品引用无法核对 {code}")
    title = f"Data:Item/{code}.json"
    key = registry.register(item_key(code), data["name"], "item", title, src.sources[title])
    return registry.entities[key]


def _profile(src, row, data):
    key, title = row["entity_id"], row["data_page"]
    is_item = row["kind"] == "item"
    code, name, icon = data["id"], data["name"], data["icon"]
    refs = [src.ref(title, "$." + field) for field in ("id", "name", "rare", "icon")]
    if is_item:
        prefix = "CurrencyItem" if code.startswith("2/") else "Item"
        specs = [asset(f"{prefix}-{icon}.png", "item_icon", name, material_entity_id=key)]
        small = f"CurrencyIcon-{icon}_1.png"
        if (src.sources[title]["site"], file_title(small)) in src.resources:
            specs.append(asset(small, "item_title_icon", "标题图标", material_entity_id=key))
        refs.extend([src.ref(ITEM_INFOBOX, "generateInfoboxBox"), src.ref(ITEM_LIST, "item_type_map"),
                     src.ref(title, "$.subType")])
    else:
        refs.extend([src.ref(LIST, "id"), src.ref(INFOBOX, "generateBaseInfo"),
                     src.ref(title, "$.isSpRefine"), src.ref(title, "$.isExpEquip")])
        specs = [asset(f"Equipment_suit-{icon}.png", "psychube_cover", "心相立绘", psych_id=code)]
        if (src.sources[title]["site"], file_title(f"Equipment_icon-{icon}.png")) in src.resources:
            specs.append(asset(f"Equipment_icon-{icon}.png", "item_icon", "心相图标", psych_id=code))
        if "generateRareBanner(data['rare'])" in src.record(INFOBOX, wiki=True):
            if "Img_star.png" not in src.record(CHARACTER_INFOBOX, wiki=True):
                raise ValueError("请核对稀有度星标来源")
            refs.append(src.ref(CHARACTER_INFOBOX, "generateRareBanner"))
            specs.append(asset("Img_star.png", "rarity_star", "稀有度星标", count=data["rare"] + 1))
    shown = str(code).replace("/", "#")
    labels = [row["category"]]
    if not is_item:
        labels.append(f"{data['rare'] + 1} 星")
    labels.append(f"编号 {shown}")
    node = entry("材料身份", " · ".join(labels), kind="identity", refs=refs, material_entity_id=key,
                 category=row["category"], rare=data["rare"], id=code)
    yield with_media(src, title, node, specs)
    if is_item:
        for field, label in (("useDesc", "用途"), ("desc", "描述")):
            if data.get(field):
                yield entry(label, plain(data[field]), kind=field, refs=[src.ref(title, "$." + field)])
    else:
        versions = parse_versions(src.record(VERSION, wiki=True))
        value = membership(versions, "psychube", name)["value"]
        if value:
            line = next(v.line for v in versions if v.code == value)
            yield entry("收录版本", value, kind="version_membership", version=value,
                        refs=[src.ref(VERSION, f"心相@L{line}"), src.ref(title, "$.name")])


def _psych_sections(src, title, data):
    titles = section_titles(src.record(INFOBOX, wiki=True))

    def heading(key, name, nodes):
        label = titles[name]
        return {**section(key, name + " / " + label["en"], nodes), "source_ref": label["source_ref"]}

    for key, name, label, field in (("detail", "详情", "用途", "useDesc"), ("impression", "印象", "描述", "desc")):
        if data.get(field):
            yield heading(key, name, [entry(label, plain(data[field]), kind=key, refs=[src.ref(title, "$." + field)])])
    if result := engraving(src, title, data):
        amount, refs = result
        yield heading("engrave", "印刻", [entry("提供经验", f"{amount:,}", kind="feed_exp", exp=amount, refs=refs)])
    yield section("gallery", "画廊", [gallery(src, data, title)])


def _stack_node(src, record, amount, kind, refs, **details):
    """Keep the stack and its own tooltip together, including local icon bindings."""
    item = material_entry(src, record)
    if item["text"]:
        item["entries"] = [entry("用途", item["text"], kind="use_description",
                                 refs=[src.ref(record["source"], "$.useDesc")])]
    item.update(text=f"×{amount:,}", kind=kind)
    item["source_refs"].extend(refs)
    item["data"].update(quantity=amount, **details)
    return item


def _box(src, registry, row, code, pos):
    owner = row["entity_id"]
    box = register_item(src, registry, code.replace("#", "/"))
    title = box["source"]
    data = src.record(title)
    refs = [src.ref(row["data_page"], "$.boxOpen"), src.ref(ITEM_INFOBOX, "generateSourceBoxOpen")]
    registry.link(owner, "obtained_from", box["id"], index=pos, raw=code, source_refs=refs)
    parent = material_entry(src, box)
    parent.update(title="仓库 · " + box["name"], kind="source_box")
    parent["source_refs"].extend(refs)
    parent["data"].update(index=pos, raw=code)
    inner = []
    for i, part in enumerate(box_contents(data)):
        code, amount = part.rsplit("#", 1)
        record = register_item(src, registry, code.replace("#", "/"))
        evidence = [src.ref(title, "$.effect"), src.ref(ITEM_INFOBOX, "generateInnerContainsTable")]
        inner.append(_stack_node(src, record, int(amount), "box_item", evidence, raw=part, index=i))
        if not any(e["subject"] == box["id"] and e["predicate"] == "contains" and e["index"] == i
                   for e in registry.links):
            registry.link(box["id"], "contains", record["id"], index=i, quantity=int(amount),
                          raw=part, source_refs=evidence)
    if inner:
        parent["entries"] = [entry("内含", kind="box_contents", children=inner, refs=[src.ref(title, "$.effect")])]
    return parent


def _acquisitions(src, registry, row, data):
    for pos, code in enumerate(fields(data.get("boxOpen"))):
        yield _box(src, registry, row, code, pos)
    for target, refs in source_rows(src, row["data_page"], data):
        name = plain(target["target"]["name"])
        key = registry.register(target["entity_id"], name, "jump", JUMP, src.sources[JUMP])
        registry.link(row["entity_id"], "acquired_via", key, source_refs=refs,
                      **{k: v for k, v in target.items() if k not in ("entity_id", "target")})
        info = " · ".join(filter(None, (target.get("stage_tag"), target.get("probability_label"))))
        label = " ".join(filter(None, (target.get("stage"), name)))
        yield entry(label, info, kind="acquisition", refs=refs, **target)


def _related(src, registry, row, data):
    sub, modulus = portrait_rule(src.record(ITEM_INFOBOX, wiki=True))
    if data.get("subType") != sub:
        return
    key = entity_id("character", int(data["id"].split("/")[1]) % modulus)
    owner = registry.entities.get(key)
    if not owner or key != (row.get("related_character") or {}).get("entity_id"):
        raise ValueError(f"造像关联主体不一致 {key}")
    title = owner["source"]
    role = src.record(title)
    refs = [src.ref(row["data_page"], "$.id"), src.ref(ITEM_INFOBOX, "generateRelateCharacter"),
            src.ref(ITEM_LINK, "prefix_map"), src.ref(title, "$.skinId"), src.ref(title, "$.rare")]
    registry.link(row["entity_id"], "related_character", key, source_refs=refs)
    node = entry(owner["name"], kind="related_character", refs=refs, entity_id=key, scope=owner["scope"])
    yield with_media(src, title, node, [
        asset(f"Bgequip{role['rare'] + 1}.png", "character_frame", "头像底框"),
        asset(f"HeadIconSmall-{role['skinId']}.png", "character_avatar", owner["name"] + "头像")
    ])


def register_recipes(src, registry, formulas):
    """One recipe entity per formula even when several dossiers show the same edge."""
    by_item = defaultdict(list)
    for recipe in formulas:
        title = recipe["source_ref"]["source"]
        key = registry.register(recipe["entity_id"], recipe["name"], "recipe", title, src.sources[title])
        for stack in [recipe["output"], *recipe["inputs"]]:
            target = stack["entity_id"]
            register_item(src, registry, target.split(":")[1])
            registry.link(key, "produces" if stack["field"] == "produce" else "requires", target,
                          quantity=stack["quantity"], field=stack["field"], index=stack["index"],
                          source_ref=stack["field_ref"], recipe_ref=recipe["source_ref"])
        for target in sorted({s["entity_id"] for s in [recipe["output"], *recipe["inputs"]]}):
            by_item[target].append(recipe)
    return by_item


def _recipe(src, registry, recipe):
    out = recipe["output"]
    children = [entry("产物", f"{out['name']} ×{out['quantity']:,}", kind="recipe_output",
                      refs=[out["source_ref"], out["field_ref"]], **out)]
    for stack in recipe["inputs"]:
        item = registry.entities[stack["entity_id"]]
        node = _stack_node(src, item, stack["quantity"], "recipe_input",
                           [stack["field_ref"], src.ref(ITEM_INFOBOX, "generateFormulaTable")],
                           field=stack["field"], index=stack["index"], raw=stack["raw"])
        children.append(node)
    raw = recipe["raw"]
    for label, field in (("生产等级", "needProductionLevel"), ("荒原等级", "needRoomLevel"),
                         ("关卡编号", "needEpisodeId"), ("耗时", "costTime")):
        if raw.get(field):
            children.append(entry(label, str(raw[field]), kind="recipe_requirement", field=field,
                                  value=raw[field], refs=[recipe["source_ref"]]))
    return entry(recipe["name"], kind="recipe", refs=[recipe["source_ref"]], children=children,
                 entity_id=recipe["entity_id"], raw=raw)


def usage_entries(src, registry, uses):
    grouped = defaultdict(list)
    for edge in uses:
        grouped[edge["subject"]].append(edge)
    for key, edges in grouped.items():
        owner = registry.entities[key]
        title = owner["source"]
        refs = [src.ref(title, "$.name")]
        children = []
        for edge in edges:
            evidence = [v for k, v in edge.items() if k.endswith("_ref")]
            if edge["predicate"] == "refine_material":
                label, value = "可用于增幅", ""
            else:
                label = f"{edge['level']} 级升维" if "level" in edge else " · ".join(edge["stages"])
                value = f"×{edge['quantity']:,}"
            children.append(entry(label, value, kind=edge["predicate"], refs=evidence, **edge))
        label = owner["name"] + ("（参考）" if owner.get("scope") == "reference" else "")
        yield entry(label, kind="usage_subject", subject=key, subject_kind=owner["kind"],
                    scope=owner.get("scope", owner["kind"]), refs=refs, children=children)


def dossier(src, registry, row, formulas, uses):
    key, title = row["entity_id"], row["data_page"]
    data = src.record(title)
    identity = {"entity_id": key, "kind": row["kind"], "category": row["category"],
                "source_type": row["source_type"], "subtype": row["subtype"],
                "name": data["name"], "name_en": data.get("name_en"), "raw": data,
                "source_ref": src.ref(title, "$"), "page_ref": src.ref(data["name"], "template")}
    sections = [section("profile", "基础资料", _profile(src, row, data))]
    if row["kind"] == "item":
        sections.append(section("acquisition", "来源", _acquisitions(src, registry, row, data)))
        for output, code, name in ((True, "recipes", "配方"), (False, "recipe_uses", "配方用途")):
            nodes = [_recipe(src, registry, r) for r in formulas if (r["output"]["entity_id"] == key) == output]
            sections.append(section(code, name, nodes))
        sections.append(section("related_characters", "相关角色", _related(src, registry, row, data)))
    else:
        sections.extend(_psych_sections(src, title, data))
    owners = {registry.entities[e["subject"]]["kind"] for e in uses}
    heading = "关联角色与心相" if len(owners) > 1 else ("关联心相" if "psychube" in owners else "角色用途")
    sections.append(section("used_by", heading, usage_entries(src, registry, uses)))
    return {"schema": "corpus-v2-material/v3", "source_snapshot": src.root.name, "material": identity,
            "sections": [s for s in sections if s["entries"]], "sources": {}}
