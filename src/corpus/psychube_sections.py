"""Character-style evidence tree over the structured psychube facts."""
from __future__ import annotations

from .dossier_media import asset, with_media
from .material_dossier import material_entry, referenced_materials
from .parsers.effects import entry
from .parsers.psychube import INFOBOX
from .parsers.psychube_growth import COST, KEY_MAP


CHARACTER_INFOBOX = "模块:Character/Infobox"


def _profile(src, doc, title):
    identity = doc["psychube"]
    refs = [*identity["source_refs"], src.ref(title, "$.rare"), src.ref(title, "$.upperLimit")]
    specs = []
    infobox = src.record(INFOBOX, wiki=True)
    if "generateRareBanner(data['rare'])" in infobox:
        banner = src.record(CHARACTER_INFOBOX, wiki=True) or ""
        if "Img_star.png" not in banner:
            raise ValueError("请核对稀有度星标来源")
        refs.append(src.ref(CHARACTER_INFOBOX, "generateRareBanner"))
        specs.append(asset("Img_star.png", "rarity_star", "稀有度星标", count=identity["stars"]))
    if identity["limited_label"] and "V1a6 secretstore actbg.png" in infobox:
        specs.append(asset("V1a6 secretstore actbg.png", "limited_badge", "限定标识底图"))
    node = entry(identity["name"], identity["name_en"], kind="identity", refs=refs,
                 psych_id=identity["id"], stars=identity["stars"], limited_label=identity["limited_label"])
    yield with_media(src, title, node, specs)
    yield entry("稀有度", f"{identity['stars']} 星", kind="rarity", refs=[src.ref(title, "$.rare")])
    if identity["limited_label"]:
        yield entry("是否限定", "是", kind="limited", refs=[src.ref(title, "$.upperLimit"),
                                                        src.ref(INFOBOX, "generateRareInfo")])
    for field, label in (("version_membership", "收录版本"), ("release_date", "实装日期")):
        info = doc["time"][field]
        if info["value"]:
            text = info["value"] + "版本" if field == "version_membership" else info["value"]
            yield entry(label, text, kind=field, refs=[info["source_ref"]])
    for tag in identity["tags"]:
        yield entry("定位", tag["name"], kind="tag", refs=[src.ref(title, "$.tag"), tag["source_ref"]],
                    tag_id=tag["id"])
    for record in doc["acquisitions"]:
        yield entry("获取途径", record["text"], kind="acquisition", refs=[record["source_ref"]])
    for role in doc["recommended_by"]:
        yield entry("推荐此心相的角色", role["name"], kind="recommendation", character_id=role["id"],
                    refs=[role["source_ref"]])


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
        yield entry(f"增幅 {level}", effect["text"], kind="amplification", children=children,
                    refs=[effect["record_ref"], effect["source_ref"], amp["display_ref"]],
                    level=level, skill_id=effect["skill_id"], terms=effect["terms"])


def _refine_materials(amp):
    for item in amp["materials"]:
        refs = [item["source_ref"]]
        if "field_ref" in item:
            refs.append(item["field_ref"])
        yield entry(item["name"], item["description"], kind="refine_material", refs=refs,
                    material_entity_id=item["entity_id"], via=item["via"])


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
        if key in growth["levels"][0]["base"]:
            refs.append(growth["base_ref"])
        for row in growth["bonus_ranges"]:
            if key in row["percent"]:
                start, end, value = row["from_level"], row["to_level"], row["percent"][key]
                children.append(entry(f"{start}～{end} 级", f"{label} {value:+g}%", kind="bonus_range",
                                      refs=[row["source_ref"], src.ref(INFOBOX, "break_level")],
                                      from_level=start, to_level=end, percent=value))
        node = entry(label, info["description"], kind="attribute", refs=refs, children=children,
                     attribute_id=number, attribute_key=key)
        yield with_media(src, title, node, specs)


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
    materials = referenced_materials(doc)
    stages = []
    for stage in doc["ascensions"]:
        items = stage["materials"]
        text = "、".join(f"{i['name']} ×{i['quantity']:,}" for i in items)
        refs = [stage["source_ref"], *(i["cost_ref"] for i in items)]
        stages.append(entry(f"{stage['level']} 级升维", text, kind="ascension", refs=refs,
                            level=stage["level"], materials=items))
    groups = [
        ("profile", "基本信息", list(_profile(src, doc, title))),
        ("impression", "印象", [entry("印象", impression["text"], kind="impression",
                                   refs=[impression["source_ref"]])]),
        ("amplification", "增幅", list(_effects(doc["amplification"]))),
        ("refine-materials", "增幅材料", list(_refine_materials(doc["amplification"]))),
        ("stats", "详情", list(_attributes(src, growth, title))),
        ("strengthen", "强化", [entry(
            f"{row['level']} 级", f"累计 {row['total_exp']:,} 经验、{row['total_coins']:,} 利齿子儿",
            kind="strengthen_level", level=row["level"], record_path=f"$.growth.levels[{index}]",
            refs=[growth["base_ref"], row["cost_ref"], row["rate_ref"], src.ref(INFOBOX, "exp_table")],
            currency_entity_id=growth["currency_entity_id"],
        ) for index, row in enumerate(growth["levels"])]),
        ("ascensions", "升维素材", stages),
        ("totals", "培养消耗合计", list(_totals(src, doc))),
        ("engrave", "印刻", [entry("提供经验", str(growth["feed_exp"]), kind="feed_exp",
                                 refs=[growth["feed_ref"], src.ref(title, "$.rare")], exp=growth["feed_exp"])]),
        ("materials", "相关材料", [material_entry(src, registry.entities[key]) for key in materials]),
    ]
    return [{"key": key, "title": label, "entries": nodes} for key, label, nodes in groups if nodes]
