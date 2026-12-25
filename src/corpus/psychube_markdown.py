"""Human-readable views of the exact JSON records used for retrieval and review."""
from __future__ import annotations

import json
import re
from collections import Counter
from functools import partial
from html import escape

from .core.source import resolve_path
from .dossier_markdown import entry_lines


def material_stem(key, name):
    return key.replace(":", "-").replace("/", "-") + "-" + name


def _material_label(key, name):
    return f"[{name}](../materials/{material_stem(key, name)}.md)"


def _media_summary(counts):
    labels = {"local_verified": "命中本地索引", "source_only": "仅有来源哈希", "catalog_only": "仅有对象记录",
              "unmatched": "缺少来源", "conflict": "哈希或大小冲突"}
    return "，".join(f"{counts[key]} 处{label}" for key, label in labels.items() if counts.get(key))


def _text(value):
    return re.sub(r"(?<=[\w%】）)])\*(?=[+-]?\d)", r"\\*", value).replace("\n", "  \n")


def _heading(doc, name):
    title = doc.get("section_titles", {}).get(name)
    return f"## {name} / {title['en']}" if title else f"## {name}"


def _table(header, rows):
    def line(values):
        return "| " + " | ".join(str(v) for v in values) + " |"
    return [line(header), line(["---"] + ["---:"] * (len(header) - 1)), *map(line, rows), ""]


def _growth_body(doc):
    growth, totals = doc["growth"], doc["totals"]
    name = doc["psychube"]["name"]
    levels = growth["levels"]
    boundaries = {s["level"] for s in doc["ascensions"]}
    milestones = [row for row in levels if row["level"] in (1, len(levels))
                  or row["level"] in boundaries or row["level"] - 1 in boundaries]
    lines = [_heading(doc, "详情"), "", "### 基础属性", ""]
    for row in milestones:
        stats = "、".join(f"{growth['attributes'][k]['name']} {v}" for k, v in row["base"].items())
        lines.append(f"{name} {row['level']} 级的基础属性为{stats}。")
    lines.append("")
    if growth["bonus_ranges"]:
        lines += ["### 额外属性", ""]
        for row in growth["bonus_ranges"]:
            for key, value in row["percent"].items():
                label = growth["attributes"][key]["name"]
                span = f"{row['from_level']}～{row['to_level']} 级"
                lines.append(f"{name}在 {span}的额外属性为{label} {value:+g}%。")
        lines.append("")
    lines += ["### 强化消耗", ""]
    for row in milestones:
        lines.append(f"{name}强化至 {row['level']} 级累计消耗 {row['total_exp']} 经验、"
                     f"{row['total_coins']} 利齿子儿。")
    lines += ["", _heading(doc, "升维素材"), ""]
    for stage in doc["ascensions"]:
        item, coin = stage["materials"]
        lines.append(f"{name} {stage['level']} 级升维消耗{item['name']} ×{item['quantity']}、"
                     f"{coin['quantity']} {coin['name']}。")
    lines.append("")
    costs = "、".join(f"{v['name']} ×{v['quantity']:,}" for v in totals["ascension"].values())
    lines += [f"- **升维合计**　{costs}",
              f"- **从 1 级培养至 {len(levels)} 级**　强化需要 {totals['strengthen_exp']:,} 经验。"
              f"强化与升维共需 {totals['combined_coins']:,} 利齿子儿。", "",
              _heading(doc, "印刻"), "", f"将{name}用作印刻材料时，可提供 {growth['feed_exp']:,} 经验。", ""]
    return lines


def _amplification_body(doc):
    amp = doc["amplification"]
    if not amp["effects"]:
        return []
    lines = [_heading(doc, "增幅") + (f" · {amp['name']}" if amp["name"] else ""), ""]
    for effect in amp["effects"]:
        level = effect["level"]
        lines.extend([f"### {doc['psychube']['name']} · 增幅 {level}", "", _text(effect["text"]), ""])
        for note in amp["statuses"]:
            if level in note["levels"]:
                lines.extend([f"**{note['title']}**　{_text(note['text'])}", ""])
    if amp["materials"]:
        lines.extend(["### 增幅材料", ""])
        for item in amp["materials"]:
            lines.extend([f"**{item['name']}**　{item['description']}", ""])
    return lines


def render_body(doc):
    """Projection for retrieval. Never parse the reader's Markdown to obtain facts."""
    identity, time = doc["psychube"], doc["time"]
    version = time["version_membership"]["value"]
    released = time["release_date"]["value"]
    tags = "、".join(t["name"] for t in identity["tags"])
    roles = "、".join(r["name"] for r in doc["recommended_by"])
    title = " / ".join(filter(None, [identity["name"], identity["name_en"]]))
    lines = [f"# {title}", "", "## 基本信息", "", f"- **稀有度**　{identity['stars']} 星"]
    if version:
        lines.append(f"- **收录版本**　{version}版本")
    if released:
        lines.append(f"- **实装日期**　{released}")
    if tags:
        lines.append(f"- **定位**　{tags}")
    if identity["limited_label"]:
        lines.append("- **是否限定**　是")
    for record in doc["acquisitions"]:
        lines.append(f"- **获取途径**　{record['text']}")
    if roles:
        lines.append(f"- **推荐此心相的角色**　{roles}")
    lines.extend(["", _heading(doc, "印象"), "", _text(doc["impression"]["text"]), ""])
    return "\n".join([*lines, *_amplification_body(doc), *_growth_body(doc)])


def render_material_body(doc):
    info = doc["material"]
    title = " / ".join(filter(None, (info["name"], info["name_en"])))
    lines = [f"# {title}", ""]
    profile = next(s["entries"] for s in doc["sections"] if s["key"] == "profile")
    for node in profile:
        if node["text"] and node["kind"] != "acquisition":
            label = "用途" if node["kind"] == info["kind"] else node["title"]
            lines += [f"## {label}", "", _text(node["text"]), ""]
    sources = [node["text"] for node in profile if node["kind"] == "acquisition"]
    if sources:
        lines += ["## 获取途径", "", "、".join(sources), ""]
    return "\n".join(lines)


def _tree(value, depth=0):
    """Preserve object order, array positions, types, empty containers and source markup."""
    items = value.items() if isinstance(value, dict) else enumerate(value)
    for key, child in items:
        label = f"[{key}]" if isinstance(value, list) else key
        prefix = "  " * depth + f"- `{label}`"
        if isinstance(child, (list, dict)) and child:
            yield prefix
            yield from _tree(child, depth + 1)
        else:
            # Raw wikitext is data. It must not become a link, HTML or an active template.
            literal = escape(json.dumps(child, ensure_ascii=False), quote=False)
            literal = re.sub(r"[\\`*_\[{\]~]", lambda m: f"&#{ord(m[0])};", literal)
            yield f"{prefix} <code>{literal}</code>"


def _fold(label, fields):
    return [f"<details><summary><code>{escape(label)}</code></summary>", "", *_tree(fields), "", "</details>", ""]


def _image_labels(node, previews):
    links = []
    for image in node.get("media", {}).get("images", []):
        path = previews.get(image["ref_id"])
        if not path:
            if image["media_id"] and image["media_status"] != "conflict":
                links.append(image["label"])
            continue
        match = re.fullmatch(r"media/previews/([0-9a-f]{64})\.(png|webp)", path)
        if not match:
            raise ValueError(f"图片预览路径不合法 {path}")
        if capture := image.get("preview"):
            valid = (image["media_status"] not in ("conflict", "unmatched")
                     and capture["source_media_id"] == image["media_id"]
                     and capture["sha256"] == match[1] and capture["mime"] == f"image/{match[2]}")
        else:
            valid = (image["media_status"] == "local_verified" and match[2] == "png"
                     and image["resource_id"] == f"resource:sha256:{match[1]}")
        if not valid:
            raise ValueError(f"图片预览路径不合法 {path}")
        links.append(f"[{image['label']}](../../{path})")
    return " · ".join(links)


def _entry_content(node, *, link_materials):
    label, text = node["title"], node["text"]
    data = node.get("data", {})
    kind = node.get("kind")
    if kind == "material_usage":
        identifier = data["subject"].split(":")[1]
        label = f"[{label}](../psychubes/{identifier}-{label}.md)"
    elif link_materials and kind in ("refine_material", "item", "amplification_material"):
        label = _material_label(data["material_entity_id"], label)
    elif link_materials and kind == "ascension":
        for item in data["materials"]:
            text = text.replace(item["name"], _material_label(item["entity_id"], item["name"]), 1)
    return label, text.replace("\n", "  \n")


def _level_table(doc, nodes):
    rows = [resolve_path(doc, node["data"]["record_path"]) for node in nodes]
    keys = list(rows[0]["base"])
    labels = [doc["growth"]["attributes"][key]["name"] for key in keys]
    header = ["等级", *labels, "强化经验", "强化利齿子儿", "累计强化经验", "累计强化利齿子儿"]
    values = ([row["level"], *(row["base"][key] for key in keys), row["exp"], row["coins"],
               row["total_exp"], row["total_coins"]] for row in rows)
    return _table(header, values)


def render_dossier(doc, *, previews=None, link_materials=False):
    """The section tree defines the visible order and parentage for both kinds of dossier."""
    domain = "psychube" if "psychube" in doc else "material"
    identity = doc[domain]
    title = " / ".join(filter(None, (identity["name"], identity.get("name_en"))))
    lines = [f"# {title}", ""]
    previews = previews or {}
    format_entry = partial(_entry_content, link_materials=link_materials)

    def media_labels(node):
        if images := _image_labels(node, previews):
            yield ("图片链接" if "](" in images else "图片"), images

    for section in doc["sections"]:
        heading = "## " + section["title"]
        if "art" in doc:  # Older samples stored only the row pointer in each level entry.
            heading = _heading(doc, section["title"])
            if section["key"] == "amplification" and doc["amplification"]["name"]:
                heading += " · " + doc["amplification"]["name"]
            if section["key"] == "strengthen":
                lines.extend([heading, "", *_level_table(doc, section["entries"])])
                continue
        lines.extend([heading, ""])
        for node in section["entries"]:
            if node.get("kind") == "gallery" and not _image_labels(node, previews):
                continue
            lines.extend(entry_lines(node, format_entry=format_entry, media_labels=media_labels))
        lines.append("")
    if links := _image_labels(doc.get("art", {}), previews):
        lines.extend(["## 图片", "", links, ""])
    if "raw" in identity:
        lines.extend(_fold(f"{domain}.raw", identity["raw"]))
    return "\n".join(lines)


render_material = render_dossier


def render_index(manifest):
    counts = manifest["counts"]
    lines = ["# 心相档案" if manifest["scope"] == "psychube" else "# 心相档案样本", "",
             f"快照 `{manifest['source_snapshot']}`，共 {counts['documents']} 件心相，"
             f"{counts['effects']} 条增幅效果，{counts['levels']} 条逐级成长记录。", "",
             "[切片前正文预览](audit/body-preview.md) · [时间核对](audit/time.md) · "
             "[实体与关系](relations/README.md) · [图片绑定](media/bindings.jsonl) · "
             "[校验明细](audit/verification.json)", "",
             "| 心相档案 | 稀有度 | 收录版本 | 增幅档数 | 推荐角色数 | 获取途径 | 离线图片 | 结构化档案 |",
             "| --- | ---: | --- | ---: | ---: | --- | --- | --- |"]
    warnings = []
    for row in manifest["documents"]:
        name = row["name"]
        preview = f"[查看 {len(set(row['previews'].values()))} 张]({row['markdown']})" if row["previews"] else "待补"
        lines.append(f"| [{name}]({row['markdown']}) | {row['stars']} 星 | {row['version'] or '—'} | "
                     f"{row['effects']} | {row['recommendations']} | {'有记录' if row['acquisitions'] else '未注明'} | "
                     f"{preview} | [JSON]({row['entity']}) |")
        if row["secondary"]:
            warnings.append(f"《{name}》另有 {row['secondary']} 条 `baseDesc2`。增幅模块只显示 `baseDesc`，"
                            "第二段单独放在 JSON 的 `unverified_baseDesc2` 中，暂不作生效依据。")
        if row["wording_changes"]:
            levels = "、".join(map(str, row["wording_changes"]))
            warnings.append(f"《{name}》增幅 {levels} 的文字与前一级存在非数值差异，请对照原文。")
        if row["raw_amplify"]:
            warnings.append(f"《{name}》的 `amplify` 为 {row['raw_amplify']}。保留全部增幅描述，"
                            "初始增幅等级和实际消耗待核对。")
        if row["mentions"]:
            warnings.append(f"《{name}》的增幅描述提及{'、'.join(row['mentions'])}，具体条件见各级效果。")
    if manifest.get("materials"):
        lines.extend(["", "## 本批引用的材料", "",
                      "[材料正文预览](audit/material-body-preview.md) · [材料图片绑定](media/material-bindings.jsonl)", "",
                      "| 材料档案 | 引用心相数 | 结构化档案 |", "| --- | ---: | --- |"])
        for item in manifest["materials"]:
            lines.append(f"| [{item['name']}]({item['markdown']}) | {item['used_by']} | [JSON]({item['entity']}) |")
    elif manifest.get("material_usage"):
        lines.extend(["", "## 材料引用统计", "",
                      "| 名称 | 编号 | 关系 | 引用心相数（去重） |", "| --- | --- | --- | ---: |"])
        labels = {"consumes": "升维消耗", "refine_material": "可用于增幅"}
        for item in manifest["material_usage"]:
            relation = labels[item["predicate"]]
            lines.append(f"| {item['name']} | `{item['entity_id']}` | {relation} | {item['used_by']} |")
    media = Counter(manifest["media"]["by_status"]) + Counter(manifest.get("material_media", {}).get("by_status", {}))
    lines.extend(["", "## 核对说明", "",
                  "状态说明随每档增幅展开，切片前正文预览保留各档直接引用的状态。", "",
                  "角色推荐只取正式角色的推荐栏。获取途径保留版本页记载的条件，不能据此判断当前仍然开放。"
                  "强化、升维与增幅分别处理。额外属性区间沿用图鉴的显示方式。", "",
                  "Markdown 按 JSON 栏目展示，原始字段可在文末展开。移动批次时请保留 `media/previews/`。", "",
                  f"共 {sum(media.values())} 处图片引用，"
                  + _media_summary(media) + f"。本批生成 {counts['preview_links']} 个离线链接。", ""])
    if "preview_har" in manifest["inputs"]:
        captures = Counter()
        for row in manifest["documents"] + manifest["materials"]:
            captures.update(row["capture_previews"])
        lines.extend([f"其中 {captures['original']} 处使用 HAR 中与快照一致的原图，"
                      f"{captures['thumbnail']} 处使用 HAR 缩略图。原图绑定独立核对。", ""])
    lines.extend(f"- {note}" for note in warnings)
    return "\n".join(lines) + "\n"
