"""Character-style evidence tree over the structured psychube facts."""
from __future__ import annotations

from .dossier_media import asset, with_media
from .material_dossier import bind_material_ids, material_entry
from .parsers.effects import entry
from .parsers.psychube import INFOBOX
from .parsers.psychube_detail import gallery
from .parsers.psychube_growth import COST, KEY_MAP


CHARACTER_INFOBOX = "模块:Character/Infobox"


def _profile(src, doc, title):
    identity = doc["psychube"]
    refs = [*identity["source_refs"], src.ref(title, "$.id"), src.ref(title, "$.icon"),
            src.ref(title, "$.rare"), src.ref(title, "$.upperLimit"), src.ref(INFOBOX, "generateBaseInfo")]
    icon = identity["raw"]["icon"]
    specs = [asset(f"Equipment_suit-{icon}.png", "psychube_cover", "心相立绘"),
             asset(f"Equipment_icon-{icon}.png", "item_icon", "心相图标")]
    infobox = src.record(INFOBOX, wiki=True)
    if "generateRareBanner(data['rare'])" in infobox:
        banner = src.record(CHARACTER_INFOBOX, wiki=True) or ""
        if "Img_star.png" not in banner:
            raise ValueError("请核对稀有度星标来源")
        refs.append(src.ref(CHARACTER_INFOBOX, "generateRareBanner"))
        specs.append(asset("Img_star.png", "rarity_star", "稀有度星标", count=identity["stars"]))
    if identity["limited_label"] and "V1a6 secretstore actbg.png" in infobox:
        specs.append(asset("V1a6 secretstore actbg.png", "limited_badge", "限定标识底图"))
    summary = [f"{identity['stars']} 星"]
    if identity["limited_label"]:
        summary.append("限定")
    summary.append(f"编号 {identity['id']}")
    node = entry("心相身份", " · ".join(summary), kind="identity", refs=refs,
                 psych_id=identity["id"], name=identity["name"], name_en=identity["name_en"],
                 stars=identity["stars"], limited_label=identity["limited_label"])
    yield with_media(src, title, node, specs)
    yield gallery(src, identity["raw"], title)
    for field, label in (("version_membership", "收录版本"), ("release_date", "实装日期")):
        info = doc["time"][field]
        if info["value"]:
            text = info["value"] + "版本" if field == "version_membership" else info["value"]
            yield entry(label, text, kind=field, refs=[info["source_ref"]])
    if tags := identity["tags"]:
        yield entry("战斗定位", "、".join(t["name"] for t in tags), kind="tags",
                    tag_ids=[t["id"] for t in tags], refs=[src.ref(title, "$.tag"), *(t["source_ref"] for t in tags)])
    for record in doc["acquisitions"]:
        yield entry("获取途径", record["text"], kind="acquisition", refs=[record["source_ref"]])
    if roles := doc["recommended_by"]:
        yield entry("推荐此心相的角色", kind="recommendations", children=[
            entry(role["name"], kind="recommendation", character_id=role["id"], refs=[role["source_ref"]])
            for role in roles])


def _effects(amp):
    related = {}
    for child in amp["related_statuses"]:
        for parent in child["referenced_by"]:
            related.setdefault(parent["status_id"], []).append(child)
    for effect in amp["effects"]:
        level = effect["level"]
        notes = []
        for note in amp["statuses"]:
            if level not in note["levels"]:
                continue
            nested = related.get(note["data"].get("status_id"))
            notes.append({**note, "entries": nested} if nested else note)
        children = [entry("状态说明", kind="status_notes", children=notes)] if notes else []
        description = entry("增幅效果", effect["text"], kind="amplification_effect", children=children,
                            refs=[effect["source_ref"], amp["display_ref"]], terms=effect["terms"])
        yield entry(f"增幅 {level}", kind="amplification", children=[description],
                    refs=[effect["record_ref"], effect["level_ref"]], level=level, skill_id=effect["skill_id"])


def _refine_materials(src, registry, amp):
    for item in amp["materials"]:
        node = material_entry(src, registry.entities[item["entity_id"]])
        node["kind"] = "refine_material"
        node["data"]["via"] = item["via"]
        if "field_ref" in item:
            node["source_refs"].append(item["field_ref"])
        yield node


def _ascensions(src, registry, stages):
    for stage in stages:
        level = stage["level"]
        materials = stage["materials"]
        text = "、".join(f"{i['name']} ×{i['quantity']}" for i in materials)
        refs = [stage["source_ref"]]
        images = []
        for item in materials:
            # Each occurrence has its own quantity, rule and image slots, even for shared currency.
            node = material_entry(src, registry.entities[item["entity_id"]])
            refs.extend(item[k] for k in ("source_ref", "cost_ref", "currency_ref") if k in item)
            refs.extend(ref for ref in node["source_refs"] if ref not in refs)
            for image in node.get("media", {}).get("images", []):
                images.append({**image, "material_entity_id": item["entity_id"], "quantity": item["quantity"]})
        stage_node = entry(f"{level} 级升维", text, kind="ascension", level=level, materials=materials, refs=refs)
        if images:
            stage_node["media"] = {"images": images}
        yield stage_node


def _attributes(src, growth, title):
    aliases = src.record(KEY_MAP, wiki=True)
    for key, info in growth["attributes"].items():
        number, label = info["attribute_id"], info["name"]
        refs = [info["record_ref"], src.ref(KEY_MAP, "getStatsMap")]
        specs = []
        if "icon" in info["raw"]:
            icon = info["raw"]["icon"]
            prefix = "buff-" if icon else "icon_att_"
            if f"'{prefix}'" not in aliases:
                raise ValueError(f"请核对属性图标规则 {key}")
            specs.append(asset(f"{prefix}{icon or number}.png", "attribute_icon", label, attribute_id=number))
        children = []
        for row in growth["bonus_ranges"]:
            if key in row["percent"]:
                start, end, value = row["from_level"], row["to_level"], row["percent"][key]
                children.append(entry(f"{start}～{end} 级", f"{label} {value:+g}%", kind="bonus_range",
                                      refs=[row["source_ref"], src.ref(INFOBOX, "break_level")],
                                      from_level=start, to_level=end, percent=value))
        node = entry(label, info["description"], kind="attribute", refs=refs, children=children,
                     attribute_id=number, attribute_key=key)
        yield with_media(src, title, node, specs)


def _stat_text(growth, row):
    attributes = growth["attributes"]
    return " · ".join(f"{attributes[key]['name']} {value}" for key, value in row["base"].items())


def _stats(src, doc, title):
    growth = doc["growth"]
    milestones = {1, growth["levels"][-1]["level"]}
    for stage in doc["ascensions"]:
        milestones.update((stage["level"], stage["level"] + 1))
    for index, row in enumerate(growth["levels"]):
        level = row["level"]
        if level not in milestones:
            continue
        text = _stat_text(growth, row)
        refs = [growth["base_ref"], row["rate_ref"], row["cost_ref"]]
        bonus = {}
        for interval in growth["bonus_ranges"]:
            if interval["from_level"] <= level <= interval["to_level"]:
                bonus = interval["percent"]
                text += "\n" + " · ".join(f"{growth['attributes'][k]['name']} {v:+g}%" for k, v in bonus.items())
                refs.extend([interval["source_ref"], src.ref(INFOBOX, "break_level")])
                break
        yield entry(f"{level} 级", text, kind="level_stats", level=level, display=row["base"],
                    bonus_percent=bonus, refs=refs, record_path=f"$.growth.levels[{index}]")
    yield entry("属性说明", kind="attribute_group", children=list(_attributes(src, growth, title)))


def _strengthen(src, growth):
    for index, row in enumerate(growth["levels"]):
        text = (f"{_stat_text(growth, row)}\n"
                f"强化经验 {row['exp']:,} · 强化利齿子儿 {row['coins']:,}\n"
                f"累计强化经验 {row['total_exp']:,} · 累计强化利齿子儿 {row['total_coins']:,}")
        yield entry(f"{row['level']} 级", text, kind="strengthen_level", level=row["level"],
                    record_path=f"$.growth.levels[{index}]", currency_entity_id=growth["currency_entity_id"],
                    refs=[growth["base_ref"], row["cost_ref"], row["rate_ref"], src.ref(INFOBOX, "exp_table")])


def _totals(src, doc):
    totals = doc["totals"]
    refs = [i["cost_ref"] for s in doc["ascensions"] for i in s["materials"]]
    costs = "、".join(f"{v['name']} ×{v['quantity']:,}" for v in totals["ascension"].values())
    yield entry("升维合计", costs, kind="ascension_total", refs=refs, record_path="$.totals.ascension")
    growth = doc["growth"]
    rare = doc["psychube"]["raw"]["rare"]
    costs = src.ref(COST, f'$["{rare}"]')
    currency = src.ref(INFOBOX, f"wikitext@L{growth['module_lines']['currency']}")
    coins = [i["cost_ref"] for s in doc["ascensions"] for i in s["materials"] if "currency_ref" in i]
    for key, label in (("strengthen_exp", "强化经验"), ("strengthen_coins", "强化利齿子儿"),
                       ("combined_coins", "强化与升维利齿子儿")):
        evidence = [costs] if key == "strengthen_exp" else [costs, currency]
        if key == "combined_coins":
            evidence.extend(coins)
        yield entry(label, f"{totals[key]:,}", kind=key, record_path=f"$.totals.{key}",
                    refs=evidence, to_level=growth["levels"][-1]["level"])


def sections(src, doc, registry):
    title = doc["psychube"]["source_refs"][0]["source"]
    impression, growth = doc["impression"], doc["growth"]
    bind_material_ids(doc)
    groups = [
        ("profile", "基础资料", list(_profile(src, doc, title))),
        ("amplification", "增幅", list(_effects(doc["amplification"]))),
        ("stats", "属性", list(_stats(src, doc, title))),
        ("ascensions", "升维素材", list(_ascensions(src, registry, doc["ascensions"]))),
        ("refine-materials", "增幅材料", list(_refine_materials(src, registry, doc["amplification"]))),
        ("totals", "培养消耗合计", list(_totals(src, doc))),
        ("engrave", "印刻", [entry("提供经验", str(growth["feed_exp"]), kind="feed_exp",
                                 refs=[growth["feed_ref"], src.ref(title, "$.rare")], exp=growth["feed_exp"])]),
        ("impression", "印象", [entry("印象", impression["text"], kind="impression",
                                   refs=[impression["source_ref"]])]),
        ("strengthen", "强化", list(_strengthen(src, growth))),
    ]
    result = []
    for key, label, nodes in groups:
        if not nodes:
            continue
        heading = doc["section_titles"].get("详情" if key == "stats" else label)
        if heading:
            label += " / " + heading["en"]
        if key == "amplification" and doc["amplification"]["name"]:
            label += " · " + doc["amplification"]["name"]
        result.append({"key": key, "title": label, "entries": nodes})
    return result
