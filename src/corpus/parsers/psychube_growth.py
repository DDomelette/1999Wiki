"""Cross-check Equip/Infobox against both growth tables and retain exact per-level costs."""
from __future__ import annotations

import re
from decimal import Decimal

from .effects import plain
from .lua import tokens
from .psychube import INFOBOX


EFFECTIVENESS = "Data:Equip effectiveness.json"
COST = "Data:Equip strengthen cost.json"
ATTRIBUTES = "Data:Character attribute.json"
KEY_MAP = "模块:Util/KeyMap"
BASE = ("atk", "hp", "def", "mdef")
ALIASES = {"atk": "attack", "def": "defense", "mdef": "mdefense"}


def growth_rules(lua):
    """Only the verified literal formulas are supported. Never evaluate Lua."""
    words = tokens(lua)
    text = " ".join(word for word, _ in words)
    refs = {}
    for key, expression in {
        "rate": 'rate = equip_effectiveness [ level ] [ "ssr" ]',
        "stat": 'math . floor ( level_data [ stats ] * rate / 100 )',
        "cost": 'exp_table = equip_strengthen_cost [ rare ] [ level ]',
        "currency": 'math . floor ( exp_table [ "exp" ] * exp_table [ "scoreCost" ] / 1000 )',
        "bonus": 'local stats_val = data [ stats ] / 10',
        "range": 'for level = break_level [ i ] + 1 , break_level [ i + 1 ] do',
        "feed": 'exp = exp_map [ json_data [ "isExpEquip" ] ] [ rare ]',
    }.items():
        pattern = expression.split()
        matches = [i for i, (w, _) in enumerate(words) if w == pattern[0]
                   and [p[0] for p in words[i:i + len(pattern)]] == pattern]
        if len(matches) != 1:
            raise ValueError(f"{INFOBOX} 的 {key} 计算规则需要复核")
        index = matches[0]
        end = index + len(pattern)
        if end < len(words) and words[end][0] in {"+", "-", "*", "/", "%", "^", "and", "or"}:
            raise ValueError(f"{INFOBOX} 的 {key} 计算规则出现额外运算")
        refs[key] = lua.count("\n", 0, words[index][1]) + 1
    levels = re.search(r"local break_level = \{ ([\d, ]+) \}", text)
    exp = re.search(r"local exp_map = \{ \[ 0 \] = \{ ([^{}]+) \}", text)
    if not levels or not exp or not re.fullmatch(r"(?:\[ \d+ \] = \d+ ,? *)+", exp[1]):
        raise ValueError("无法解析心相等级或印刻经验配置")
    bounds = [int(n) for n in levels[1].split(",") if n.strip()]
    feed = {int(k): int(v) for k, v in re.findall(r"\[ (\d+) \] = (\d+)", exp[1])}
    if len(feed) != exp[1].count("[") or text.count("local exp_map =") != 1:
        raise ValueError("印刻经验配置重复")
    if (not bounds or bounds[0] != 0 or bounds != sorted(set(bounds))
            or text.count("local break_level =") != 1):
        raise ValueError("升维等级区间不连续")
    return {"levels": bounds, "feed_exp": feed, "module_lines": refs}


def attribute_labels(source, keys):
    data = source.record(ATTRIBUTES)
    aliases = source.record(KEY_MAP, wiki=True)
    result = {}
    for key in keys:
        target = ALIASES.get(key, key)
        if key != target and f"stats_map['{key}'] or stats_map['{target}']" not in aliases:
            raise ValueError(f"属性别名变化 {key}")
        matches = [(k, v) for k, v in data.items() if v["attrType"] == target]
        if len(matches) != 1:
            raise ValueError(f"无法唯一定位属性 {key}")
        field, row = matches[0]
        result[key] = {"name": row["name"], "source_ref": source.ref(ATTRIBUTES, f'$["{field}"].name'),
                       "attribute_id": int(field), "record_ref": source.ref(ATTRIBUTES, f'$["{field}"]'),
                       "description": plain(row.get("desc")), "raw": row}
    return result


def growth(source, data, title, rules, ascensions):
    identifier, rare = data["id"], data["rare"]
    base = data["equip_strengthen"]
    bounds = rules["levels"]
    rates = source.record(EFFECTIVENESS)
    costs = source.record(COST)[str(rare)]
    if (base["strengthType"] != data["strengthType"] or bounds[1:-1] != [s["level"] for s in ascensions]
            or len(costs) != bounds[-1] or len(rates) != bounds[-1]):
        raise ValueError(f"心相强化表与升维配置不一致 {identifier}")

    bonuses = []
    extra = data.get("equip_break_attr") or []
    if extra and len(extra) != len(bounds) - 1:
        raise ValueError(f"心相额外属性阶段不完整 {identifier}")
    for index, row in enumerate(extra):
        if (row["id"], row["breakLevel"]) != (identifier, index):
            raise ValueError(f"心相额外属性阶段不匹配 {identifier}")
        values = {k: v / 10 for k, v in row.items() if k not in ("id", "breakLevel") and v}
        if len(values) != 1 or bonuses and values.keys() != bonuses[0]["percent"].keys():
            raise ValueError(f"额外属性与模块单一属性规则不符 {identifier}")
        bonuses.append({"stage": index, "from_level": bounds[index] + 1, "to_level": bounds[index + 1],
                        "percent": values, "source_ref": source.ref(title, f"$.equip_break_attr[{index}]")})
    keys = [*BASE, *(bonuses[0]["percent"] if bonuses else {})]
    levels, exp, coins = [], 0, 0
    for level, row in enumerate(costs, 1):
        rate = rates[str(level)]["ssr"]
        # attributeRate is in thousandths. Avoid losing one point at integer boundaries.
        if row["level"] != level or Decimal(str(rate)) * 10 != row["attributeRate"]:
            raise ValueError(f"心相 {identifier} 等级 {level} 的属性倍率不一致")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("exp", "scoreCost", "attributeRate")):
            raise ValueError(f"心相 {identifier} 等级 {level} 数据异常")
        price = row["exp"] * row["scoreCost"] // 1000
        exp += row["exp"]
        coins += price
        levels.append({
            "level": level, "rate_per_mille": row["attributeRate"],
            "base": {key: base[key] * row["attributeRate"] // 1000 for key in BASE},
            "exp": row["exp"], "coins": price, "total_exp": exp, "total_coins": coins,
            "cost_ref": source.ref(COST, f'$["{rare}"][{level - 1}]'),
            "rate_ref": source.ref(EFFECTIVENESS, f'$["{level}"].ssr'),
        })
    return {"attributes": attribute_labels(source, keys), "levels": levels, "bonus_ranges": bonuses,
            "base_ref": source.ref(title, "$.equip_strengthen"), "feed_exp": rules["feed_exp"][rare],
            "feed_ref": source.ref(INFOBOX, f"exp_map[0][{rare}]"), "module_lines": rules["module_lines"]}
