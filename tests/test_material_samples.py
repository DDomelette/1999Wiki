"""Independent dossiers retain unused items, raw data and evidence on both sides of a recipe."""
import json

import pytest

from scripts.build_corpus import main
from src.corpus.core.registry import Registry
from src.corpus.core.snapshot import Snapshot
from src.corpus.dossier_media import bind_document
from src.corpus.material_samples import select_samples
from src.corpus.material_sections import dossier, register_recipes
from src.corpus.parsers.material_detail import (
    EPISODES, INFOBOX, ITEM_INFOBOX, JUMP, PROBABILITY, box_contents, engraving, recipes, source_rows,
)
from src.corpus.psychube_markdown import render_material


@pytest.fixture
def src(tmp_path):
    return Snapshot(tmp_path, index_data=False)


def candidate(key, count=0):
    return {"entity_id": key, "kind": "item", "status": "candidate", "usage_count": count,
            "data_page": "Data:Item/" + key.split(":")[1] + ".json"}


def test_selection_is_union_by_typed_id():
    report = {"records": [candidate("item:1/7", 1), candidate("item:2/7"), candidate("psych:7"),
                          {"status": "missing_snapshot", "entity_id": "item:1/8"}],
              "differences": {"without_usage": ["item:2/7", "psych:7"]}}
    assert list(select_samples(report, ["item:1/7", "psych:7"], True)) == ["item:1/7", "psych:7", "item:2/7"]
    assert list(select_samples(report, [], True)) == ["item:2/7", "psych:7"]
    with pytest.raises(ValueError, match="没有这些候选"):
        select_samples(report, ["item:1/8"], True)
    report["differences"]["without_usage"].pop()
    with pytest.raises(ValueError, match="无引用列表"):
        select_samples(report, [], True)


def test_sources_resolve_stage_and_zero_tag_without_converting_to_percent(src):
    src.cache["wikitext.jsonl", ITEM_INFOBOX] = (
        "mw.text.split(sources, '|') jump[tonumber(source_split[1])] target['param']:sub(3) Tag-概率|")
    src.cache["wikitext.jsonl", PROBABILITY] = "{{#switch:\n|0=首次\n|3=概率\n}}"
    src.cache["data_pages.jsonl", EPISODES] = {"id": {"7": "1ST-07/厄险"}}
    src.cache["data_pages.jsonl", JUMP] = {"1": {"name": "来源甲", "param": "99"},
                                         "2": {"name": "关卡乙", "param": "4#7"}}
    rows = [data for data, _ in source_rows(src, "t", {"sources": "1|2#0|2#3"})]
    assert [r["raw"] for r in rows] == ["1", "2#0", "2#3"]
    assert rows[1]["stage"] == "1ST-07" and rows[1]["stage_tag"] == "厄险"
    assert rows[1]["probability_label"] == "首次" and rows[2]["probability_label"] == "概率"
    with pytest.raises(ValueError, match="未确认的来源"):
        list(source_rows(src, "t", {"sources": "2#4"}))


def test_engraving_uses_module_including_exception_and_no_amplifier_exp(src):
    src.cache["wikitext.jsonl", INFOBOX] = """
    local exp_map = { [1] = { [3] = 770 } }
    local break_level = {}
    if (json_data['isSpRefine'] or 1) == 0 then
        if json_data['id'] == 777 then -- special
            exp = 15
        else exp = exp_map[json_data['isExpEquip']][rare] end
    end"""
    data = dict(id=777, rare=3, isExpEquip=1, isSpRefine=0)
    assert engraving(src, "t", data)[0] == 15
    assert engraving(src, "t", dict(data, id=888))[0] == 770
    assert engraving(src, "t", dict(data, isSpRefine=1)) is None
    with pytest.raises(ValueError, match="印刻经验"):
        engraving(src, "t", dict(data, id=888, rare=4))


def test_reverse_recipe_is_not_a_character_use_or_a_box_drop(src):
    reg = Registry()
    rows = []
    for i, name in [(1, "原料"), (2, "产物"), (3, "匣子")]:
        row = candidate(f"item:1/{i}")
        row.update(name=name, category="荒原材料", source_type=1, subtype=19)
        rows.append(row)
        title = row["data_page"]
        src.cache["data_pages.jsonl", title] = dict(id=f"1/{i}", subType=19, name=name, icon=str(i),
                                                   rare=2, desc="正文", useDesc="用途原文")
        src.sources[title] = dict(site="test", page_id=i, revision=1, content_sha256=str(i))
    src.resources = {}
    src.cache["wikitext.jsonl", ITEM_INFOBOX] = """
    function p.generateRelateCharacter(data)
        local sub_type = data['subType']
        if not sub_type or sub_type ~= 13 then return root end
        id = id % 10000
        generateItemLink('99#' .. id)
    end"""
    src.record(rows[0]["data_page"])["boxOpen"] = "1#3"
    src.record(rows[2]["data_page"])["effect"] = "1#1#1|1#2#1"
    product = src.record(rows[1]["data_page"])
    product["formula"] = [dict(id=75, name="造形", costMaterial="1#1#20", produce="1#2#2",
                               needProductionLevel=3), dict(id=76, costMaterial="", produce="1#2#1")]
    formulas = register_recipes(src, reg, recipes(src, rows, {"item:1/1"}))
    doc = dossier(src, reg, rows[0], formulas["item:1/1"], [])
    sections = {s["key"]: s["entries"] for s in doc["sections"]}
    assert set(sections) == {"profile", "acquisition", "recipe_uses"}
    assert len(sections["acquisition"][0]["entries"][0]["entries"]) == 2
    assert [e["predicate"] for e in reg.links] == ["produces", "requires", "obtained_from", "contains", "contains"]
    assert reg.links[0]["quantity"] == 2 and reg.links[1]["quantity"] == 20
    bind_document(doc, src.media_catalog)
    md = render_material(json.loads(json.dumps(doc)))
    assert "×20" in md and "产物 ×2" in md and "暂无" not in md
    product["formula"][0]["produce"] = "1#1#2"
    with pytest.raises(ValueError, match="产物与材料编号"):
        list(recipes(src, rows, {"item:1/1"}))
    with pytest.raises(ValueError, match="匣子内容规则"):
        box_contents({"name": "未知匣子", "effect": "选择#1"})


@pytest.mark.parametrize("args", [
    ["--domain", "material"], ["--domain", "character", "--include-unreferenced"],
    ["--all", "--material-id", "item:1/1"], ["--domain", "material", "--review", "--inventory", "old"],
])
def test_samples_require_explicit_scope_and_inputs(args):
    with pytest.raises(SystemExit):
        main(["--raw-root", "in", "--output-dir", "out", *args])
