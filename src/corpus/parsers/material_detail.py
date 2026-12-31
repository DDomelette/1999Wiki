"""Read item source, box, recipe and engraving rules without executing site code."""
from __future__ import annotations

import re

from .effects import fields
from .lua import tokens
from .material import resolve_material
from .material_catalog import ITEM_INFOBOX, item_key
from .psychube import INFOBOX
from ..core.registry import entity_id


JUMP = "Data:Jump.json"
EPISODES = "Data:Episode/map.json"
PROBABILITY = "模板:Tag-概率"


def source_rows(src, title, data):
    """Only the second token is a tag. In particular, #0 is a real label."""
    if not data.get("sources"):
        return
    lua = src.record(ITEM_INFOBOX, wiki=True)
    if not all(rule in lua for rule in ("mw.text.split(sources, '|')", "jump[tonumber(source_split[1])]",
                                        "target['param']:sub(3)", "Tag-概率|")):
        raise ValueError("物品跳转规则需要复核")
    jumps = src.record(JUMP)
    for position, raw in enumerate(fields(data["sources"])):
        match = re.fullmatch(r"(\d+)(?:#(\d+))?", raw)
        if not match or not (target := jumps.get(match[1])) or not target.get("name"):
            raise ValueError(f"来源跳转需要复核 {title} {raw}")
        code, probability = match.groups()
        refs = [src.ref(title, "$.sources"), src.ref(ITEM_INFOBOX, "generateSourceInfo"),
                src.ref(JUMP, f'$["{code}"]')]
        row = {"raw": raw, "index": position, "jump_id": int(code), "target": target,
               "entity_id": entity_id("jump", int(code))}
        param = target.get("param", "")
        if param.startswith("4#"):
            episode = param[2:]
            stage = src.record(EPISODES)["id"].get(episode)
            if not stage or not episode.isdecimal():
                raise ValueError(f"缺少关卡编号 {title} {raw}")
            number, _, tag = stage.partition("/")
            row.update(episode_id=int(episode), stage=number, stage_tag=tag or None)
            refs.append(src.ref(EPISODES, f'$.id["{episode}"]'))
        if probability is not None:
            template = src.record(PROBABILITY, wiki=True) or ""
            labels = re.findall(r"(?m)^\s*\|\s*(\d+)\s*=\s*([^|\r\n{}]+)", template)
            matches = [value.strip() for key, value in labels if key == probability]
            if len(matches) != 1 or not matches[0]:
                raise ValueError(f"未确认的来源标签 {raw}")
            row.update(probability_code=int(probability), probability_label=matches[0])
            refs.append(src.ref(PROBABILITY, f"#switch[{probability}]"))
        yield row, refs


def box_contents(data):
    """Support simple item stacks only. Keep the selectable items under the container."""
    effect = data.get("effect") or ""
    if not effect:
        return []
    parts = fields(effect)
    if (data.get("subType") in (17, 52, 71, 79) or data.get("heroRares")
            or any(not re.fullmatch(r"[12]#\d+#\d+", code) for code in parts)):
        raise ValueError(f"匣子内容规则需要复核 {data['name']}")
    return parts


def recipes(src, rows, selected):
    """Resolve direct inputs and outputs once, including uses outside the sample selection."""
    seen = set()
    for owner in rows:
        if owner["kind"] != "item" or owner["status"] != "candidate":
            continue
        title = owner["data_page"]
        data = src.record(title)
        for i, formula in enumerate(data.get("formula") or []):
            if not formula.get("costMaterial"):  # Production timers are not crafting recipes.
                continue
            inputs = [(field, pos, code) for field in ("costMaterial", "costScore")
                      for pos, code in enumerate(fields(formula.get(field)))]
            if owner["entity_id"] not in selected and not any(
                    "item:" + code.rsplit("#", 1)[0].replace("#", "/") in selected for _, _, code in inputs):
                continue
            key = entity_id("recipe", formula["id"])
            if key in seen:
                raise ValueError(f"配方编号重复 {key}")
            seen.add(key)
            path = f"$.formula[{i}]"

            def stack(field, pos, code):
                item = resolve_material(src, code)
                if not item or not item["name"] or not item["quantity"]:
                    raise ValueError(f"配方条目需要复核 {key} {code}")
                return {**item, "entity_id": entity_id("item", item["type"], item["item_id"]),
                        "field": field, "index": pos, "raw": code, "field_ref": src.ref(title, path + "." + field)}

            result = stack("produce", 0, formula["produce"])
            if result["entity_id"] != item_key(data["id"]) or result["entity_id"] != owner["entity_id"]:
                raise ValueError(f"配方产物与材料编号不一致 {key}")
            yield {"entity_id": key, "name": formula["name"], "raw": formula,
                   "source_ref": src.ref(title, path), "output": result,
                   "inputs": [stack(*part) for part in inputs]}


def engraving(src, title, data):
    """Derive both the exceptional ID and the normal experience table from Equip/Infobox."""
    if data["isSpRefine"]:
        return None
    lua = src.record(INFOBOX, wiki=True)
    body = " ".join(w for w, _ in tokens(lua))
    branch = re.search(r'if json_data \[ "id" \] == (\d+) then exp = (\d+) else '
                       r'exp = exp_map \[ json_data \[ "isExpEquip" \] \] \[ rare \] end', body)
    table = re.search(r'local exp_map = \{ (.*?) \} local break_level', body)
    if not branch or not table or 'if ( json_data [ "isSpRefine" ] or 1 ) == 0 then' not in body:
        raise ValueError("印刻经验规则需要复核")
    refs = [src.ref(title, "$.id"), src.ref(title, "$.isSpRefine")]
    if int(branch[1]) == data["id"]:
        return int(branch[2]), refs + [src.ref(INFOBOX, f"exp[id={data['id']}]")]
    kind, rare = data["isExpEquip"], data["rare"]
    groups = re.findall(r"\[ (\d+) \] = \{ ([^{}]+) \}", table[1])
    values = [int(value) for group, row in groups if int(group) == kind
              for index, value in re.findall(r"\[ (\d+) \] = (\d+)", row) if int(index) == rare]
    if len(values) != 1:
        raise ValueError(f"印刻经验需复核 {title}")
    return values[0], refs + [src.ref(title, "$.isExpEquip"), src.ref(title, "$.rare"),
                             src.ref(INFOBOX, f"exp_map[{kind}][{rare}]")]
