import hashlib
import json

import pytest

from scripts.build_corpus import main
from src.corpus.core.snapshot import Snapshot
from src.corpus.parsers.psychube import INFOBOX, LIST, PSYCH_MAP, WIKI_PAGES, parse_material_map, review_ascension


# Deliberately different from the live snapshot, including the currency, stages and quantities.
LUA = """
-- local material_map = {}
local msg = 'local material_map = {}'
--[=[local material_map = {}]=]
local material_map = {
    [4] = {
        {['level']=12, ["cost"]='1#40#7', ['scoreCost']=370},
        {['scoreCost']=530, ['level']=24, ['cost']='1#41#9',},
    },
}
if json_data['isExpEquip'] == 0 and json_data['isSpRefine'] == 0 then
for _, data in ipairs(material_map[rare]) do
    generateItemLink(data['cost'])
    generateItemLink('2#8#' .. data['scoreCost'])
end
end
"""


def write_snapshot(folder):
    def row(title, revision, value):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return json.dumps({"title": title, "revid": revision, "pageid": title, "content": text,
                           "site": "test", "source_url": "", "timestamp": "2025-01-03", "fetched_at": "2026-02-02",
                           "content_sha256": hashlib.sha256(text.encode()).hexdigest()}, ensure_ascii=False)

    pages = {
        PSYCH_MAP: {"list": [11, 12, 13, 14]},
        "Data:Item/1/40.json": {"id": "1/40", "name": "甲"},
        "Data:Item/1/41.json": {"id": "1/41", "name": "乙"},
        "Data:Item/2/8.json": {"id": "2/8", "name": "货币"},
    }
    for i, exp, refine in [(11, 0, 0), (12, 1, 0), (13, 0, 1), (14, 0, 0)]:
        pages[f"Data:Psych/{i}.json"] = dict(id=i, name=str(i), isExpEquip=exp, isSpRefine=refine, rare=4)
    (folder / "data_pages.jsonl").write_text("\n".join(row(k, 1, v) for k, v in pages.items()), encoding="utf8")
    (folder / "wikitext.jsonl").write_text("\n".join([
        row(INFOBOX, 8, LUA), row(INFOBOX, 6, "obsolete"), row(LIST, 7, "if id < 14 then end"),
    ]), encoding="utf8")
    source = Snapshot(folder)
    source.index("wikitext.jsonl", WIKI_PAGES)
    return source


def test_snapshot_rules_are_shared_and_traceable(tmp_path):
    source = write_snapshot(tmp_path)
    doc = review_ascension(source)
    assert source.issues == []
    assert [r["kind"] for r in doc["records"]] == [
        "psychube", "experience_material", "amplification_material", "outside_list",
    ]
    assert [r["rule_key"] for r in doc["records"]] == ["4", None, None, None]
    assert doc["list_id_limit_exclusive"] == 14
    assert doc["records"][1]["isExpEquip"] == 1
    assert [r["level"] for r in doc["rules"]["4"]] == [12, 24]
    material, currency = doc["rules"]["4"][1]["materials"]
    assert (material["name"], material["quantity"]) == ("乙", 9)
    assert (currency["type"], currency["item_id"], currency["quantity"]) == (2, 8, 530)
    assert currency["cost_ref"] == {"source": INFOBOX, "path": "material_map[4][2].scoreCost"}
    assert currency["source_ref"]["source"] == "Data:Item/2/8.json"
    assert doc["sources"][INFOBOX]["revision"] == 8
    assert doc["sources"][INFOBOX]["revision_timestamp"] == "2025-01-03"
    assert doc["sources"][INFOBOX]["fetched_at"] == "2026-02-02"
    assert "source_url" not in json.dumps(doc)


def test_review_command_preserves_rules_without_publishing_dossiers(tmp_path):
    root = tmp_path / "raw"
    root.mkdir()
    expected = review_ascension(write_snapshot(root))
    out = tmp_path / "review"
    main(["--domain", "psychube", "--review", "--raw-root", str(root), "--output-dir", str(out)])
    assert json.loads((out / "review.json").read_text(encoding="utf8")) == expected
    assert "货币 ×530" in (out / "README.md").read_text(encoding="utf8")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert manifest["scope"] == "psychube-ascension-review"
    assert set(manifest["artifacts"]) == {"review.json", "README.md", "relations/entities.jsonl",
                                          "relations/links.jsonl", "relations/README.md", "audit/dependencies.json",
                                          "relations/times.jsonl", "relations/versions.json", "audit/time.md"}
    assert manifest["times"]["counts"] == {"psychube": 1, "date_missing": 1, "version_missing": 1}
    time = json.loads((out / "relations/times.jsonl").read_text(encoding="utf8"))
    assert time["subject"] == "psych:11" and time["release_date"]["value"] is None
    assert manifest["registry"]["entities"] == {"psychube": 1, "item": 3, "experience_material": 1,
                                                 "amplification_material": 1}
    edges = [json.loads(s) for s in (out / "relations/links.jsonl").read_text(encoding="utf8").splitlines()]
    assert len(edges) == 4 and all(row["subject"] == "psych:11" for row in edges)
    assert edges[-1]["object"] == "item:2/8" and edges[-1]["level"] == 24
    assert edges[-1]["cost_ref"]["path"] == "material_map[4][2].scoreCost"
    pages = json.loads((out / "audit/dependencies.json").read_text(encoding="utf8"))["pages"]
    assert next(row["owners"] for row in pages if row["title"] == INFOBOX) == ["psych:11"]


@pytest.mark.parametrize("broken", [
    LUA.replace("370", "370 + 1"), LUA.replace("370", "getCost()"), LUA.replace("=24", "=12"),
    LUA.replace("['scoreCost']=530,", ""), LUA.replace("['level']=12", "['level']=12, ['level']=14"),
    LUA.replace("'2#8#'", "currency"), LUA + "\nlocal material_map = {}",
    LUA.replace("and json_data", "or json_data"), LUA + "\nmaterial_map[4] = {}",
])
def test_invalid_or_ambiguous_rules_fail_without_guessing(broken):
    with pytest.raises(ValueError):
        parse_material_map(broken)


def test_wrong_item_or_revision_blocks_export(tmp_path):
    source = write_snapshot(tmp_path)
    source.record("Data:Item/1/41.json")["id"] = "2/41"
    with pytest.raises(ValueError, match="无法核验升维材料"):
        review_ascension(source)
    assert source.issues[0]["path"] == "$.id"
    source.sources[INFOBOX]["content_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="修订摘要"):
        review_ascension(source)


def test_duplicate_records_and_unknown_classifications_block_totals(tmp_path):
    source = write_snapshot(tmp_path)
    ids = source.record(PSYCH_MAP)["list"]
    ids.append(ids[0])
    with pytest.raises(ValueError, match="重复编号"):
        review_ascension(source)
    ids.pop()
    page = source.record("Data:Psych/11.json")
    page["rare"] = 999
    with pytest.raises(ValueError, match="待核对"):
        review_ascension(source)
    page.update(isExpEquip=1, isSpRefine=1)
    with pytest.raises(ValueError, match="待核对"):
        review_ascension(source)
