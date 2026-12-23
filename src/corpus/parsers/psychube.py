"""Read the static psychube ascension rules from a Huiji snapshot without running Lua."""
from __future__ import annotations

import hashlib
import re

from .material import resolve_material


INFOBOX = "模块:Equip/Infobox"
LIST = "模块:Equip/List"
PSYCH_MAP = "Data:Psych/map.json"
WIKI_PAGES = {INFOBOX, LIST}

# Tokenize only the literal subset needed here. Ignore comments, keep strings opaque
# and retain line numbers so the reader can verify a field in the exact revision.
_TOKEN = re.compile(
    r"(?P<comment>--(?:\[(?P<c>=*)\[.*?\](?P=c)\]|[^\n]*))"
    r"|\[(?P<s>=*)\[.*?\](?P=s)\]"
    r"""|(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"|\w+|\.\.|==|\S", re.S,
)


def _tokens(lua):
    result = []
    for token in _TOKEN.finditer(lua):
        if token["comment"] is not None:
            continue
        value = token[0]
        if token["string"]:
            value = '"' + value[1:-1] + '"'
        result.append((value, token.start()))
    return result


def _unique(tokens, pattern):
    """Each fragment must have a single unambiguous location in the module."""
    words = pattern.split()
    matches = [i for i in range(len(tokens) - len(words) + 1)
               if all(w == "*" or w == tokens[i + j][0] for j, w in enumerate(words))]
    if len(matches) != 1:
        raise ValueError(f"无法唯一定位心相规则 {pattern}")
    return matches[0]


def _module(source, title):
    text = source.record(title, wiki=True)
    if not text or hashlib.sha256(text.encode("utf-8")).hexdigest() != source.sources[title]["content_sha256"]:
        raise ValueError(f"模块缺失或内容与修订摘要不一致 {title}")
    return text


def parse_material_map(lua):
    """Accept only a rarity-indexed array of literal level/cost/scoreCost records."""
    tokens = _tokens(lua)
    pos = _unique(tokens, "local material_map = {") + 4
    loop = _unique(tokens, "ipairs ( material_map [ rare ] )")
    if sum(token == "material_map" for token, _ in tokens) != 2:
        raise ValueError("升维配置存在额外引用，需要核对是否动态修改")
    _unique(tokens, 'generateItemLink ( data [ "cost" ] )')
    currency = _unique(tokens, 'generateItemLink ( * .. data [ "scoreCost" ] )') + 2
    prefix, offset = tokens[currency]
    if not re.fullmatch(r'"\d+#\d+#"', prefix):
        raise ValueError("无法识别升维货币的物品编码")
    currency_line = lua.count("\n", 0, offset) + 1

    def take(pattern):
        nonlocal pos
        if pos >= len(tokens) or not re.fullmatch(pattern, tokens[pos][0]):
            line = lua.count("\n", 0, tokens[pos][1] if pos < len(tokens) else len(lua)) + 1
            raise ValueError(f"无法解析 {INFOBOX} 第 {line} 行的 material_map，预期 {pattern}")
        pos += 1
        return tokens[pos - 1][0]

    def more():
        nonlocal pos
        if pos < len(tokens) and tokens[pos][0] == "}":
            pos += 1
            return False
        return True

    def separator():
        if pos < len(tokens) and tokens[pos][0] != "}":
            take("[,;]")

    rules = {}
    while more():
        take(r"\[")
        rarity = int(take(r"\d+"))
        if rarity in rules:
            raise ValueError(f"升维规则稀有度重复 {rarity}")
        take(r"\]")
        take("=")
        take(r"\{")
        stages = rules[rarity] = []
        while more():
            take(r"\{")
            row = {"line": lua.count("\n", 0, tokens[pos - 1][1]) + 1}
            while more():
                take(r"\[")
                key = take(r'"(?:level|cost|scoreCost)"')[1:-1]
                if key in row:
                    raise ValueError(f"升维字段重复 {key}")
                take(r"\]")
                take("=")
                row[key] = take(r'"\d+#\d+#\d+"')[1:-1] if key == "cost" else int(take(r"\d+"))
                separator()
            if not {"level", "cost", "scoreCost"} <= row.keys():
                raise ValueError(f"升维配置缺少字段，模块第 {row['line']} 行")
            if row["level"] <= (stages[-1]["level"] if stages else 0):
                raise ValueError("升维等级重复或顺序异常")
            stages.append(row)
            separator()
        if not stages:
            raise ValueError(f"稀有度 {rarity} 缺少升维配置")
        separator()
    if not rules:
        raise ValueError("升维配置表为空")
    guard = 'if json_data [ "isExpEquip" ] == 0 and json_data [ "isSpRefine" ] == 0 then'.split()
    if [token for token, _ in tokens[pos:loop][:len(guard)]] != guard:
        raise ValueError("升维素材的适用条件发生变化，需要复核分类")
    return rules, prefix[1:-1], currency_line


def load_ascension_rules(source):
    """Read once per snapshot. Use the raw rare key, never a display star count."""
    lua = _module(source, INFOBOX)
    rules, prefix, currency_line = parse_material_map(lua)
    result = {}
    for rarity, stages in rules.items():
        result[rarity] = []
        for index, row in enumerate(stages, 1):
            path = f"material_map[{rarity}][{index}]"
            materials = []
            for key, code in (("cost", row["cost"]), ("scoreCost", prefix + str(row["scoreCost"]))):
                item = resolve_material(source, code)
                if not item or not item["name"]:
                    raise ValueError(f"无法核验升维材料 {path}.{key} {code}")
                item["cost_ref"] = source.ref(INFOBOX, f"{path}.{key}")
                if key == "scoreCost":
                    item["currency_ref"] = source.ref(INFOBOX, f"generateItemLink@L{currency_line}")
                materials.append(item)
            result[rarity].append({
                "level": row["level"], "materials": materials, "module_line": row["line"],
                "source_ref": source.ref(INFOBOX, f"{path}.level"),
            })
    return result


def review_ascension(source):
    """Join the indexed pages to shared rules. Keep non-equipment out of the cost totals."""
    rules = load_ascension_rules(source)
    tokens = _tokens(_module(source, LIST))
    limit = tokens[_unique(tokens, "if id < * then") + 3][0]
    if not limit.isdecimal():
        raise ValueError("心相列表的收录条件无法识别")
    pages = [INFOBOX, LIST, PSYCH_MAP]
    for stages in rules.values():
        for stage in stages:
            pages.extend(item["source_ref"]["source"] for item in stage["materials"])
    identifiers = (source.record(PSYCH_MAP) or {}).get("list")
    if not isinstance(identifiers, list) or not identifiers or not all(type(i) is int for i in identifiers):
        raise ValueError(f"心相索引缺失或格式异常 {PSYCH_MAP}")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"心相索引包含重复编号 {PSYCH_MAP}")
    records = []
    for identifier in identifiers:
        title = f"Data:Psych/{identifier}.json"
        data = source.record(title)
        if not data or data.get("id") != identifier:
            raise ValueError(f"心相索引与数据页不一致 {title}")
        pages.append(title)
        exp, refine, rare = data.get("isExpEquip"), data.get("isSpRefine"), data.get("rare")
        if identifier >= int(limit):
            kind = "outside_list"
        elif (exp, refine) == (1, 0):
            kind = "experience_material"
        elif (exp, refine) == (0, 1):
            kind = "amplification_material"
        elif (exp, refine) == (0, 0) and rare in rules:
            kind = "psychube"
        else:
            raise ValueError(f"心相分类或升维配置待核对 {title}")
        records.append({"id": identifier, "name": data["name"], "kind": kind,
                        "rare": rare, "isExpEquip": exp, "isSpRefine": refine,
                        "rule_key": str(rare) if kind == "psychube" else None,
                        "source_ref": source.ref(title, "$")})
    fields = ("file", "line", "site", "page_id", "revision", "revision_timestamp", "fetched_at", "content_sha256")
    return {
        "source_snapshot": source.root.name,
        "list_id_limit_exclusive": int(limit),
        "rules": {str(k): v for k, v in rules.items()}, "records": records,
        "sources": {title: {k: source.sources[title][k] for k in fields} for title in dict.fromkeys(pages)},
    }
