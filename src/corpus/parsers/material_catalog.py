"""Read material filters and portrait IDs from the snapshot's static Lua rules."""
import re

from .lua import tokens
from ..core.registry import entity_id


ITEM_MAP = "Data:Item/map.json"
ITEM_LIST = "模块:Item/List"
ITEM_INFOBOX = "模块:Item/Infobox"
PSYCH_CATEGORIES = {"experience_material": "心相经验材料", "amplification_material": "心相增幅材料"}


def item_key(code):
    if not isinstance(code, str) or not re.fullmatch(r"\d+/\d+", code):
        raise ValueError(f"物品编号无效 {code}")
    return entity_id("item", *map(int, code.split("/")))


def _literal_table(lua, name):
    # Tokens discard comments and normalize both kinds of Lua strings. Never evaluate Lua.
    words = [s for s, _ in tokens(lua)]
    starts = [i for i, word in enumerate(words)
              if word == name and words[i - 1:i + 3] == ["local", name, "=", "{"]]
    if len(starts) != 1:
        raise ValueError(f"无法定位物品列表规则 {name}")
    depth = 1
    body = []
    for word in words[starts[0] + 3:]:
        depth += (word == "{") - (word == "}")
        if not depth:
            return "".join(body)
        body.append(word)
    raise ValueError(f"物品列表规则未闭合 {name}")


def item_rules(lua):
    """Only the first label of each subtype is a filter, not its secondary tags."""
    table = _literal_table(lua, "item_type_map")
    row = re.compile(r'\{(-?\d+),"([^"]+)"(?:,"[^"]*")*,?\},?')
    categories = {}
    for code, label in row.findall(table):
        if label.endswith("材料"):
            if int(code) in categories:
                raise ValueError(f"物品分类重复 {code}")
            categories[int(code)] = label
    if not categories or row.sub("", table):
        raise ValueError("无法解析物品列表材料分类")
    exclusions = _literal_table(lua, "exclude_id")
    excluded = re.compile(r'"(\d+/\d+)",?')
    if excluded.sub("", exclusions):
        raise ValueError("无法解析物品列表排除规则")
    return categories, set(excluded.findall(exclusions))


def portrait_rule(lua):
    words = " ".join(word for word, _ in tokens(lua))
    body = words.partition("function p . generateRelateCharacter ( data ) ")[2].split("function ")[0]
    subtype = re.search(r'sub_type = data \[ "subType" \] .*?if not sub_type or sub_type ~ = (\d+) then', body)
    modulus = re.search(r'id = id % (\d+) ', body)
    if not subtype or not modulus or not int(modulus[1]) or 'generateItemLink ( "99#" .. id )' not in body:
        raise ValueError("造像角色映射规则需要复核")
    return int(subtype[1]), int(modulus[1])


def capture_index(plan):
    pages = {}
    for row in plan["targets"]:
        page = row.get("page")
        if not page:
            raise ValueError(f"页面清单缺少详情编号，不能按名称绑定 {row['name']}")
        code = str(page["id"])
        if page["template"] != row["template"]:
            raise ValueError(f"页面模板不一致 {code}")
        if page["template"] == "物品数据":
            key = item_key(code.replace("#", "/"))
        elif page["template"] == "心相数据" and code.isdecimal():
            key = entity_id("psych", int(code))
        else:
            raise ValueError(f"页面编号或模板不支持 {code}")
        if key in pages:
            raise ValueError(f"页面编号重复 {key}")
        pages[key] = row
    return pages
