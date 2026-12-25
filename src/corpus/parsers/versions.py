"""Parse the literal version roster. A roster entry is evidence of inclusion only."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from ..core.temporal import game_version
from .lua import tokens


VERSION = "模块:Version"


@dataclass(frozen=True)
class Version:
    raw: str
    code: str
    dates: tuple[str, ...]
    themes: tuple[str, ...]
    characters: tuple[str, ...]
    psychubes: tuple[str, ...]
    line: int


@lru_cache(maxsize=2)
def parse_versions(lua: str) -> tuple[Version, ...]:
    """Accept only return { { ['编号']='…', ['角色']={'…', ...}, ... }, ... }."""
    parts = iter(tokens(lua))
    current, offset = next(parts, (None, len(lua)))

    def fail(message):
        raise ValueError(f"{VERSION} 第 {lua.count(chr(10), 0, offset) + 1} 行{message}")

    def take(expected=None):
        nonlocal current, offset
        if current is None or expected is not None and expected != current:
            fail(f"预期 {expected}，读到 {current}")
        value = current
        current, offset = next(parts, (None, len(lua)))
        return value

    def literal():
        if current is None or not current.startswith('"') or "\\" in current:
            fail("需要静态字符串")
        return take()[1:-1]

    def table(read):
        items = []
        take("{")
        while current != "}":
            items.append(read())
            if current != "}":
                if current not in (",", ";"):
                    fail("缺少分隔符")
                take()
        take("}")
        return tuple(items)

    def field():
        take("[")
        key = literal()
        take("]")
        take("=")
        return key, literal() if key == "编号" else table(literal)

    def row():
        line = lua.count("\n", 0, offset) + 1
        pairs = table(field)
        data = dict(pairs)
        if len(pairs) != len(data):
            fail("版本表字段重复")
        code = game_version(data.get("编号"))["value"]
        if not code or code in seen:
            fail(f"版本编号无法识别或重复 {data.get('编号')}")
        seen.add(code)
        return Version(data["编号"], code, data.get("日期", ()), data.get("主题", ()),
                       data.get("角色", ()), data.get("心相", ()), line)

    seen = set()
    take("return")
    result = table(row)
    if current == ";":
        take()
    if current is not None or not result:
        fail("需要一张非空静态版本表")
    return result


def membership(versions, domain, name):
    field = {"character": "characters", "psychube": "psychubes"}[domain]
    matches = [v.code for v in versions if name in getattr(v, field)]
    return {"value": matches[0] if len(matches) == 1 else None, "candidates": matches,
            "status": "ok" if len(matches) == 1 else "ambiguous" if matches else "missing"}
