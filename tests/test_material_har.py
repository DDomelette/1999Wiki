"""Offline checks only. Browser capture is optional and does not need live wiki access here."""
import base64
import hashlib
import json

import pytest

pytest.importorskip("bs4")

from scripts.audit_huiji_material_har import LEVEL_COSTS, collect_images, currency_targets, finalize, inspect_hars
from src.corpus.core.snapshot import Snapshot
from src.corpus.har_previews import HarPreviews


def response(url, mime, text):
    return {"startedDateTime": "2026-12-25T00:00:00Z", "time": 3, "timings": {"send": 1, "wait": 1, "receive": 1},
            "request": {"url": url, "method": "GET", "headers": [{"name": "Cookie", "value": "private"}]},
            "response": {"status": 200, "cookies": [{"name": "private"}],
                         "content": {"mimeType": mime, "text": text}}}


def wiki(title, content):
    return response("https://res1999.huijiwiki.com/wiki/" + title, "text/html",
                    '<div class="mw-parser-output">' + content + '</div>')


def test_list_filters_and_real_page_content_win_over_filenames(tmp_path):
    listing = wiki("物品列表", """
        <div class="tabber-filter-item" data-subtype="11">洞悉材料</div>
        <div class="character-list-block" data-subtype="11" data-isshow="0">
            <a href="/wiki/银"><span class="item-link-img"><img src="/Item-2.png"></span>银</a></div>
        <div class="character-list-block" data-subtype="17">头像</div>""")
    item = wiki("银", """
        <div class="item-infobox"><div class="item-infobox-content">
          <div class="serif">银 编号ID： 1#2</div>
          <span class="item-infobox-subtitle">来源</span>
          <div><span class="item-infobox-subtitle">内含</span></div>
          <span class="item-infobox-subtitle">配方</span></div></div>""")
    exp = wiki("掠影", """
        <div class="psych-page"><div class="equip-infobox">
        <div class="equip-infobox-title">印刻 <small>Engrave</small></div>编号ID：999</div>
        <ul class="gallery"></ul></div>""")
    failed = wiki("偏振", "Just a moment")
    failed["response"]["status"] = 403
    (tmp_path / "偏振.har").write_text(json.dumps({"log": {"entries": [listing, item, exp, failed]}}))
    rows, pages, _, _ = inspect_hars(tmp_path)
    assert set(rows) == {"银"} and set(pages) == {"银", "掠影"}
    assert pages["银"]["sections"] == ["来源", "配方"]
    assert pages["掠影"]["sections"] == ["印刻 Engrave", "画廊"]
    assert finalize(rows, pages, {})[0]["page"]["id"] == "1#2"


def test_currencies_follow_level_and_ascension_costs_and_check_the_detail_id(tmp_path):
    src = Snapshot(tmp_path, index_data=False)
    src.cache["data_pages.jsonl", LEVEL_COSTS] = {"1": [{"cosume": "2#5#50|1#7#1"}, {"cosume": "2#5#80"}]}
    src.cache["data_pages.jsonl", "Data:Item/2/5.json"] = {"id": "2/5", "name": "微尘"}
    costs = [{"type": 2, "item_id": 42, "name": "升维货币"}, {"type": 1, "item_id": 7, "name": "偏振"}]
    currencies = currency_targets(src, {"rules": {4: [{"materials": costs}]}})
    assert currencies == {"微尘": "2#5", "升维货币": "2#42"}

    cards = "".join(f'<div class="character-list-block" data-subtype="-2"><a href="/wiki/{name}">'
                    f'<span class="item-link-img"><img src="/{name}.png"></span>{name}</a></div>'
                    for name in ("微尘", "升维货币", "其他货币"))
    listing = wiki("物品列表", '<div class="tabber-filter-item" data-subtype="11">洞悉材料</div>' + cards)
    page = wiki("微尘", """
        <div class="item-infobox"><div class="item-infobox-content">
          <div class="serif">微尘 编号ID： 2#5</div>
          <span class="item-infobox-subtitle">来源</span></div></div>""")
    path = tmp_path / "补录.har"
    path.write_text(json.dumps({"log": {"entries": [listing, page]}}), encoding="utf-8-sig")
    rows, pages, _, inputs = inspect_hars(tmp_path, currencies)
    assert inputs == [{"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "pages": ["物品列表", "微尘"]}]
    assert {name: row["id"] for name, row in rows.items()} == currencies
    assert all(row["category"] == "货币" for row in rows.values())
    with pytest.raises(ValueError, match="详情页身份有冲突 微尘"):
        finalize(rows, {"微尘": {**pages["微尘"], "id": "2#3"}}, {})
    finalize(rows, pages, {})
    assert rows["微尘"]["page"]["sections"] == ["来源"]
    assert "page" not in rows["升维货币"]
    with pytest.raises(ValueError, match="物品列表缺少养成货币 新币"):
        inspect_hars(tmp_path, {**currencies, "新币": "2#7"})


def test_filtered_har_only_keeps_hash_checked_public_bytes(tmp_path):
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    url = "https://huiji-public.huijistatic.com/res1999/uploads/1/12/Icon.png"
    entry = response(url, "image/png", base64.b64encode(png).decode())
    entry["response"]["content"]["encoding"] = "base64"
    sources = {("res1999", "Icon.png"): {"url": url, "identity": ("0" * 40, "image/png", len(png))}}
    images = {"Icon.png": [("capture.har", 1, ("/res1999/uploads/1/12/Icon.png", 0), entry)]}
    rows = {"item": {"images": ["Icon.png"]}}
    assert not collect_images(rows, sources, images)[0]
    digest = hashlib.sha1(png).hexdigest()
    sources["res1999", "Icon.png"]["identity"] = (digest, "image/png", len(png))
    proof, har = collect_images(rows, sources, images)
    assert proof["Icon.png"]["kind"] == "original"
    assert "private" not in json.dumps(har)
    path = tmp_path / "filtered.har"
    path.write_text(json.dumps(har))
    data, _ = HarPreviews(path).match({"url": url, "sha1": digest, "size": len(png), "mime": "image/png"})
    assert data == png
