"""Exercise the dossier CLI without needing a downloaded wiki snapshot."""
import base64
import hashlib
import json
import re

import pytest

from scripts.build_corpus import main
from src.corpus.media_index import index_media, write_rows
from src.corpus.parsers.psychube_detail import amplification
from src.corpus.parsers.psychube_growth import growth_rules
from src.corpus.psychube_dossier import select_records
from src.corpus.psychube_markdown import render_body, render_dossier


LUA = """
local material_map = {
    [4] = { {['level']=1, ['cost']='1#40#2', ['scoreCost']=12} },
}
if json_data['isExpEquip'] == 0 and json_data['isSpRefine'] == 0 then
    for _, data in ipairs(material_map[rare]) do
        generateItemLink(data['cost'])
        generateItemLink('2#3#' .. data['scoreCost'])
    end
end
local break_level={0,1,3}
local exp_map={[0]={[4]=500,},}
exp=exp_map[json_data['isExpEquip']][rare]
rate=equip_effectiveness[level]['ssr']
math.floor(level_data[stats]*rate/100)
exp_table=equip_strengthen_cost[rare][level]
math.floor(exp_table['exp']*exp_table['scoreCost']/1000)
local stats_val=data[stats]/10
for level=break_level[i]+1,break_level[i+1] do end
"""


def snapshot(folder, *, wrong_rate=False):
    folder.mkdir()
    hero = dict(id=11, name="甲", name_en="A", rare=4, isExpEquip=0, isSpRefine=0, tag="2", desc="印象",
                icon="11", strengthType=11, skillType=11, skillName="", characterId="8", upperLimit=0,
                amplify=5, useSpRefine="13", sources="")
    hero["equip_strengthen"] = {"strengthType": 11, "atk": 100, "hp": 20, "def": 15, "mdef": 25}
    hero["equip_break_attr"] = [{"id": 11, "breakLevel": i, "hp": 10 + i} for i in range(2)]
    hero["equip_skill"] = [
        {"id": 11, "skillLv": index, "skill": 20 + index, "baseDesc2": "待验证",
         "baseDesc": '{{s|乙}}和{{s|火}}提升<span class="color-value">' + value + '</span>'}
        for index, value in enumerate(["5%", "7%"], 1)
    ]
    pages = {
        "Data:Psych/map.json": {"list": [11, 12, 13]},
        "Data:Psych/11.json": hero,
        "Data:Psych/12.json": dict(id=12, name="乙", rare=4, isExpEquip=0, isSpRefine=0),
        "Data:Psych/13.json": dict(id=13, name="增幅物品", rare=4, isExpEquip=0, isSpRefine=1, useDesc="增幅"),
        "Data:Item/1/40.json": {"id": "1/40", "name": "粉末"},
        "Data:Item/2/3.json": {"id": "2/3", "name": "利齿子儿"},
        "Data:Equip tag.json": {"2": {"name": "生命"}},
        "Data:Skill eff desc.json": {"火": {"id": 1, "type": 2, "desc": "状态解释"}},
        "Data:Skill buff desc.json": {"2": "特殊"},
        "Data:Character attribute.json": {str(i): {"attrType": key, "name": key}
                                          for i, key in enumerate(["attack", "hp", "defense", "mdefense"])},
        "Data:Char/map.json": {"id": {"7": "正式", "8": "参考"}},
        "Data:Char/7.json": dict(id=7, name="正式", isOnline=1, equipRec="11#11"),
        "Data:Char/8.json": dict(id=8, name="参考", isOnline=0, equipRec="11"),
        "Data:Equip effectiveness.json": {"1": {"ssr": 15}, "2": {"ssr": 29}, "3": {"ssr": 100}},
        "Data:Equip strengthen cost.json": {"4": [
            {"level": 1, "exp": 0, "scoreCost": 0, "attributeRate": 150},
            {"level": 2, "exp": 3, "scoreCost": 600, "attributeRate": 291 if wrong_rate else 290},
            {"level": 3, "exp": 3, "scoreCost": 600, "attributeRate": 1000},
        ]},
    }
    wiki = {
        "模块:Equip/List": "if id < 100 then end", "模块:Equip/Infobox": LUA,
        "模块:Util/KeyMap": "\n".join(f"stats_map['{a}'] or stats_map['{b}']"
                                 for a, b in [("atk", "attack"), ("def", "defense"), ("mdef", "mdefense")]),
        "模块:Version": "return { { ['编号']='3.10', ['日期']={'2025/1/1'}, ['心相']={'甲','乙'} } }",
        "甲": "{{心相数据|实装日期=}}",
        "3.10版本": "{{新增心相表格|心相名=甲乙|获取=其他}}\n{{新增心相表格|心相名=甲|获取=[[商店|兑换处]]兑换}}",
    }
    for name, entries in [("data_pages.jsonl", pages), ("wikitext.jsonl", wiki)]:
        with (folder / name).open("w", encoding="utf8") as stream:
            for title, value in entries.items():
                text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                entry = dict(title=title, site="test", pageid=title, revid=7, content=text, source_url="",
                             content_sha256=hashlib.sha256(text.encode()).hexdigest())
                print(json.dumps(entry, ensure_ascii=False), file=stream)
    cover = dict(site="test", name="Equipment_suit-11.png", title="文件:封面", mime="image/png",
                 url="https://example.org/cover.png", sha1="a" * 40)
    (folder / "resources_manifest.jsonl").write_text(json.dumps(cover), encoding="utf8")
    return ["--domain", "psychube", "--raw-root", str(folder), "--output-dir", str(folder.parent / "out")]


def test_sample_build_and_round_trip(tmp_path):
    out = tmp_path / "out"
    args = snapshot(tmp_path / "test") + ["--id", "11", "--id", "11"]
    main(args)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert manifest["selected_ids"] == [11]
    doc = json.loads((out / manifest["documents"][0]["entity"]).read_text(encoding="utf8"))
    md = (out / manifest["documents"][0]["markdown"]).read_text(encoding="utf8")
    assert render_dossier(doc) == md
    assert "3.10版本" in md and doc["time"]["release_date"]["value"] is None
    assert [r["text"] for r in doc["acquisitions"]] == ["兑换处兑换"]
    assert [r["id"] for r in doc["recommended_by"]] == [7]
    assert doc["psychube"]["linked_character"]["id"] == "8"
    assert doc["psychube"]["stars"] == 5
    assert doc["growth"]["levels"][1]["base"]["atk"] == 29
    assert doc["growth"]["feed_exp"] == 500
    assert doc["growth"]["bonus_ranges"][1]["percent"] == {"hp": 1.1}
    assert doc["totals"]["strengthen_coins"] == 2  # floor(1.8) + floor(1.8)
    assert doc["totals"]["combined_coins"] == 14
    assert doc["totals"]["strengthen_exp"] == 6
    assert doc["totals"]["ascension"]["item:1/40"]["quantity"] == 2
    amp = doc["amplification"]
    assert len(amp["unverified_baseDesc2"]) == 2 and "待验证" not in md
    assert "【乙】和【火】提升7%" in md and md.count("状态解释") == 1
    assert not amp["changes"][0]["wording_changed"]
    assert amp["changes"][0]["values_before"] == ["5%"]
    assert amp["materials"][0]["via"] == "useSpRefine"
    assert doc["sources"]["模块:Equip/Infobox"]["revision"] == 7
    assert "https://" not in md + json.dumps(doc)
    assert manifest["media"]["by_status"] == {"source_only": 1, "unmatched": 5}
    assert "1 处仅有来源哈希" in md
    links = [json.loads(s) for s in (out / "relations/links.jsonl").read_text(encoding="utf8").splitlines()]
    assert next(r for r in links if r["predicate"] == "mentions_psychube")["levels"] == [1, 2]
    assert next(r for r in links if r["predicate"] == "refine_material")["object"] == "psych:13"
    with pytest.raises(SystemExit):
        main(args)


def test_bad_growth_blocks_publication(tmp_path):
    with pytest.raises(SystemExit):
        main(snapshot(tmp_path / "test", wrong_rate=True) + ["--id", "11"])
    assert not (tmp_path / "out/manifest.json").exists()


def _with_local_images(tmp_path):
    folder = tmp_path / "snapshot"
    args = snapshot(folder)
    local = tmp_path / "图片目录"
    local.mkdir()
    image = local / "changed name.png"
    image.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    ))
    catalog = index_media({"test": local})
    index = tmp_path / "locations.jsonl"
    write_rows(index, catalog)
    resources = folder / "resources_manifest.jsonl"
    cover = json.loads(resources.read_text(encoding="utf8"))
    cover["sha1"] = catalog[0]["media_id"].split(":")[-1]
    icon = dict(cover, title="文件:图标", name="Equipment_icon-11.png")
    write_rows(resources, [cover, icon])
    return args + ["--id", "11", "--media-index", str(index), "--media-root", f"test={local}"], image


def test_offline_links_follow_verified_bytes_and_stay_out_of_retrieval(tmp_path):
    args, original = _with_local_images(tmp_path)
    main(args)
    content = original.read_bytes()
    original.write_bytes(b"replaced after build")
    moved = (tmp_path / "out").rename(tmp_path / "moved batch")
    manifest = json.loads((moved / "manifest.json").read_text(encoding="utf8"))
    row = manifest["documents"][0]
    doc = json.loads((moved / row["entity"]).read_text(encoding="utf8"))
    markdown = moved / row["markdown"]
    text = markdown.read_text(encoding="utf8")
    assert text == render_dossier(doc, previews=row["previews"])
    assert "## 图片" not in render_body(doc) and "media/previews" not in render_body(doc)
    assert "media/previews" not in json.dumps(doc)
    assert str(tmp_path) not in text and "https://" not in text
    links = re.findall(r"\[(.*?)\]\((.*?)\)", text)
    assert [name for name, _ in links] == ["心相立绘", "心相图标"]
    assert manifest["counts"]["preview_links"] == len(links)
    assert len(set(row["previews"].values())) == 1
    for name, href in links:
        target = (markdown.parent / href).resolve()
        assert target.is_relative_to(moved / "media/previews")
        assert target.read_bytes() == content
        assert target.stem == hashlib.sha256(content).hexdigest()
        assert manifest["artifacts"][target.relative_to(moved).as_posix()]["sha256"] == target.stem
    with pytest.raises(ValueError, match="路径不合法"):
        render_dossier(doc, previews=dict.fromkeys(row["previews"], "https://example.org/cover.png"))


@pytest.mark.parametrize("problem", ["unmapped", "missing", "changed"])
def test_no_broken_links_when_index_is_stale_or_root_unavailable(tmp_path, problem):
    args, original = _with_local_images(tmp_path)
    if problem == "unmapped":
        args = args[:-2]
    elif problem == "missing":
        original.rename(original.with_suffix(".moved"))
    else:
        original.write_bytes(b"x" * original.stat().st_size)
    main(args)
    out = tmp_path / "out"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert manifest["counts"]["preview_links"] == 0
    text = (out / manifest["documents"][0]["markdown"]).read_text(encoding="utf8")
    assert "暂无本地预览" in text and "media/previews" not in text
    assert not (out / "media/previews").exists()


@pytest.mark.parametrize("changed", [
    LUA.replace("ssr", "sr"), LUA.replace("/1000", "/100"), LUA.replace("/10\n", "/10 + 1\n"),
    LUA.replace("0,1,3", "0,3,1"), LUA.replace("[4]=500", "[4]=500,[4]=600"),
])
def test_changed_rules_need_review(changed):
    with pytest.raises(ValueError):
        growth_rules(changed)


def test_materials_and_missing_effects_are_not_empty_dossiers():
    with pytest.raises(ValueError, match="材料"):
        select_records({"records": [{"id": 13, "kind": "amplification_material"}]}, [13])
    with pytest.raises(ValueError, match="增幅记录"):
        amplification(None, {"skillType": 11}, "甲", {}, [])
