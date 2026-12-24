"""Map explicit character and psychube facts onto the shared registry."""
from __future__ import annotations

from collections import Counter

from .core.registry import DATA, Registry, entity_id
from .parsers.psychube import INFOBOX, LIST, PSYCH_MAP


def _item(registry, sources, item):
    title = f"Data:Item/{item['type']}/{item['item_id']}.json"
    if item["source_ref"]["source"] != title:
        raise ValueError(f"物品编号与来源不一致 {title}")
    return registry.register(entity_id("item", item["type"], item["item_id"]),
                             item["name"], "item", title, sources[title])


def _character(registry, identifier, name, scope, source):
    return registry.register(entity_id("character", identifier), name, "character",
                             f"Data:Char/{identifier}.json", source, scope=scope)


def _entries(nodes, parents=()):
    for node in nodes:
        path = (*parents, node["title"])
        yield path, node
        yield from _entries(node.get("entries", ()), path)


def add_character(registry, document, actor, roster):
    identity, sources = document["character"], document["sources"]
    owner = _character(registry, identity["id"], identity["name"],
                       "official" if identity["is_online"] else "reference",
                       sources[identity["profile_sources"][0]])
    for filename, title in actor.reads:
        source = sources.get(title)
        registry.depend(owner, filename, title, source,
                        unreadable=source is None and (filename, title) in actor.offsets)

    if original := identity.get("original_character_id"):
        # A subset may contain the SP dossier alone. Register the target without exporting it.
        title = f"Data:Char/{original}.json"
        data = roster.record(title)
        if not data or data["id"] != original:
            raise ValueError(f"原版关联缺少对应角色 {title}")
        target = _character(registry, original, data["name"],
                            "official" if int(data["isOnline"]) else "reference", roster.sources[title])
        registry.link(owner, "original_character", target,
                      source_ref={"source": identity["profile_sources"][0], "path": "$.oriHeroId"})

    for section in document["sections"]:
        for labels, node in _entries(section["entries"]):
            data = node.get("data", {})
            if node.get("kind") == "psych":
                identifier = data["psych_id"]
                title = f"Data:Psych/{identifier}.json"
                raw = actor.cache[DATA, title]
                if (raw["id"] != identifier or raw["name"] != node["title"]
                        or (raw.get("isExpEquip"), raw.get("isSpRefine")) != (0, 0)):
                    raise ValueError(f"推荐对象与心相数据不符 {title}")
                target = registry.register(entity_id("psych", identifier), node["title"], "psychube",
                                           title, sources[title])
                registry.link(owner, "recommends", target, source_ref=node["source_refs"][0])
            for item in data.get("materials", ()):
                target = _item(registry, sources, item)
                registry.link(owner, "consumes", target, section=section["key"], stages=labels,
                              quantity=item["quantity"], cost_ref=node["source_refs"][0],
                              source_ref=item["source_ref"])


def psychube_registry(review):
    registry = Registry()
    sources = review["sources"]
    for record in review["records"]:
        if record["kind"] == "outside_list":
            continue
        title = record["source_ref"]["source"]
        owner = registry.register(entity_id("psych", record["id"]), record["name"], record["kind"],
                                  title, sources[title])
        for key in (title, PSYCH_MAP, LIST):
            registry.depend(owner, sources[key]["file"], key, sources[key])
        if record["rule_key"] is None:
            continue
        registry.depend(owner, sources[INFOBOX]["file"], INFOBOX, sources[INFOBOX])
        for stage in review["rules"][record["rule_key"]]:
            for item in stage["materials"]:
                target = _item(registry, sources, item)
                key = item["source_ref"]["source"]
                registry.depend(owner, DATA, key, sources[key])
                evidence = {k: v for k, v in item.items() if k.endswith("_ref")}
                registry.link(owner, "consumes", target, section="psychube-ascension",
                              level=stage["level"], quantity=item["quantity"], **evidence)
    return registry


def export_registry(registry, out):
    summary = registry.export(out)
    labels = {"character": "角色", "psychube": "心相", "item": "物品",
              "amplification_material": "增幅材料", "experience_material": "经验材料"}
    predicates = {"recommends": "推荐心相", "consumes": "消耗", "original_character": "对应原版",
                  "mentions_psychube": "增幅描述提及心相", "refine_material": "可用增幅材料"}
    counts = Counter((r.get("scope"), r["predicate"]) for r in registry.links)
    scopes = {"official": "正式角色", "reference": "未实装参考", None: "心相升维"}
    lines = ["# 实体与引用核对", "", "[实体登记](entities.jsonl) · [关系明细](links.jsonl) · "
             "[来源依赖](../audit/dependencies.json)", "",
             "同名对象按来源编号区分。数量按每个阶段的引用统计，同一物品可多次出现。"
             "推荐关系来自角色数据，不能据此判断最优搭配。", "",
             "本批登记的实体包括" + "、".join(f"{labels.get(k, k)} {v} 个" for k, v in
                 sorted(Counter(e["kind"] for e in registry.entities.values()).items())) + "。", "",
             "| 范围 | 关系 | 记录数 |", "| --- | --- | ---: |"]
    for (scope, predicate), count in counts.items():
        label = "心相" if scope is None and predicate != "consumes" else scopes.get(scope, scope)
        lines.append(f"| {label} | {predicates.get(predicate, predicate)} | {count:,} |")
    lines.extend(["", "## 物品反查", "",
                  "按用到该物品的主体编号去重。正式角色、参考角色和心相分开统计。"
                  "消耗量、具体阶段和原字段见关系明细。", "",
                  "| 物品 | 编号 | 正式角色数 | 参考角色数 | 心相数 |", "| --- | --- | ---: | ---: | ---: |"])
    usage = {}
    for row in registry.links:
        if row["predicate"] == "consumes":
            groups = usage.setdefault(row["object"], {k: set() for k in scopes})
            groups[row.get("scope")].add(row["subject"])
    for key, groups in sorted(usage.items()):
        cells = " | ".join(str(len(groups[k])) for k in scopes)
        lines.append(f"| {registry.entities[key]['name']} | `{key}` | {cells} |")
    (out / "relations/README.md").write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")
    return summary
