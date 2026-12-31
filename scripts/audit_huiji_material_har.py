"""Audit local Huiji captures and plan missing pages. Does not fetch URLs or build dossiers.

Run as python -m scripts.audit_huiji_material_har (optional dependency: beautifulsoup4).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from src.corpus.core.manifest import require_empty, write_json
from src.corpus.core.snapshot import Snapshot, file_title
from src.corpus.har_previews import _source_path, _valid_image
from src.corpus.parsers.material import resolve_material
from src.corpus.parsers.psychube import WIKI_PAGES, review_ascension


LEVEL_COSTS = "Data:Character cosume.json"


def currency_targets(src, review):
    """Identify the currency cards by the costs in this snapshot, then check detail IDs."""
    levels = src.record(LEVEL_COSTS)
    if not levels:
        raise ValueError(f"缺少角色升级消耗表 {LEVEL_COSTS}")
    codes = {code for group in levels.values() for level in group
             for code in level["cosume"].split("|") if code.startswith("2#")}
    targets = {}

    def add(item):
        if not item or not item["name"]:
            raise ValueError("无法核验养成货币")
        code = f"{item['type']}#{item['item_id']}"
        if targets.setdefault(item["name"], code) != code:
            raise ValueError(f"养成货币同名异号 {item['name']}")

    for code in sorted(codes):
        add(resolve_material(src, code))
    for stages in review["rules"].values():
        for stage in stages:
            for item in stage["materials"]:
                if item["type"] == 2:
                    add(item)
    return targets


def list_items(main, currencies=None):
    """Subtypes come from the site's filter controls, not visibility or the name of a data table."""
    categories = {}
    for f in main.select(".tabber-filter-item[data-subtype]"):
        label = f.get_text(strip=True)
        if label.endswith("材料"):
            for key in f["data-subtype"].split():
                categories[key] = label
    if not categories:
        raise ValueError("物品列表缺少材料分类")
    currencies = currencies or {}
    rows = {}
    for card in main.select(".character-list-block[data-subtype]"):
        category = categories.get(card["data-subtype"])
        label = card.get_text(strip=True)
        currency_id = currencies.get(label) if card["data-subtype"] == "-2" else None
        if not category and not currency_id:
            continue
        link = card.select_one("a[href]")
        image = card.select_one(".item-link-img img[src]")
        if not link or not image or not link["href"].startswith("/wiki/"):
            raise ValueError(f"条目缺少详情页或图标 {label}")
        title = unquote(link["href"][6:])
        if title in rows or title != label:
            raise ValueError(f"物品名和目标页需要核对 {label} / {title}")
        images = [unquote(urlsplit(i["src"]).path.split("/")[-1]) for i in card.select("img[src]")]
        rows[title] = {"name": label, "category": category or "货币", "template": "物品数据",
                       "images": images, "icon": unquote(urlsplit(image["src"]).path.split("/")[-1])}
        if currency_id:
            rows[title]["id"] = currency_id
    missing = [name for name, code in currencies.items() if rows.get(name, {}).get("id") != code]
    if missing:
        raise ValueError("物品列表缺少养成货币 " + "、".join(missing))
    return rows


def detail(main):
    # Popover cards can contain additional headings, links, quantities and entire nested tables.
    item = main.select_one(":scope > .item-infobox .item-infobox-content")
    if item:
        title = item.select_one(":scope > .serif")
        number = re.search(r"编号ID[：:]\s*(\d+#\d+)", title.get_text(" ", strip=True)) if title else None
        if not number:
            return None
        sections = [s.get_text(strip=True) for s in item.select(":scope > .item-infobox-subtitle")]
        return {"template": "物品数据", "id": number[1], "sections": sections}
    equip = main.select_one(":scope > .psych-page > .equip-infobox")
    if equip:
        number = re.search(r"编号ID[：:]\s*(\d+)", equip.get_text(" ", strip=True))
        if not number:
            return None
        sections = [s.get_text(" ", strip=True) for s in equip.select(".equip-infobox-title")]
        if main.select_one(":scope > .psych-page > .gallery"):
            sections.append("画廊")
        return {"template": "心相数据", "id": number[1], "sections": sections}


def inspect_hars(folder, currencies=None):
    details, images, inputs, rows = {}, defaultdict(list), [], {}
    for path in sorted([*folder.glob("*.har"), *(folder / "补抓").glob("*.har")]):
        raw = path.read_bytes()
        entries = json.loads(raw)["log"]["entries"]
        relative = path.relative_to(folder).as_posix()
        titles = []
        for i, entry in enumerate(entries):
            request, response = entry["request"], entry["response"]
            content = response.get("content", {})
            text = content.get("text")
            if request["method"] != "GET" or response["status"] != 200 or not text:
                continue
            url = request["url"]
            cdn = _source_path(url)
            if cdn and cdn[0].startswith("/res1999/uploads/") and content.get("encoding") == "base64":
                filename = unquote(cdn[0].split("/")[-1])
                if content.get("mimeType") in ("image/png", "image/webp"):
                    images[file_title(filename)].append((relative, i, cdn, entry))
                continue
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or parsed.netloc != "res1999.huijiwiki.com" or parsed.query
                    or not parsed.path.startswith("/wiki/") or not content.get("mimeType", "").startswith("text/html")):
                continue
            if content.get("encoding") == "base64":
                text = base64.b64decode(text, validate=True).decode("utf8")
            main = BeautifulSoup(text, "html.parser").select_one(".mw-parser-output")
            if not main:
                continue
            title = unquote(parsed.path[6:])
            if title == "物品列表":
                if rows:
                    raise ValueError("存在多份物品列表正文，请限定同一次采集")
                rows = list_items(main, currencies)
            elif summary := detail(main):
                if title in details and details[title]["id"] != summary["id"]:
                    raise ValueError(f"详情页编号冲突 {title}")
                details[title] = {**summary, "file": relative, "entry": i}
            else:
                continue
            titles.append(title)
        inputs.append({"file": relative, "sha256": hashlib.sha256(raw).hexdigest(), "pages": titles})
    if not rows:
        raise ValueError("缺少物品列表的 HTML 正文")
    return rows, details, images, inputs


def add_snapshot(rows, src, review):
    wiki = "wikitext.jsonl"
    groups = {"experience_material": "心相经验材料", "amplification_material": "心相增幅材料"}
    for record in review["records"]:
        if record["kind"] not in groups:
            continue
        title = record["name"]
        if title in rows:
            raise ValueError(f"物品列表和心相材料同名 {title}")
        data = src.record(record["source_ref"]["source"])
        icon = data["icon"]
        cover = f"Equipment_suit-{icon}.png"
        rows[title] = {"name": title, "category": groups[record["kind"]], "template": "心相数据",
                       "id": str(record["id"]), "icon": cover, "images": [
                           cover, "Img_star.png", *[f"Handbook_equip{i}-{icon}{i}.png" for i in range(1, 5)]]}
    src.index(wiki, set(rows))
    for title, row in rows.items():
        page = src.record(title, wiki=True, report_missing=False)
        if page:
            row["snapshot_revision"] = src.sources[title]["revision"]
            if not re.match(r"\{\{\s*" + row["template"] + r"\s*(?:\||\}\})", page):
                raise ValueError(f"模板需复核 {title}")
    return {t: src.sources[t]["revision"] for t in sorted(WIKI_PAGES | {"模块:Item/Infobox"})}


def clean_image(entry, data):
    """Keep response bytes and timing only, with no credentials, initiator, redirects or query strings."""
    resp = entry["response"]
    common = {"httpVersion": resp.get("httpVersion", ""), "headers": [], "cookies": [], "headersSize": -1}
    return {"startedDateTime": entry["startedDateTime"], "time": entry["time"], "cache": {},
            "timings": {k: entry["timings"][k] for k in ("blocked", "dns", "connect", "send", "wait", "receive", "ssl")
                        if k in entry["timings"]},
            "request": {**common, "method": "GET", "url": entry["request"]["url"], "queryString": [], "bodySize": 0},
            "response": {**common, "status": 200, "statusText": "OK", "bodySize": len(data), "redirectURL": "",
                         "content": {"size": len(data), "mimeType": resp["content"]["mimeType"],
                                     "text": resp["content"]["text"], "encoding": "base64"}}}


def collect_images(rows, catalog, images):
    selected, evidence = [], {}
    for filename in sorted({name for row in rows.values() for name in row["images"]}):
        key = file_title(filename)
        source = catalog.get(("res1999", key))
        if not source or source.get("ambiguous") or not (origin := _source_path(source["url"])):
            continue
        sha1, mime, size = source["identity"]
        choices = defaultdict(dict)
        for path, i, (cdn, width), entry in images.get(key, []):
            if cdn != origin[0]:
                continue
            body = entry["response"]["content"]
            try:
                data = base64.b64decode(body["text"], validate=True)
            except ValueError:
                continue
            if not _valid_image(data, body["mimeType"]):
                continue
            if not width and (hashlib.sha1(data).hexdigest(), body["mimeType"], len(data)) != (sha1, mime, size):
                continue
            choices[width].setdefault(hashlib.sha256(data).hexdigest(), (path, i, data, entry))
        if not choices:
            continue
        width = 0 if 0 in choices else max(choices)
        if len(choices[width]) != 1:
            continue
        digest, (path, i, data, entry) = next(iter(choices[width].items()))
        evidence[filename] = {"kind": "thumbnail" if width else "original", "file": path, "entry": i,
                              "media_id": "media:sha1:" + sha1, "sha256": digest, "export_entry": len(selected)}
        selected.append(clean_image(entry, data))
    return evidence, {"log": {"version": "1.2", "creator": {"name": "material-har-filter", "version": "1"},
                              "entries": selected}}


def finalize(rows, details, evidence):
    for title, row in rows.items():
        page = details.get(title)
        if page:
            if page["template"] != row["template"] or page["id"] != row.get("id", page["id"]):
                raise ValueError(f"详情页身份有冲突 {title}")
            row["page"] = page
        row["image_status"] = evidence.get(row["icon"], {}).get("kind")
    priority = {"心相材料", "货币", "心相经验材料", "心相增幅材料"}
    return sorted(rows.values(), key=lambda r: r["category"] not in priority)


def report(plan):
    rows = plan["targets"]
    total = len(rows)
    done = sum("page" in r for r in rows)
    lines = ["# 材料页面采集核对", "",
             f"物品列表的材料分类、角色升级及心相升维货币和心相表中的材料共 {total} 页。"
             f"已核对 {done} 页正文，待补 {total-done} 页。", "",
             "| 分类 | 目标 | 有详情正文 | 有主图原图 | 有快照模板 |", "| --- | ---: | ---: | ---: | ---: |"]
    for group, count in Counter(r["category"] for r in rows).items():
        group_rows = [r for r in rows if r["category"] == group]
        lines.append(f"| {group} | {count} | {sum('page' in r for r in group_rows)} | "
                     f"{sum(r['image_status'] == 'original' for r in group_rows)} | "
                     f"{sum('snapshot_revision' in r for r in group_rows)} |")
    lines.extend(["", "## 页面与图片", "",
                  "| 名称 | 分类 | 模板 | 快照修订 | 详情页来源 | 图标或立绘 |",
                  "| --- | --- | --- | --- | --- | --- |"])
    for r in rows:
        status = {"original": "原图", "thumbnail": "缩略图", None: "—"}[r["image_status"]]
        name = r["name"].replace("|", r"\|")
        lines.append(f"| {name} | {r['category']} | {r['template']} | {r.get('snapshot_revision','—')} | "
                     f"{r.get('page', {}).get('file','—')} | {status} |")
    return "\n".join(lines) + "\n"


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--har-dir", type=Path, required=True)
    args.add_argument("--raw-root", type=Path, required=True)
    args.add_argument("--output-dir", type=Path, required=True)
    opts = args.parse_args()
    out = opts.output_dir.resolve()
    if out.is_relative_to(opts.raw_root.resolve()):
        args.error("请使用快照以外的核对目录")
    require_empty(out)
    src = Snapshot(opts.raw_root)
    src.index("wikitext.jsonl", WIKI_PAGES | {"模块:Item/Infobox"})
    src.record("模块:Item/Infobox", wiki=True)
    review = review_ascension(src)
    rows, details, images, inputs = inspect_hars(opts.har_dir, currency_targets(src, review))
    modules = add_snapshot(rows, src, review)
    evidence, har = collect_images(rows, src.media_index(), images)
    targets = finalize(rows, details, evidence)
    plan = {"snapshot": opts.raw_root.name, "modules": modules, "inputs": inputs, "targets": targets,
            "level_costs": {"source": LEVEL_COSTS, "revision": src.sources[LEVEL_COSTS]["revision"]},
            "evidence": evidence}
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "material-images.har", har)
    (out / "README.md").write_text(report(plan), encoding="utf8", newline="\n")
    write_json(out / "capture-plan.json", plan)
    print(f"目标 {len(targets)}，已有正文 {sum('page' in r for r in targets)}，图片 {len(evidence)}")


if __name__ == "__main__":
    main()
