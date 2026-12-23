import hashlib
import json

import pytest

from scripts.build_corpus import main
from src.corpus.core.temporal import calendar_date, game_version, interval, version_label
from src.corpus.parsers.timeline import POOLS, STORY, activity_windows, pool_windows, story_clocks
from src.corpus.parsers.versions import VERSION, membership, parse_versions


@pytest.mark.parametrize(("raw", "value", "precision"), [
    ("2024年2月29日", "2024-02-29", "day"), ("2025/9/19", "2025-09-19", "day"),
    ("2025-09-19", "2025-09-19", "day"), ("2024年", "2024", "year"),
    (" 1999年3月 ", "1999-03", "month"), ("1999-02", "1999-02", "month"),
    ("2026-06-11T4:59", "2026-06-11T04:59", "minute"),
    ("2024-03-30 T00:00", "2024-03-30T00:00", "minute"),
    ("2024/3/30 5:00:12+08:00", "2024-03-30T05:00:12+08:00", "second"),
])
def test_preserve_input_precision_and_zone(raw, value, precision):
    assert calendar_date(raw) == {"raw": raw, "value": value, "precision": precision, "status": "ok"}


@pytest.mark.parametrize(("raw", "status"), [
    ("2023/2/29", "invalid"), ("2025-14", "invalid"), ("2025-01-01T24:00", "invalid"),
    ("2025-01-01T00:00+07:60", "invalid"), ("2/29", "unparsed"), ("2026/1-2", "unparsed"),
    ("18世纪70年代", "unparsed"), ("公测开启", "unparsed"), (" ", "missing"), (None, "missing"),
])
def test_no_silent_substitutes(raw, status):
    result = calendar_date(raw)
    assert result["value"] is None and result["status"] == status and result["raw"] == raw


def test_recurring_dates_and_interval_checks():
    assert calendar_date("2/29", birthday=True)["value"] == "--02-29"
    assert calendar_date("4月31日", birthday=True)["status"] == "invalid"
    assert calendar_date("2026-03-11", birthday=True)["value"] is None

    def status(a, b):
        return interval(calendar_date(a), calendar_date(b))["status"]

    assert status("2024-01-01T05:00+08:00", "2023-12-31T22:00Z") == "ok"
    assert status("2024-01-01T05:00", "2024-01-01T06:00Z") == "incomparable"
    assert status("2025-03-03", "2025-03") == "incomparable"
    assert status("2024-01-01", "") == "incomplete"
    assert status("2024-01-01", "2023-12-31") == "reversed"


def test_versions_preserve_trailing_zeroes_and_special_series():
    assert game_version(" v3.10版本 ")["value"] == "3.10"
    assert version_label("3.1") == "3.1版本" and version_label("S01") == "S01"
    assert game_version("S02")["series"] == "special"
    assert game_version(3.1)["value"] is None
    assert game_version("res1999_2026120223")["value"] is None


LUA = """-- ['编号']='0.1'
return {
  { ["编号"]="S01", ['角色']={'红弩箭','两次'}, ['日期']={'2025/8/7'} },
  { ['角色']={'狩勋女巫红弩箭','两次'}, ['编号']='4.0',
    ['心相']={'红弩箭'}, -- '不应匹配'
    ['日期']={'2026/09/26'}, ['主题']={'应门者'} }
}"""


def test_membership_preserves_domain_shapes_and_ambiguity():
    versions = parse_versions(LUA)
    assert versions[1].line == 4 and versions[1].dates == ("2026/09/26",)
    assert membership(versions, "character", "红弩箭")["value"] == "S01"
    assert membership(versions, "character", "狩勋女巫红弩箭")["value"] == "4.0"
    assert membership(versions, "psychube", "红弩箭")["value"] == "4.0"
    assert membership(versions, "psychube", "不应匹配")["status"] == "missing"
    assert membership(versions, "character", "两次") == {
        "status": "ambiguous", "value": None, "candidates": ["S01", "4.0"]}


@pytest.mark.parametrize("bad", [LUA.replace("4.0", "S01"), LUA.replace("'4.0'", "getVersion()"),
                                 LUA.replace("'两次'", "'两' .. '次'"), LUA + "\nextra()", "return {}"])
def test_unknown_lua_is_never_executed_or_guessed(bad):
    with pytest.raises(ValueError, match=VERSION):
        parse_versions(bad)


EVENT = """<!-- {{活动数据|begin=2012|end=2013}} -->
{{活动数据
| begin = 2025-01-16T10:00
| end = 2024-02-27T04:59
| extra_date = 商店时间
| condition = {{cond|pass|1ST-16}}
| begin_gl = 2025-11-23T18:00
| end_gl = 2025-12-07T17:59
}}"""
POOL = """{| class="wikitable"
| colspan="7" | '''2025年'''
|-
|[[File:卡池_测试2.jpg|200px|center]]
|测试<sub>2</sub> <br> {{st|Test}}
|{{stagv|S01}} 12/23 5:00 - 26/01/06 4:59
|}"""
STORY_TEXT = """<font color= #AB3B3A>红色数字</font>为暴雨纪年
<font color= #58B2DC>蓝色数字</font>为阿派朗岛纪年
<font color= #FFC408>黄色数字</font>为外界时空反映的年代
{{时间轴/节点
|时间=<font color= #AB3B3A>1999+1</font><br><font color= #FFC408>1978-193*暴雨</font><br><font color= #58B2DC>1999</font>
|标题=第二次暴雨
|内容=...}}"""


def test_timeline_clocks_never_mix():
    local, gl = activity_windows("活动", EVENT)
    assert local["source_ref"]["line"] == 2
    assert local["window"]["status"] == "reversed" and gl["window"]["status"] == "ok"
    assert gl["variant"] == "gl"
    assert not list(activity_windows("常驻", "{{活动数据|permanent=true}}"))
    story, = story_clocks(STORY_TEXT)
    assert story["clocks"]["暴雨纪年"]["elapsed_years"] == 1
    assert story["clocks"]["暴雨纪年"]["value"] is None
    assert story["clocks"]["外界时空反映的年代"]["raw"] == "1978-193*暴雨"
    assert story["clocks"]["阿派朗岛纪年"]["value"] == "1999"
    assert not next(story_clocks(STORY_TEXT.replace("为暴雨纪年", "")))["clocks"]


def test_pool_year_comes_from_current_table_only():
    row, unknown = pool_windows(POOL + "\n" + POOL.replace("2025年", "未知"))
    assert row["name"] == "测试" and row["subscript"] == "2" and row["versions"][0]["value"] == "S01"
    assert row["window"]["start"]["value"] == "2025-12-23T05:00"
    assert row["window"]["end"]["value"] == "2026-01-06T04:59"
    assert row["source_ref"]["time_line"] == 6
    assert unknown["window"]["status"] == "incomplete"
    ambiguous = next(pool_windows(POOL.replace("26/01", "01")))["window"]["end"]
    assert ambiguous["status"] == "ambiguous" and ambiguous["value"] is None
    assert next(pool_windows(POOL.replace("5:00", "版本更新后")))["window"]["status"] == "incomplete"


def test_spaced_file_cells_and_story_footnotes():
    for token in ("| [[文件:", "| [[File:"):
        row, = pool_windows(POOL.replace("|[[File:", token))
        assert row["window"]["status"] == "ok"
    for note in ('<ref name="清算"/>', '<ref name="清算">[[章节|清算]]</ref>'):
        node, = story_clocks(STORY_TEXT.replace("193*暴雨", "193*暴雨" + note))
        assert node["clocks"]["外界时空反映的年代"]["raw"] == "1978-193*暴雨"
        assert note in node["raw_time"]


def test_timeline_command_selects_latest_revision_and_omits_site_urls(tmp_path):
    root, out = tmp_path / "input", tmp_path / "review"
    root.mkdir()
    (root / "data_pages.jsonl").touch()
    rows = []
    for page_id, title, content, rev in [(1, "活动", EVENT, 1), (2, POOLS, POOL, 2), (3, STORY, STORY_TEXT, 3),
                                         (4, "旧活动", EVENT, 1), (4, "旧活动", "移除", 2)]:
        rows.append(json.dumps({"site": "test", "pageid": page_id, "revid": rev, "title": title, "content": content,
                                "source_url": "https://example.test", "content_sha256": hashlib.sha256(content.encode()).hexdigest()}))
    (root / "wikitext.jsonl").write_text("\n".join(rows), encoding="utf8")
    main(["--raw-root", str(root), "--output-dir", str(out), "--domain", "timeline", "--review"])
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert manifest["counts"] == {"activity_ok": 1, "activity_reversed": 1, "pool_ok": 1, "story_mapped": 1}
    assert "https://" not in (out / "sources.json").read_text(encoding="utf8")
    failed = tmp_path / "unsupported"
    (root / "wikitext.jsonl").write_text("\n".join(rows[:2]), encoding="utf8")
    with pytest.raises(SystemExit):
        main(["--raw-root", str(root), "--output-dir", str(failed), "--domain", "timeline", "--review"])
    assert not (failed / "manifest.json").exists()
