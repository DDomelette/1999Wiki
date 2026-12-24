"""Facts for one psychube. Keep display text, references and uncertain fields separate."""
from __future__ import annotations

import re

from .effects import BUFF_TYPES, STATUSES, STATUS_TEMPLATE, fields, plain, status_notes
from .lua import tokens
from .psychube import INFOBOX, LIST, PSYCH_MAP
from .templates import templates
from ..core.registry import entity_id
from ..core.source import resolve_path
from ..dossier_media import asset, with_media


TAGS = "Data:Equip tag.json"
HANDBOOK = "Data:Handbook equip.json"
CHAR_MAP = "Data:Char/map.json"
VALUE = re.compile(r'<span class="color-value">([^<]+)</span>')


def section_titles(lua):
    """Pair each literal column title with the small English label in Equip/Infobox."""
    words = tokens(lua)
    titles = {}
    pending = None
    for i, (word, offset) in enumerate(words):
        if word != "wikitext" or i + 3 >= len(words):
            continue
        prev, pending = pending, None
        left, string, right = (w for w, _ in words[i+1:i+4])
        if left != "(" or right != ")" or not string.startswith('"'):
            continue
        value = string[1:-1].strip()
        if value in {"详情", "印象", "印刻", "升维素材", "增幅"}:
            pending = value, i
        elif prev and re.fullmatch(r"[A-Za-z ]+", value):
            name, start = prev
            if '"small"' not in (w for w, _ in words[start:i]):
                continue
            if name in titles and titles[name]["en"] != value:
                raise ValueError(f"心相栏目的英文标题不一致 {name}")
            line = lua.count("\n", 0, offset) + 1
            titles[name] = {"en": value, "source_ref": {"source": INFOBOX, "path": f"wikitext@L{line}"}}
    return titles


def version_titles(version):
    if version.code.startswith("S"):
        return [theme + "版本" for theme in version.themes]
    return [version.code + "版本"]


def acquisitions(source, data, version):
    result = []
    if data.get("sources"):
        result.append({"text": plain(data["sources"]), "raw": data["sources"],
                       "source_ref": source.ref(f"Data:Psych/{data['id']}.json", "$.sources")})
    if version:
        for title in version_titles(version):
            text = source.record(title, wiki=True, report_missing=False)
            for line, params in templates(text or "", "新增心相表格"):
                if params.get("心相名") == data["name"] and params.get("获取"):
                    result.append({"text": plain(params["获取"]), "raw": params["获取"],
                                   "version": version.code, "source_ref": {
                                       "source": title, "path": "新增心相表格.获取", "line": line}})
    return result


def recommendations(source, selected):
    """Only published characters' explicit equipRec references, independent of characterId."""
    result = {key: [] for key in selected}
    for identifier, name in source.record(CHAR_MAP)["id"].items():
        title = f"Data:Char/{identifier}.json"
        row = source.record(title)
        if not row or str(row.get("id")) != identifier or row["name"] != name:
            raise ValueError(f"角色索引不匹配 {title}")
        if str(row["isOnline"]) != "1":
            continue
        for target in dict.fromkeys(fields(row.get("equipRec"), "#")):
            if target.isdecimal() and int(target) in result:
                result[int(target)].append({"id": int(identifier), "name": name,
                                            "source_ref": source.ref(title, "$.equipRec")})
    return result


def profile(source, data, title):
    labels = source.record(TAGS)
    tags = [{"id": key, "name": labels[key]["name"], "source_ref": source.ref(TAGS, f'$["{key}"].name')}
            for key in fields(data["tag"], "#")]
    result = {"id": data["id"], "name": data["name"], "name_en": data["name_en"],
              "stars": data["rare"] + 1, "limited_label": data["upperLimit"] > 0, "tags": tags,
              "raw": data, "entity_id": entity_id("psych", data["id"]),
              "source_refs": [source.ref(title, "$"), source.ref(PSYCH_MAP, "$.list"),
                              source.ref(INFOBOX, "generateRareInfo"), source.ref(LIST, "data-rare")]}
    key = str(data["id"])
    handbook = source.record(HANDBOOK, report_missing=False) or {}
    if key in handbook:
        result["handbook"] = {"record": handbook[key], "source_ref": source.ref(HANDBOOK, f'$["{key}"]')}
    if data["characterId"]:
        role = source.record(CHAR_MAP)["id"].get(str(data["characterId"]))
        result["linked_character"] = {
            "id": data["characterId"], "name": role, "source_ref": source.ref(title, "$.characterId")}
    return result


def _related_statuses(source, statuses, buff_types, notes):
    """Expand only one hop. A definition can refer to itself or to a mutually exclusive effect."""
    related = {}
    direct = {node["data"]["status_id"] for node in notes if node["kind"] == "status"}
    for node in notes:
        if node["kind"] != "status":
            continue
        ref = node["source_refs"][0]
        definition = resolve_path(statuses, ref["path"])
        for child in status_notes(source, statuses, buff_types, definition["desc"]):
            if child["kind"] != "status" or child["data"]["status_id"] in direct:
                continue
            link = related.setdefault(child["data"]["status_id"], {**child, "referenced_by": []})
            link["referenced_by"].append({"title": node["title"], "status_id": node["data"]["status_id"],
                                          "source_ref": ref})
    return list(related.values())


def amplification(source, data, title, psych_names, materials):
    effects, secondary, mentions, terms = [], [], {}, {}
    skills = data.get("equip_skill", [])
    if bool(skills) != bool(data["skillType"]):
        raise ValueError(f"心相技能配置与增幅记录不一致 {title}")
    for index, skill in enumerate(skills):
        path = f"$.equip_skill[{index}]"
        if skill["id"] != data["skillType"] or skill["skillLv"] != index + 1 or not skill["baseDesc"]:
            raise ValueError(f"增幅顺序或效果字段异常 {title} {path}")
        raw = skill["baseDesc"]
        templates_by_name = {m[1].strip(): m[0] for m in STATUS_TEMPLATE.finditer(raw)}
        terms.update(templates_by_name)
        names = list(templates_by_name)
        effects.append({"level": skill["skillLv"], "skill_id": skill["skill"], "text": plain(raw),
                        "raw": raw, "terms": names, "source_ref": source.ref(title, path + ".baseDesc"),
                        "level_ref": source.ref(title, path + ".skillLv"),
                        "record_ref": source.ref(title, path)})
        if skill.get("baseDesc2"):
            secondary.append({"level": skill["skillLv"], "raw": skill["baseDesc2"],
                              "source_ref": source.ref(title, path + ".baseDesc2")})
        for name in names:
            if name in psych_names and name != data["name"]:
                mentions.setdefault(name, []).append(index + 1)
    notes, available, related = [], [], []
    if effects:
        statuses, buff_types = source.record(STATUSES) or {}, source.record(BUFF_TYPES) or {}
        # Preserve the exact term, including any <id:...> qualifier, until it is resolved.
        for term, template in terms.items():
            levels = [effect["level"] for effect in effects if term in effect["terms"]]
            for note in status_notes(source, statuses, buff_types, template):
                notes.append({**note, "levels": levels})
        related = _related_statuses(source, statuses, buff_types, notes)
        explicit = str(data["useSpRefine"])
        for item in materials:
            direct = explicit == str(item["id"])
            if not direct and "可使任意心相增幅等级提升" not in item["useDesc"]:
                continue
            available.append({"id": item["id"], "entity_id": entity_id("psych", item["id"]),
                              "name": item["name"], "description": plain(item["useDesc"]),
                              "via": "useSpRefine" if direct else "useDesc",
                              "source_ref": source.ref(f"Data:Psych/{item['id']}.json", "$.useDesc"),
                              **({"field_ref": source.ref(title, "$.useSpRefine")} if direct else {})})
        if explicit and not any(r["via"] == "useSpRefine" for r in available):
            raise ValueError(f"增幅材料未找到 {title} {explicit}")
    changes = []
    for before, after in zip(effects, effects[1:]):
        same = VALUE.sub("{}", before["raw"]) == VALUE.sub("{}", after["raw"])
        changes.append({"from_level": before["level"], "to_level": after["level"],
                        "wording_changed": not same, "values_before": VALUE.findall(before["raw"]),
                        "values_after": VALUE.findall(after["raw"])})
    return {"name": data["skillName"], "effects": effects, "changes": changes,
            "statuses": notes, "related_statuses": related, "materials": available,
            "mentions": [{"id": psych_names[name], "name": name, "levels": levels}
                         for name, levels in mentions.items()],
            "unverified_baseDesc2": secondary, "display_ref": source.ref(INFOBOX, "generateAmplify.baseDesc")}


def register_links(registry, source, owner, recommended, amp):
    for role in recommended:
        title = role["source_ref"]["source"]
        key = registry.register(entity_id("character", role["id"]), role["name"], "character", title,
                                source.sources[title], scope="official")
        registry.link(key, "recommends", owner, source_ref=role["source_ref"])
    for field, predicate, kind in (("mentions", "mentions_psychube", "psychube"),
                                   ("materials", "refine_material", "amplification_material")):
        for other in amp[field]:
            title = f"Data:Psych/{other['id']}.json"
            key = registry.register(entity_id("psych", other["id"]), other["name"], kind, title,
                                    source.sources[title])
            if field == "mentions":
                refs = [amp["effects"][level - 1]["source_ref"] for level in other["levels"]]
                registry.link(owner, predicate, key, levels=other["levels"], source_refs=refs)
            else:
                registry.link(owner, predicate, key, via=other["via"],
                              **{k: v for k, v in other.items() if k.endswith("_ref")})


def artwork(source, data, title):
    icon = data["icon"]
    specs = [("psychube_cover", "心相立绘", f"Equipment_suit-{icon}.png"),
             ("item_icon", "心相图标", f"Equipment_icon-{icon}.png")]
    specs.extend(("psychube_gallery", f"画廊尺寸 {i}", f"Handbook_equip{i}-{icon}{i}.png") for i in range(1, 5))
    node = {"title": data["name"], "data": {"psych_id": data["id"]},
            "source_refs": [source.ref(title, "$.icon"), source.ref(INFOBOX, "generateExtraImg")]}
    return with_media(source, title, node, [asset(filename, role, label) for role, label, filename in specs])
