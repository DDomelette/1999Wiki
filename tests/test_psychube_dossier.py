"""Exercise the dossier CLI without needing a downloaded wiki snapshot."""
import base64
import hashlib
import json
import re

import pytest

from scripts.build_corpus import main
from src.corpus.core.source import resolve_path
from src.corpus.har_previews import HarPreviews
from src.corpus.media_index import index_media, write_rows
from src.corpus.parsers.psychube_detail import amplification, section_titles
from src.corpus.parsers.psychube_growth import growth_rules
from src.corpus.psychube_dossier import select_records
from src.corpus.psychube_markdown import render_body, render_dossier, render_material


LUA = """
html:wikitext('印象'):tag('small'):wikitext(' Impression')
html:wikitext('增幅'):tag('small'):wikitext(' Amplify')
html:wikitext('详情'):tag('small'):wikitext(' Detail')
html:wikitext('升维素材'):tag('small'):wikitext(' Materials')
html:wikitext('印刻'):tag('small'):wikitext(' Engrave')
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


def snapshot(folder, *, wrong_rate=False, rich=False, full=False):
    folder.mkdir()
    hero = dict(id=11, name="甲", name_en="A", rare=4, isExpEquip=0, isSpRefine=0, tag="2", desc="印象",
                icon="11", strengthType=11, skillType=11, skillName="", characterId="8", upperLimit=1,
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
    if rich:
        hero["equip_skill"][0].update(skill2=0, condition="", hp=0, skillHide=None)
        pages["Data:Item/1/40.json"].update(icon="40", rare=2, sources="10|11", useDesc="突破", desc="粉末说明")
        pages["Data:Item/2/3.json"].update(icon="203", rare=2)
        pages["Data:Psych/13.json"].update(icon="13", name_en="Test", equip_skill={"skill": 0})
        pages["Data:Jump.json"] = {"10": {"name": "合成"}, "11": {"name": "商店"}}
        pages["Data:Character attribute.json"]["0"].update(icon="", desc="攻击说明")
        pages["Data:Character attribute.json"]["1"].update(icon="a", desc="生命说明")
        pages["Data:Skill eff desc.json"].update({
            "火": {"id": 1, "type": 2, "desc": "获得{{s|点数}}，可叠加{{s|火}}"},
            "点数": {"id": 2, "type": 2, "desc": "点数上限为10，参考{{s|火}}"},
        })
        wiki["模块:Equip/Infobox"] += "\ngenerateRareBanner(data['rare'])\n'V1a6 secretstore actbg.png'"
        wiki["模块:Character/Infobox"] = "local star = 'Img_star.png'"
        wiki["模块:Util/KeyMap"] += "\n'icon_att_' .. key\n'buff-' .. icon"
        wiki["模块:Item/Infobox"] = "mw.text.split(sources, '|')\njump[tonumber(source_split[1])]"
        wiki["模块:Item/Link"] = "local prefix_map = {}"
    if full:
        pages["Data:Psych/12.json"] = dict(hero, id=12, name="乙", icon="12",
                                          equip_break_attr=[dict(row, id=12) for row in hero["equip_break_attr"]])
        wiki["乙"] = wiki["甲"]
        pages["Data:Psych/map.json"]["list"].append(14)
        pages["Data:Psych/14.json"] = dict(id=14, name="经验物品", rare=4, isExpEquip=1, isSpRefine=0)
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
    visible, raw = md.split("<details>", 1)
    assert len(amp["unverified_baseDesc2"]) == 2 and "待验证" not in visible
    assert "待验证" in raw and "psychube.raw" in raw
    assert "【乙】和【火】提升7%" in visible and visible.count("状态解释") == 2
    assert "](#" not in md
    for index in (1, 2):
        block = visible.split(f"- **增幅 {index}**")[1].split("\n- ")[0]
        assert "\n  - **增幅效果**" in block
        assert "\n    - **状态说明**\n      - **火**\n        特殊 · 状态解释" in block
    assert amp["statuses"][0]["levels"] == [1, 2]
    assert "**心相身份**\n  5 星 · 限定 · 编号 11" in md and "图鉴标记" not in md
    for heading in ("基础资料", "属性 / Detail", "增幅 / Amplify", "印象 / Impression", "印刻 / Engrave", "升维素材 / Materials"):
        assert "## " + heading in md
    assert "    - **2～3 级**\n      hp +1.1%" in md
    assert "- **2 级**\n  attack 29 · hp 5 · defense 4 · mdefense 7" in md
    assert "强化经验 3 · 强化利齿子儿 1" in md and "| 等级 |" not in md
    assert "暂无本地预览" not in md and "原页未填" not in md and "来源与修订" not in md
    assert "累计强化利齿子儿" in md and "表中基础属性" not in md
    body = render_body(doc)
    assert (out / "audit/body-preview.md").read_text(encoding="utf8") == body + "\n"
    assert "甲在 2～3 级的额外属性为hp +1.1%。" in body
    assert "甲 1 级升维消耗粉末 ×2、12 利齿子儿。" in body
    assert "甲强化至 3 级累计消耗 6 经验、2 利齿子儿。" in body
    assert "### 甲 · 增幅 2" in body and body.count("状态解释") == 2
    assert all(s not in body for s in ("原页未填", "来源与修订", "## 图片", "|", "](#", "命中本地索引"))
    assert not amp["changes"][0]["wording_changed"]
    assert amp["changes"][0]["values_before"] == ["5%"]
    assert amp["materials"][0]["via"] == "useSpRefine"
    assert doc["sources"]["模块:Equip/Infobox"]["revision"] == 7
    assert "https://" not in md + json.dumps(doc)
    assert manifest["media"]["by_status"] == {"source_only": 1, "unmatched": 5}
    assert "仅有来源哈希" not in md
    assert "1 处仅有来源哈希" in (out / "README.md").read_text(encoding="utf8")
    links = [json.loads(s) for s in (out / "relations/links.jsonl").read_text(encoding="utf8").splitlines()]
    assert next(r for r in links if r["predicate"] == "mentions_psychube")["levels"] == [1, 2]
    assert next(r for r in links if r["predicate"] == "refine_material")["object"] == "psych:13"
    with pytest.raises(SystemExit):
        main(args)


def test_bad_growth_blocks_publication(tmp_path):
    with pytest.raises(SystemExit):
        main(snapshot(tmp_path / "test", wrong_rate=True) + ["--id", "11"])
    assert not (tmp_path / "out/manifest.json").exists()


def test_markdown_follows_entry_order_and_does_not_add_empty_sections(tmp_path):
    main(snapshot(tmp_path / "test") + ["--id", "11"])
    doc = json.loads((tmp_path / "out/entities/psychubes/11-甲.json").read_text(encoding="utf8"))
    sections = {s["key"]: s for s in doc["sections"]}
    doc["sections"] = [sections["impression"], sections["profile"]]
    sections["impression"]["entries"][0]["text"] = "第一行\n第二行"
    md = render_dossier(doc)
    assert md.index("## 印象") < md.index("## 基础资料")
    assert "第一行  \n  第二行" in md
    assert "## 增幅" not in md and "## 强化" not in md and "## 图片" not in md
    assert "当前数据未配置" not in md and "待核对" not in md
    assert "第一行" not in render_body(doc)


def test_empty_amplification_is_not_a_retrieval_fact(tmp_path):
    main(snapshot(tmp_path / "test") + ["--id", "11"])
    doc = json.loads((tmp_path / "out/entities/psychubes/11-甲.json").read_text(encoding="utf8"))
    doc["amplification"]["effects"] = []
    assert "## 增幅" not in render_body(doc)
    assert "当前数据未配置" not in render_body(doc)


def test_section_titles_follow_literal_module_text():
    titles = section_titles("-- html:wikitext('印象'):tag('small'):wikitext(' Invalid')\n" + LUA)
    assert titles["印象"]["source_ref"] == {"source": "模块:Equip/Infobox", "path": "wikitext@L3"}
    assert section_titles(LUA.replace("Impression", "Impressions"))["印象"]["en"] == "Impressions"
    assert not section_titles("html:wikitext('印象'):wikitext('No label')")
    with pytest.raises(ValueError, match="英文标题不一致"):
        section_titles(LUA + "html:wikitext('印象'):tag('small'):wikitext(' Different')")


def test_status_is_attached_only_to_levels_that_reference_it(tmp_path):
    raw = tmp_path / "test"
    args = snapshot(raw) + ["--id", "11"]
    pages = raw / "data_pages.jsonl"
    entries = [json.loads(line) for line in pages.read_text(encoding="utf8").splitlines()]
    page = next(item for item in entries if item["title"] == "Data:Psych/11.json")
    page["content"] = page["content"].replace("{{s|火}}", "其他", 1)
    page["content_sha256"] = hashlib.sha256(page["content"].encode()).hexdigest()
    write_rows(pages, entries)
    main(args)
    out = tmp_path / "out"
    doc = json.loads((out / "entities/psychubes/11-甲.json").read_text(encoding="utf8"))
    assert doc["amplification"]["statuses"][0]["levels"] == [2]
    md = render_dossier(doc)
    assert md.count("**火**") == 1 and md.index("**火**") > md.index("**增幅 2**")
    body = render_body(doc)
    assert body.count("状态解释") == 1 and body.index("状态解释") > body.index("### 甲 · 增幅 2")


def _with_local_images(tmp_path, *, rich=False):
    folder = tmp_path / "snapshot"
    args = snapshot(folder, rich=rich)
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
    rows = [cover, icon]
    if rich:
        rows.extend(dict(cover, title="文件:" + filename, name=filename) for filename in (
            "Equipment_icon-13.png", "Item-40.png", "Icon_att_0.png", "bgequip3.png",
        ))
        rows.append(dict(cover, title="文件:星标", name="Img_star.png", sha1="b" * 40))
    write_rows(resources, rows)
    return args + ["--id", "11", "--media-index", str(index), "--media-root", f"test={local}"], image


def test_complete_raw_records_and_typed_sections(tmp_path):
    args, _ = _with_local_images(tmp_path, rich=True)
    main(args)
    out = tmp_path / "out"
    doc = json.loads((out / "entities/psychubes/11-甲.json").read_text(encoding="utf8"))
    pages = (tmp_path / "snapshot/data_pages.jsonl").read_text(encoding="utf8").splitlines()
    original = next(r for r in map(json.loads, pages) if r["title"] == "Data:Psych/11.json")
    assert doc["psychube"]["raw"] == json.loads(original["content"])
    groups = {s["key"]: s["entries"] for s in doc["sections"]}
    assert "art" not in doc and doc["schema"] == "corpus-v2-psychube/v4"
    assert [i["role"] for i in groups["profile"][0]["media"]["images"]] == [
        "psychube_cover", "item_icon", "rarity_star", "limited_badge"]
    assert [i["position"] for i in groups["profile"][1]["media"]["images"]] == [1, 2, 3, 4]
    for effect in groups["amplification"]:
        description, = effect["entries"]
        assert description["kind"] == "amplification_effect"
        assert description["text"] == doc["amplification"]["effects"][effect["data"]["level"] - 1]["text"]
        status_group, = description["entries"]
        assert status_group["title"] == "状态说明"
        note, = status_group["entries"]
        assert note["title"] == "火"
        nested, = note["entries"]
        assert nested["title"] == "点数" and nested["referenced_by"][0]["status_id"] == 1
        assert "entries" not in nested
    assert groups["stats"][-1]["entries"][0]["text"] == "攻击说明"
    assert groups["stats"][-2]["data"]["display"]["atk"] == 100
    for node in groups["strengthen"]:
        assert resolve_path(doc, node["data"]["record_path"])["level"] == node["data"]["level"]
    assert doc["growth"]["currency_entity_id"] == "item:2/3"
    assert doc["ascensions"][0]["materials"][0]["entity_id"] == "item:1/40"
    assert doc["amplification"]["materials"][0]["entity_id"] == "psych:13"
    assert "materials" not in groups
    assert groups["refine-materials"][0]["data"]["material_entity_id"] == "psych:13"
    assert [n["quantity"] for n in groups["ascensions"][0]["data"]["materials"]] == [2, 12]
    assert groups["ascensions"][0]["text"] == "粉末 ×2、利齿子儿 ×12"
    assert len(groups["ascensions"][0]["media"]["images"]) == 4
    body = render_body(doc)
    assert all(word not in body for word in ("点数上限", "待验证", "skillHide", "攻击说明", "](",
                                               "media/", "psych:", "来源与修订", "item:"))
    md = render_dossier(doc)
    assert md.count("点数上限") == 2 and md.count("**状态说明**") == 2
    assert "    - **状态说明**\n      - **火**" in md and "        - **点数**" in md
    assert "`condition` <code>\"\"</code>" in md and "`skillHide` <code>null</code>" in md
    assert "`skill2` <code>0</code>" in md and "`skillLv` <code>1</code>" in md
    assert [s["title"] for s in doc["sections"]] == re.findall(r"^## (.+)$", md, re.M)


def test_full_psychubes_keep_references_without_material_dossiers(tmp_path, monkeypatch):
    monkeypatch.setattr("src.corpus.psychube_dossier.material_dossiers", lambda *a: pytest.fail("material build"))
    main(snapshot(tmp_path / "test", rich=True, full=True))
    out = tmp_path / "out"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert manifest["scope"] == "psychube" and manifest["selected_ids"] == [11, 12]
    assert manifest["counts"]["materials"] == 0 and not manifest["materials"]
    assert "material_media" not in manifest
    excluded = ("documents/materials", "entities/materials", "audit/material-body-preview.md",
                "media/material-bindings.jsonl")
    assert not any((out / name).exists() for name in excluded)
    assert {m["name"]: m["used_by"] for m in manifest["material_usage"]} == {"粉末": 2, "利齿子儿": 2, "增幅物品": 2}
    index = (out / "README.md").read_text(encoding="utf8")
    assert index.startswith("# 心相档案\n") and "材料引用统计" in index and "材料正文预览" not in index
    for row in manifest["documents"]:
        doc = json.loads((out / row["entity"]).read_text(encoding="utf8"))
        md = (out / row["markdown"]).read_text(encoding="utf8")
        assert md == render_dossier(doc) and "../materials/" not in md
        assert "粉末 ×2" in md and "增幅物品" in md and doc["amplification"]["materials"][0]["entity_id"] == "psych:13"


def test_material_entities_and_media_round_trip(tmp_path):
    args, _ = _with_local_images(tmp_path, rich=True)
    main(args + ["--include-materials"])
    assert "../materials/" in (tmp_path / "out/documents/psychubes/11-甲.md").read_text(encoding="utf8")
    out = tmp_path / "out"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    materials = {m["entity_id"]: m for m in manifest["materials"]}
    assert set(materials) == {"item:1/40", "item:2/3", "psych:13"}
    body = (out / "audit/material-body-preview.md").read_text(encoding="utf8")
    assert "合成、商店" in body and "粉末说明" in body
    assert all(word not in body for word in ("本批", "甲", "](", "来源与修订", "## 图片"))
    for key, row in materials.items():
        doc = json.loads((out / row["entity"]).read_text(encoding="utf8"))
        md = (out / row["markdown"]).read_text(encoding="utf8")
        assert render_material(doc, previews=row["previews"]) == md
        assert "https://" not in md + json.dumps(doc)
        assert "(../psychubes/11-甲.md)" in md
        assert "## 关联心相" in md and "本批" not in md and "暂无本地预览" not in md
        assert doc["material"]["entity_id"] == key
        assert doc["sections"][1]["entries"][0]["data"]["subject"] == "psych:11"
        if key == "item:1/40":
            assert "合成" in md and "商店" in md and "1 级升维 ×2" in md
            assert doc["sources"]["Data:Jump.json"]["revision"] == 7
        if key == "psych:13":
            assert doc["material"]["raw"]["equip_skill"] == {"skill": 0}
            assert "可用于增幅" in md and "增幅 1" not in md

    def rows(field):
        return [json.loads(line) for line in (out / manifest[field]["file"]).read_text(encoding="utf8").splitlines()]

    bindings = rows("media")
    assert {(r["section"], r.get("level"), r.get("quantity")) for r in bindings if r.get("material_entity_id")} == {
        ("ascensions", 1, 2), ("ascensions", 1, 12), ("refine-materials", None, None)}
    assert {r["attribute_id"] for r in bindings if r["media_role"] == "attribute_icon"} == {0, 1}
    assert next(r for r in bindings if r["media_role"] == "rarity_star")["media_status"] == "source_only"
    assert {"buff-a.png", "currencyItem-203.png", "Equipment_suit-13.png", "V1a6 secretstore actbg.png"} <= {
        b["filename"] for b in bindings}
    independent = rows("material_media")
    assert len(independent) == 7
    assert all(r["scope"] == "material" and r["owner_entity_id"] == r["material_entity_id"] for r in independent)
    for item in independent:
        other, = [b for b in bindings if b.get("material_entity_id") == item["owner_entity_id"]
                  and b["media_role"] == item["media_role"]]
        assert other["media_id"] == item["media_id"] and other["ref_id"] != item["ref_id"]
        if item["resource_id"]:
            assert other["binding_id"] != item["binding_id"]
    assert len(list((out / "media/previews").glob("*.png"))) == 1
    for path in (out / "documents").rglob("*.md"):
        for href in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8")):
            assert href.startswith("#") or (path.parent / href).is_file()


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
    assert "命中本地索引" not in text
    assert "## 图片" not in render_body(doc) and "media/previews" not in render_body(doc)
    assert "media/previews" not in json.dumps(doc)
    assert str(tmp_path) not in text and "https://" not in text
    assert "## 图片" not in text
    links = re.findall(r"\[(.*?)\]\((.*?)\)", text.split("## 增幅")[0])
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


def _captured(url, data):
    return {"request": {"url": url, "headers": [{"name": "Cookie", "value": "private-dummy"}]},
            "response": {"status": 200, "content": {"mimeType": "image/png", "encoding": "base64",
                                                    "text": base64.b64encode(data).decode()}}}


def test_capture_previews_are_scoped_and_do_not_change_source_identity(tmp_path):
    args, original = _with_local_images(tmp_path, rich=True)
    content = original.read_bytes()
    root = "https://huiji-public.huijistatic.com/test/uploads/a/ab/"
    thumb = "https://huiji-thumb.huijistatic.com/test/uploads/thumb/a/ab/"
    folder = tmp_path / "snapshot"
    rows = list(map(json.loads, (folder / "resources_manifest.jsonl").read_text(encoding="utf8").splitlines()))
    star = next(r for r in rows if r["name"] == "Img_star.png")
    star["url"] = root + star["name"]
    gallery = dict(rows[0], title="文件:尺寸1", name="Handbook_equip1-111.png")
    gallery["url"] = root + gallery["name"]
    write_rows(folder / "resources_manifest.jsonl", [*rows, gallery])
    # No local index. Only these two responses may supply offline views.
    har = tmp_path / "private.har"
    entries = [_captured(thumb + "Img_star.png/30px-Img_star.png", content),
               _captured(gallery["url"], content), _captured(root + "other.png", content)]
    har.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf8")
    main(args[:-4] + ["--preview-har", str(har)])
    out = tmp_path / "out"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert manifest["inputs"]["preview_har"]["sha256"] == hashlib.sha256(har.read_bytes()).hexdigest()
    row, = manifest["documents"]
    assert row["capture_previews"] == {"thumbnail": 1, "original": 1}
    doc = json.loads((out / row["entity"]).read_text(encoding="utf8"))
    groups = {s["key"]: s["entries"] for s in doc["sections"]}
    image = groups["profile"][0]["media"]["images"][2]
    assert image["media_status"] == "source_only" and image["resource_id"] is None
    assert image["media_id"] == "media:sha1:" + "b" * 40
    assert image["preview"]["sha256"] == hashlib.sha256(content).hexdigest()
    assert image["preview"]["kind"] == "thumbnail"
    md = (out / row["markdown"]).read_text(encoding="utf8")
    assert md == render_dossier(doc, previews=row["previews"])
    assert md.index("[稀有度星标]") < md.index("**心相画廊**") < md.index("[尺寸 1]") < md.index("## 属性")
    assert "media/previews" not in render_body(doc)
    assert len(row["previews"]) == 2 and len(set(row["previews"].values())) == 1
    for f in out.rglob("*"):
        if f.is_file() and f.suffix in (".md", ".json", ".jsonl"):
            text = f.read_text(encoding="utf8")
            assert all(v not in text for v in ("private-dummy", "private.har", "huijistatic.com"))
    image["preview"]["source_media_id"] = "media:sha1:" + "c" * 40
    with pytest.raises(ValueError, match="路径不合法"):
        render_dossier(doc, previews=row["previews"])


def test_capture_rejects_wrong_origin_ambiguous_or_invalid_content(tmp_path):
    _, original = _with_local_images(tmp_path)
    data = original.read_bytes()
    url = "https://huiji-public.huijistatic.com/test/uploads/a/ab/Icon.png"
    thumb = "https://huiji-thumb.huijistatic.com/test/uploads/thumb/a/ab/Icon.png/40px-Icon.png"
    source = {"url": url, "sha1": "c" * 40, "mime": "image/png", "size": len(data)}
    har = tmp_path / "capture.har"
    entries = [_captured(url, data), _captured(thumb.replace("test/", "other/"), data),
               _captured(thumb.replace("huiji-thumb", "other"), data),
               _captured(thumb.replace("40px-Icon", "40px-Else"), data), _captured(thumb, b"<html>")]
    har.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf8")
    assert HarPreviews(har).match(source) is None
    entries.extend([_captured(thumb, data), _captured(thumb, data[:30] + b"other" + data[30:])])
    har.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf8")
    assert HarPreviews(har).match(source) is None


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
    assert "暂无本地预览" not in text and "media/previews" not in text and "## 图片" not in text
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
