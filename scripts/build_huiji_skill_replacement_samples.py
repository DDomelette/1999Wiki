"""Export review samples of Huiji skill replacement chunks from a local snapshot."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_huiji_character_document import MODULE, CharacterDocument, Snapshot, fields
from src.huiji_rag.source import resolve_raw_snapshot


SAMPLES = {
    "槲寄生": ("基础", "常规三阶咒语，第 2 栏在不同塑造等级分次更新"),
    "红弩箭": ("基础", "普通神秘术与至终的仪式各自随塑造更新"),
    "APPLe": ("基础", "普通三阶咒语和仪式的替换范围可单独核对"),
    "伊索尔德": ("中等", "燃烧，同一塑造等级同时更新普通技能栏和至终的仪式"),
    "曲娘": ("中等", "酒浆与额外行动，塑造会改变酒浆消耗上限和概率"),
    "露西": ("中等", "电能与升华，升华字段直接记录原卡与升华卡的编号"),
    "诺谛卡": ("复杂", "薪血，洞悉后整套配置切换、同阶二选一、仪式随塑造升级"),
    "灰调蓝": ("复杂", "电能，一张主卡与两个同阶分支，通过原卡的选项编号校验"),
    "告死鸟": ("复杂", "电能，技能改名，卡牌效果与关联状态一同记录"),
    "小瑞安侬": ("复杂", "百灵百验，升华字段直接记录原卡与升华卡的编号"),
}
SAMPLE_SETS = {
    "mechanism": ("诺谛卡", "伊索尔德", "灰调蓝", "告死鸟", "小瑞安侬"),
    "mixed": tuple(SAMPLES),
}
SCHEMA = "huiji-skill-replacement-chunk-sample/v1"


@dataclass(frozen=True)
class CardRef:
    skill_id: int
    field_path: str
    slot: int | None = None
    branch: int | None = None
    previous_skill_id: int | None = None


@dataclass(frozen=True)
class Replacement:
    key: str
    title: str
    scope: str
    condition: dict
    cards: tuple[CardRef, ...]
    condition_path: str | None = None


def portrait_cards(value, path, slot):
    cards = []
    for branch, group in enumerate(fields(value, ",")):
        for token in fields(group, "|"):
            before, separator, after = token.partition("#")
            skill_id = int(after if separator else before)
            if skill_id:
                cards.append(CardRef(skill_id, path, slot, branch if slot is not None else None,
                                     int(before) if separator else None))
    return tuple(cards)


def active_cards(value, path):
    cards = []
    for code in fields(value):
        slot, _, groups = code.partition("#")
        for branch, group in enumerate(fields(groups, ",")):
            cards.extend(CardRef(int(token), path, int(slot), branch) for token in fields(group, "#") if int(token))
    return tuple(cards)


def replacements(character):
    role = character.role
    if insight := role.get("character_rank_replace"):
        # The snapshot's Infobox unlocks this replacement configuration at Insight II.
        cards = active_cards(insight["skill"], "$.character_rank_replace.skill")
        cards += portrait_cards(insight.get("exSkill"), "$.character_rank_replace.exSkill", None)
        yield Replacement("insight-2", "洞悉 2 · 整套技能配置", "skill_configuration",
                          {"insight_level": 2}, cards)

    fields_by_slot = (("skillGroup1", 1), ("skillGroup2", 2), ("skillEx", None))
    for index, stage in enumerate(role.get("skill_ex_level") or []):
        level = stage["skillLevel"]
        path = f"$.skill_ex_level[{index}]"
        for field_name, slot in fields_by_slot:
            cards = portrait_cards(stage.get(field_name), f"{path}.{field_name}", slot)
            if not cards:
                continue
            condition = {"portrait_level": level}
            if insight:
                condition["insight_level"] = 2
            yield Replacement(f"portrait-{level}-{field_name}", f"塑造 {level} · {slot_name(slot)}",
                              "active_slot" if slot is not None else "ultimate", condition, cards,
                              f"{path}.skillLevel")

    if upgrades := role.get("hero_upgrade_breaklevel"):
        base = {card.skill_id: card for card in active_cards(role.get("activeSkill"), "$.activeSkill")}
        base.update({card.skill_id: card for card in portrait_cards(role.get("exSkill"), "$.exSkill", None)})
        cards = []
        for key, row in upgrades.items():
            before = int(row["skillId"])
            old_card = base[before]
            cards.append(CardRef(int(row["upgradeSkillId"]), f'$.hero_upgrade_breaklevel["{key}"]',
                                 old_card.slot, old_card.branch, before))
        yield Replacement("ascension", "升华 · 技能替换", "listed_skills", {"ascension": True}, tuple(cards))


def slot_name(slot):
    return f"第 {slot} 栏神秘术" if slot is not None else "至终的仪式"


def condition_label(condition):
    labels = []
    if insight := condition.get("insight_level"):
        labels.append(f"洞悉 {insight} 后")
    if portrait := condition.get("portrait_level"):
        labels.append(f"塑造 {portrait}")
    if condition.get("ascension"):
        labels.append("升华后")
    return " · ".join(labels)


def source_refs(character, refs):
    result = {}
    for ref in refs:
        key = ref["source"], ref["path"]
        if key not in result:
            source = character.src.sources[ref["source"]]
            result[key] = {**ref, "revision": source["revision"], "url": source["url"]}
    return list(result.values())


def card_for_replacement(character, card, event, node, base_nodes, has_choices, parent_id):
    data = node["data"]
    effects = [item for item in node["entries"]
               if item.get("kind") == "skill_effect" or item["title"] == "神秘术附注"]
    if not effects or not effects[0]["text"]:
        raise ValueError(f"{character.name} 的技能 {card.skill_id} 缺少效果正文")
    rank = data["rank"]
    display_rank = f" · {rank} 阶" if card.slot is not None else ""
    title = f"{character.name} · {event.title} · {data['skill_name']}{display_rank}"
    card_label = f"{slot_name(card.slot)} · {data['skill_name']}{display_rank}"
    if has_choices:
        card_label += f" · 可选分支 {card.branch}" if card.branch else " · 主卡"
    lines = [f"{character.name} · {condition_label(event.condition)} · {card_label}", effects[0]["text"]]
    refs = list(node["source_refs"])
    if event.condition_path:
        refs.append(character.char_ref(event.condition_path))
    if event.condition.get("insight_level"):
        refs.append(character.src.ref(MODULE, "generateInsightEffect"))
    fields_data = {
        "replacement_scope": event.scope,
        "condition": event.condition,
        "slot": card.slot,
        "branch": card.branch,
        "rank": rank if card.slot is not None else None,
        "source_skill_rank": rank,
        "skill_id": card.skill_id,
    }
    if card.previous_skill_id is not None:
        previous = base_nodes[card.previous_skill_id]
        fields_data["previous_skill_id"] = card.previous_skill_id
        refs.extend(previous["source_refs"])
        if event.condition.get("ascension"):
            refs.append(character.char_ref("$.activeSkill" if card.slot is not None else "$.exSkill"))
        if previous["title"] != data["skill_name"]:
            lines.insert(1, f"该阶段由「{previous['title']}」升级为「{data['skill_name']}」。")
    for index, effect in enumerate(effects):
        refs.extend(effect["source_refs"])
        if index:
            lines.append(effect["text"])
        for group in effect.get("entries", []):
            for note in group.get("entries", []):
                lines.append(f"【{note['title']}】{note['text']}")
                refs.extend(note["source_refs"])
    if choices := data.get("choice_ids"):
        fields_data["choice_skill_ids"] = choices
        skill_ref = node["source_refs"][1]
        refs.append(character.src.ref(skill_ref["source"], f"{skill_ref['path']}.fight_card_choice"))
    text = "\n".join(lines)
    return {
        "schema": SCHEMA, "source_snapshot": character.src.root.name,
        "child_id": f"{parent_id}/{card.skill_id}", "parent_id": parent_id,
        "entity_id": character.id, "entity_name": character.name, "title": title,
        "text": text, "search_text": text,
        "source_fields": fields_data, "source_refs": source_refs(character, refs),
    }


def build_event(character, event):
    parent_id = f"character/{character.id}/skill-replacement/{event.key}"
    nodes = {card.skill_id: character.skill(str(card.skill_id), character.char_ref(card.field_path),
                                          embedded=event.condition_path is None)
             for card in event.cards}
    if len(nodes) != len(event.cards):
        raise ValueError(f"{character.name} {event.title} 的技能编号重复")
    previous = {card.previous_skill_id: character.skill(str(card.previous_skill_id), character.char_ref(card.field_path))
                for card in event.cards if card.previous_skill_id is not None}
    positions = {(card.slot, card.branch, nodes[card.skill_id]["data"]["rank"]): card.skill_id
                 for card in event.cards}
    if len(positions) != len(nodes):
        raise ValueError(f"{character.name} {event.title} 的栏位、分支或阶数重叠")
    for card in event.cards:
        data = nodes[card.skill_id]["data"]
        for branch, choice in enumerate(data.get("choice_ids", []), 1):
            if positions.get((card.slot, branch, data["rank"])) != choice:
                raise ValueError(f"{character.name} {event.title} 的同阶选项 {choice} 与技能配置不一致")

    choice_slots = {card.slot for card in event.cards if card.branch}
    children = [card_for_replacement(character, card, event, nodes[card.skill_id], previous,
                                     card.slot in choice_slots, parent_id) for card in event.cards]
    groups = {}
    for card in event.cards:
        groups.setdefault(card.slot, {})[card.branch] = nodes[card.skill_id]["data"]["skill_name"]
    lines = [f"{character.name} · {condition_label(event.condition)}"]
    for slot, skills in groups.items():
        main = skills[0 if slot is not None else None]
        choices = [name for branch, name in skills.items() if branch]
        line = f"{slot_name(slot)}采用「{main}」。"
        if choices:
            line += "可选分支为" + "、".join(f"「{name}」" for name in choices) + "。"
        lines.append(line)
    refs = [character.char_ref(card.field_path) for card in event.cards]
    if event.condition_path:
        refs.append(character.char_ref(event.condition_path))
    if event.condition.get("insight_level"):
        refs.append(character.src.ref(MODULE, "generateInsightEffect"))
    title = f"{character.name} · {event.title}"
    text = "\n".join(lines)
    parent = {
        "schema": SCHEMA, "source_snapshot": character.src.root.name,
        "parent_id": parent_id, "entity_id": character.id, "entity_name": character.name,
        "title": title, "text": text, "search_text": text,
        "child_ids": [child["child_id"] for child in children],
        "source_fields": {"replacement_scope": event.scope, "condition": event.condition,
                          "slots": [slot for slot in groups if slot is not None],
                          "includes_ultimate": None in groups},
        "source_refs": source_refs(character, refs),
    }
    return parent, children


def markdown(name, snapshot, groups):
    complexity, focus = SAMPLES[name]
    lines = [f"# {name} · 神秘术替换切片", "", f"快照 `{snapshot}`。{complexity}样本，{focus}。", ""]
    for parent, children in groups:
        lines.extend([f"## {parent['title']}", "", parent["text"], ""])
        for ref in parent["source_refs"]:
            lines.append(f"- `{ref['source']}` `{ref['path']}` · 修订 `{ref['revision']}`")
        lines.append("")
        for child in children:
            data = child["source_fields"]
            body = re.sub(r"(?<=[\w%】）)])\*(?=[+-]?\d)", r"\\*", child["text"])
            lines.extend([f"### {child['title']}", "", body, ""])
            identifiers = f"技能编号 `{data['skill_id']}`"
            if "previous_skill_id" in data:
                identifiers += f" · 原编号 `{data['previous_skill_id']}`"
            lines.extend([f"{identifiers}。", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sample-set", choices=SAMPLE_SETS, default="mechanism",
                        help="mechanism 为五位机制角色，mixed 为十位、按切片结构复杂度抽样")
    args = parser.parse_args()
    sample_names = SAMPLE_SETS[args.sample_set]
    snapshot = Snapshot(resolve_raw_snapshot(args.raw_root), sample_names)
    output = {}
    index = ["# 神秘术替换切片样本", "", f"快照 `{snapshot.root.name}`。", "",
             "每个父块对应一个生效条件和替换范围，每个子块对应一张配置内的具体卡牌。",
             "`text` 和 `search_text` 提供问答文本。`source_fields` 和 `source_refs` 用于关联与回查。",
             "父块描述该阶段提供的卡牌配置，配置中可以沿用已有卡牌。复杂度按本次切片核对难度分组。", "",
             "| 复杂度 | 角色 | 核对重点 | 父块 | 卡牌子块 |", "| --- | --- | --- | ---: | ---: |"]
    parents, children = [], []
    for name in sample_names:
        complexity, focus = SAMPLES[name]
        character = CharacterDocument(snapshot.for_character(), name)
        character.src.record(MODULE, wiki=True)
        groups = [build_event(character, item) for item in replacements(character)]
        char_children = [child for _, cards in groups for child in cards]
        parents.extend(parent for parent, _ in groups)
        children.extend(char_children)
        file = f"{character.id}-{name}.md"
        output[file] = markdown(name, snapshot.root.name, groups)
        index.append(f"| {complexity} | [{name}]({file}) | {focus} | {len(groups)} | {len(char_children)} |")
    index.extend(["", "[父块 JSONL](parents.jsonl) · [卡牌子块 JSONL](children.jsonl)", ""])
    output["README.md"] = "\n".join(index)
    for name, rows in (("parents.jsonl", parents), ("children.jsonl", children)):
        output[name] = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, contents in output.items():
        (args.output_dir / name).write_text(contents, encoding="utf-8")
    print(f"{len(sample_names)} 个角色，{len(parents)} 个父块，{len(children)} 个子块。{args.output_dir.resolve()}")


if __name__ == "__main__":
    main()
