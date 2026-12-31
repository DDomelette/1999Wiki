"""Run the material inventory on a tiny synthetic snapshot and two verified registries."""
import base64
import hashlib
import json

import pytest

from scripts.build_corpus import main
from src.corpus.core.manifest import digest, publish_manifest, write_json
from src.corpus.core.registry import DATA, WIKI, Registry
from src.corpus.core.snapshot import MANIFEST, Snapshot
from src.corpus.media_index import write_rows
from src.corpus.parsers.material_catalog import ITEM_INFOBOX, ITEM_LIST, ITEM_MAP, capture_index, item_rules
from src.corpus.parsers.psychube import INFOBOX, LIST, PSYCH_MAP


FILTERS = """
local item_type_map = {
    -- { 77, '测试材料' },
    { 51, '共鸣材料' }, { 52, '塑造材料', }, { -3, '其他', '活动材料' },
}
local exclude_id = { '1/44', }
"""
PORTRAIT = """
function p.generateRelateCharacter(data)
    local sub_type = data['subType']
    if not sub_type or sub_type ~= 52 then return root end
    id = id % 100
    root:node(generateItemLink('99#' .. id))
end
"""
RULES = """
local material_map = { [4] = { {['level']=20, ['cost']='1#40#1', ['scoreCost']=7} } }
if json_data['isExpEquip'] == 0 and json_data['isSpRefine'] == 0 then
    for _, data in ipairs(material_map[rare]) do
        generateItemLink(data['cost'])
        generateItemLink('2#40#' .. data['scoreCost'])
    end
end
"""


def _row(title, value):
    content = value if isinstance(value, str) else json.dumps(value)
    return dict(title=title, content=content, revid=1, site="test", pageid=title, source_url="",
                content_sha256=hashlib.sha256(content.encode()).hexdigest())


def _capture(code, name, category, icon):
    return dict(name=name, category=category, template="物品数据", snapshot_revision=1, icon=icon,
                page=dict(id=code, template="物品数据", file="page.har", entry=1))


@pytest.fixture
def inventory_args(tmp_path):
    raw = tmp_path / "snapshot"
    items = [
        dict(id="1/40", name="同名", subType=51, icon=40, boxOpen="1#45"),
        dict(id="2/40", name="同名", subType=0, icon=50),
        dict(id="1/107", name="造像", subType=52, icon=107),
        dict(id="1/44", name="排除", subType=51),
        dict(id="1/45", name="匣子", subType=77),
        dict(id="4/47", name="其他", subType=51),
    ]
    indexed = {r["id"]: r["name"] for r in items}
    data = {ITEM_MAP: {"list": list(indexed), "id": indexed}, PSYCH_MAP: {"list": [11, 12, 13, 100]}}
    for item in items:
        data[f"Data:Item/{item['id']}.json"] = item
    for i, exp, refine in [(11, 0, 0), (12, 1, 0), (13, 0, 1), (100, 1, 0)]:
        data[f"Data:Psych/{i}.json"] = dict(id=i, name=f"物{i}", icon=i + 100, rare=4,
                                            isExpEquip=exp, isSpRefine=refine)
    wiki = {ITEM_LIST: FILTERS, ITEM_INFOBOX: PORTRAIT, "物品列表": "列表", INFOBOX: RULES,
            LIST: "if id < 100 then end", "同名": "{{物品数据}}", "造像": "{{物品数据}}",
            "物12": "{{心相数据}}", "物13": "{{心相数据}}"}
    for name, pages in ((DATA, data), (WIKI, wiki)):
        write_rows(raw / name, (_row(k, v) for k, v in pages.items()))
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x00IEND\xaeB\x60\x82"
    url = "https://huiji-public.huijistatic.com/test/uploads/a/ab/CurrencyItem-50.png"
    write_rows(raw / MANIFEST, [dict(title="文件:货币", site="test", name="CurrencyItem-50.png",
                                     mime="image/png", url=url, size=str(len(png)), sha1=hashlib.sha1(png).hexdigest())])
    image = dict(mimeType="image/png", encoding="base64", text=base64.b64encode(png).decode())
    write_json(tmp_path / "images.har", {"log": {"entries": [
        {"request": {"url": url, "cookies": ["PRIVATE"]}, "response": {"status": 200, "content": image}}
    ]}})
    write_json(tmp_path / "plan.json", {"snapshot": raw.name, "modules": {ITEM_LIST: 1}, "targets": [
        _capture("1#40", "同名", "共鸣材料", "Item-40.png"),
        _capture("1#999", "新造像", "塑造材料", "Item-999.png"),
    ]})
    src = Snapshot(raw)
    for scope in ("characters", "psychube"):
        reg = Registry()
        folder = tmp_path / scope
        for key in ("1/40", "2/40", "1/107"):
            title = f"Data:Item/{key}.json"
            reg.register(f"item:{key}", src.record(title)["name"], "item", title, src.sources[title])
        if scope == "characters":
            reg.register("character:7", "参考", "character", "char", src.sources[title], scope="reference")
            reg.link("character:7", "consumes", "item:1/107", section="portraits")
            reg.link("character:7", "consumes", "item:2/40", section="stats")
        else:
            for i, kind in ((11, "psychube"), (13, "amplification_material")):
                title = f"Data:Psych/{i}.json"
                reg.register(f"psych:{i}", src.record(title)["name"], kind, title, src.sources[title])
            reg.link("psych:11", "consumes", "item:1/40", section="psychube-ascension")
            reg.link("psych:11", "refine_material", "psych:13")
        manifest = dict(scope=scope, source_snapshot=raw.name, build=scope, registry=reg.export(folder),
                        inputs={name: digest(raw / name) for name in (DATA, WIKI, MANIFEST)})
        if scope == "psychube":
            manifest["selected_ids"] = [11]
        publish_manifest(folder, manifest)
    return ["--domain", "material", "--review", "--raw-root", str(raw), "--output-dir", str(tmp_path / "out"),
            "--characters", str(tmp_path / "characters"), "--psychubes", str(tmp_path / "psychube"),
            "--capture-plan", str(tmp_path / "plan.json"), "--material-har", str(tmp_path / "images.har")]


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def test_inventory_joins_by_typed_id_only(tmp_path, inventory_args):
    main(inventory_args)
    out = tmp_path / "out"
    report = read(out / "audit/material-inventory.json")
    by_id = {r["entity_id"]: r for r in report["records"]}
    assert set(by_id) == {"item:1/40", "item:2/40", "item:1/107", "item:1/999", "psych:12", "psych:13"}
    assert report["counts"]["candidates"] == 5
    assert report["differences"]["missing_snapshot"] == ["item:1/999"]
    assert report["differences"]["without_usage"] == ["psych:12"]
    assert report["differences"]["conflicts"] == []
    assert report["external_dependencies"][0]["entity_id"] == "item:1/45"
    assert by_id["item:1/40"]["category"] == "共鸣材料"
    assert by_id["item:2/40"]["image"]["status"] == "original"
    assert by_id["item:2/40"]["wiki_source"]["revision"] == 1
    assert by_id["item:1/107"]["related_character"]["scope"] == "reference"
    assert by_id["psych:13"]["usage"][0]["section"] == "refine_material"
    assert by_id["psych:12"]["image"]["filename"] == "Equipment_suit-112.png"
    assert "PRIVATE" not in json.dumps(report)
    manifest = read(out / "manifest.json")
    assert set(manifest["artifacts"]) == {"README.md", "audit/material-inventory.json"}
    assert all(digest(out / name) == info for name, info in manifest["artifacts"].items())
    assert "新造像" in (out / "README.md").read_text(encoding="utf8")


def test_inventory_quarantines_conflicting_capture(tmp_path, inventory_args):
    plan = read(tmp_path / "plan.json")
    plan["targets"][0]["name"] = "冲突名称"
    write_json(tmp_path / "plan.json", plan)
    main(inventory_args)
    report = read(tmp_path / "out/audit/material-inventory.json")
    assert report["differences"]["conflicts"] == ["item:1/40"]
    assert report["counts"]["candidates"] == 4


@pytest.mark.parametrize("bad", ["snapshot", "subset", "artifact", "inputs", "revision", "duplicate", "output"])
def test_bad_input_never_publishes(tmp_path, inventory_args, bad):
    out = tmp_path / "out"
    path = tmp_path / "psychube/manifest.json"
    manifest = read(path)
    if bad == "snapshot":
        manifest["source_snapshot"] = "other"
    elif bad == "subset":
        manifest["selected_ids"] = []
    elif bad == "artifact":
        (path.parent / "relations/links.jsonl").write_text("", encoding="utf8")
    elif bad == "inputs":
        manifest["inputs"][DATA] = {}
    elif bad == "output":
        out = path.parent / "scratch"
        inventory_args[inventory_args.index("--output-dir") + 1] = str(out)
    else:
        plan = read(tmp_path / "plan.json")
        if bad == "revision":
            plan["modules"][ITEM_LIST] = 2
        else:
            plan["targets"].append(plan["targets"][0])
        write_json(tmp_path / "plan.json", plan)
    write_json(path, manifest)
    with pytest.raises(SystemExit):
        main(inventory_args)
    assert not out.exists()


def test_static_rules_reject_dynamic_config_and_unkeyed_pages():
    with pytest.raises(ValueError):
        item_rules(FILTERS.replace("51", "a + 1"))
    with pytest.raises(ValueError):
        capture_index({"targets": [{"name": "只有名称"}]})


def test_changing_registered_revision_blocks_only_that_material(tmp_path, inventory_args):
    folder = tmp_path / "characters"
    file = folder / "relations/entities.jsonl"
    rows = [json.loads(s) for s in file.read_text(encoding="utf8").splitlines()]
    next(r for r in rows if r["id"] == "item:2/40")["revision"] += 1
    write_rows(file, rows)
    manifest = read(folder / "manifest.json")
    manifest["artifacts"]["relations/entities.jsonl"] = digest(file)
    write_json(folder / "manifest.json", manifest)
    main(inventory_args)
    report = read(tmp_path / "out/audit/material-inventory.json")
    assert report["differences"]["conflicts"] == ["item:2/40"]
    item = next(row for row in report["records"] if row["entity_id"] == "item:2/40")
    assert item["conflicting_records"]["characters"]["revision"] == 2
    assert item["data_source"]["revision"] == 1


def test_no_image_archive_keeps_source_without_claiming_local_file(tmp_path, inventory_args):
    main(inventory_args[:-2])
    report = read(tmp_path / "out/audit/material-inventory.json")
    item = next(row for row in report["records"] if row["entity_id"] == "item:2/40")
    assert item["image"]["status"] == "source_only"
    assert item["image"]["media_id"].startswith("media:sha1:")
    assert "evidence" not in item["image"]
    assert report["counts"]["without_original"] == 5
