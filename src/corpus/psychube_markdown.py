"""Human-readable views of the exact JSON records used for retrieval and review."""
from __future__ import annotations

import re
from collections import Counter

from .dossier_media import document_images


def material_stem(key, name):
    return key.replace(":", "-").replace("/", "-") + "-" + name


def _material_label(item, reader):
    if not reader or "entity_id" not in item:
        return item["name"]
    stem = material_stem(item["entity_id"], item["name"])
    return f"[{item['name']}](../materials/{stem}.md)"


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


def _growth(doc, *, reader):
    data, totals = doc["growth"], doc["totals"]
    name = doc["psychube"]["name"]
    levels = data["levels"]
    keys = list(levels[0]["base"])
    labels = [data["attributes"][key]["name"] for key in keys]
    boundaries = {s["level"] for s in doc["ascensions"]}
    milestones = [row for row in levels if row["level"] in (1, len(levels))
                  or row["level"] in boundaries or row["level"] - 1 in boundaries]
    lines = [_heading(doc, "详情"), "", "### 基础属性", ""]
    if reader:
        lines += _table(["等级", *labels], (
            [row["level"], *(f"{row['base'][k]:,}" for k in keys)] for row in milestones))
    else:
        for row in milestones:
            stats = "、".join(f"{label} {row['base'][k]}" for label, k in zip(labels, keys))
            lines.append(f"{name} {row['level']} 级的基础属性为{stats}。")
        lines.append("")

    if bonuses := data["bonus_ranges"]:
        key = next(iter(bonuses[0]["percent"]))
        label = data["attributes"][key]["name"]
        ranges = [(f"{row['from_level']}～{row['to_level']} 级", f"{row['percent'][key]:+g}%")
                  for row in bonuses]
        lines += ["### 额外属性", ""]
        if reader:
            lines += _table(["等级区间", label], ranges)
        else:
            lines.extend(f"{name}在 {span}的额外属性为{label} {amount}。" for span, amount in ranges)
            lines.append("")
    elif reader:
        lines += ["当前数据未配置额外百分比属性。", ""]

    lines += ["### 强化消耗", ""]
    if reader:
        lines += _table(["等级", "累计强化经验", "累计强化利齿子儿"], (
            [row["level"], f"{row['total_exp']:,}", f"{row['total_coins']:,}"] for row in milestones))
    else:
        for row in milestones:
            lines.append(f"{name}强化至 {row['level']} 级累计消耗 {row['total_exp']} 经验、"
                         f"{row['total_coins']} 利齿子儿。")
        lines.append("")

    lines += [_heading(doc, "升维素材"), ""]
    materials = []
    for stage in doc["ascensions"]:
        item, coin = stage["materials"]
        label = _material_label(item, reader)
        materials.append((f"{stage['level']} 级", f"{label} ×{item['quantity']}", coin["quantity"]))
    if reader:
        currency = doc["ascensions"][0]["materials"][1]
        lines += _table(["升维等级", "升维材料", _material_label(currency, reader)],
                        ([level, item, f"{coin:,}"] for level, item, coin in materials))
    else:
        lines.extend(f"{name} {level}升维消耗{item}、{coin} 利齿子儿。" for level, item, coin in materials)
        lines.append("")
    costs = "、".join(f"{v['name']} ×{v['quantity']:,}" for v in totals["ascension"].values())
    lines += [f"- **升维合计**　{costs}",
              f"- **从 1 级培养至 {len(levels)} 级**　强化需要 {totals['strengthen_exp']:,} 经验。"
              f"强化与升维共需 {totals['combined_coins']:,} 利齿子儿。", "",
              _heading(doc, "印刻"), "", f"将{name}用作印刻材料时，可提供 {data['feed_exp']:,} 经验。", ""]
    return lines


def _amplify(doc, *, reader):
    amp = doc["amplification"]
    result = [_heading(doc, "增幅") + (f" · {amp['name']}" if amp["name"] else ""), ""]
    if not amp["effects"]:
        return result + ["当前数据未配置增幅技能。", ""]
    # Older v1 samples have the referenced terms on effects only.
    notes_by_level = {}
    titles = Counter(note["title"].lower() for note in amp["statuses"])
    for note in amp["statuses"]:
        levels = note.get("levels")
        if levels is None:
            levels = [e["level"] for e in amp["effects"] if note["title"] in e["terms"]]
        for index, level in enumerate(levels):
            notes_by_level.setdefault(level, []).append((note, index == 0))
    for effect in amp["effects"]:
        level = effect["level"]
        text = _text(effect["text"])
        notes = notes_by_level.get(level, [])
        if reader:
            for note, _ in notes:
                label = note["title"]
                anchor = label.lower()
                if titles[anchor] == 1 and re.fullmatch(r"\w+", anchor):
                    text = text.replace(f"【{label}】", f"[【{label}】](#{anchor})")
            result.extend([f"### 增幅 {level}", "", text, ""])
            for note, first in notes:
                if first:
                    result.extend([f"#### {note['title']}", "", _text(note["text"]), ""])
        else:
            result.extend([f"### {doc['psychube']['name']} · 增幅 {level}", "", text, ""])
            for note, _ in notes:
                result.extend([f"**{note['title']}**　{_text(note['text'])}", ""])
    if reader and amp.get("related_statuses"):
        result.extend(["### 状态说明中提及的机制", ""])
        for note in amp["related_statuses"]:
            parents = "、".join(r["title"] for r in note["referenced_by"])
            result.extend([f"**{note['title']}**（见{parents}）　{_text(note['text'])}", ""])
    if amp["materials"]:
        result.extend(["### 增幅材料", ""])
        for item in amp["materials"]:
            result.extend([f"**{_material_label(item, reader)}**　{item['description']}", ""])
    return result


def _content(doc, *, reader):
    identity, time = doc["psychube"], doc["time"]
    version = time["version_membership"]["value"]
    released = time["release_date"]["value"]
    tags = "、".join(t["name"] for t in identity["tags"])
    roles = "、".join(r["name"] for r in doc["recommended_by"])
    title = " / ".join(filter(None, [identity["name"], identity["name_en"]]))
    lines = [f"# {title}", "", "## 基本信息", "", f"- **稀有度**　{identity['stars']} 星"]
    if version or reader:
        lines.append(f"- **收录版本**　{version + '版本' if version else '待核对'}")
    if released or reader:
        lines.append(f"- **实装日期**　{released or '原页未填'}")
    if tags:
        lines.append(f"- **定位**　{tags}")
    if identity["limited_label"]:
        lines.append("- **是否限定**　是")
    for record in doc["acquisitions"]:
        lines.append(f"- **获取途径**　{record['text']}")
    if reader and not doc["acquisitions"]:
        lines.append("- **获取途径**　当前核对的资料未注明")
    if roles or reader:
        lines.append(f"- **推荐此心相的角色**　{roles or '当前正式角色的推荐栏未列出'}")
    lines.extend(["", _heading(doc, "印象"), "", _text(doc["impression"]["text"]), ""])
    lines.extend(_amplify(doc, reader=reader))
    lines.extend(_growth(doc, reader=reader))
    return lines


def render_body(doc):
    """Project facts for slicing. Keep a level's referenced definitions with its effect."""
    return "\n".join(_content(doc, reader=False))


def _images(doc, previews):
    lines = []
    images = list(document_images(doc))
    if images:
        previews = previews or {}
        linked, missing = [], []
        for image in images:
            label = image["label"]
            path = previews.get(image["ref_id"])
            if path:
                match = re.fullmatch(r"media/previews/([0-9a-f]{64})\.png", path)
                if (not match or image["media_status"] != "local_verified"
                        or image["resource_id"] != f"resource:sha256:{match[1]}"):
                    raise ValueError(f"图片预览路径不合法 {path}")
                linked.append(f"[{label}](../../{path})")
            else:
                missing.append(label)
        lines.extend(["## 图片", ""])
        if linked:
            lines.extend([" · ".join(linked), ""])
        if missing:
            lines.extend(["**暂无本地预览**　" + " · ".join(dict.fromkeys(missing)), ""])
    return lines


def _material_profile(doc):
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
    return lines


def render_material_body(doc):
    """The reverse look-up is scoped to a build. Consumption facts belong to their consumers."""
    return "\n".join(_material_profile(doc))


def render_material(doc, *, previews=None):
    section = next(s for s in doc["sections"] if s["key"] == "used_by")
    lines = [*_material_profile(doc), "## " + section["title"], ""]
    uses = {}
    for node in section["entries"]:
        identifier = node["data"]["subject"].split(":")[1]
        link = f"[{node['title']}](../psychubes/{identifier}-{node['title']}.md)"
        uses.setdefault(link, []).append(node["text"])
    lines += [f"- {link}　{'、'.join(values)}" for link, values in uses.items()]
    lines += ["", *_images(doc, previews), "## 来源与修订", "", f"- 采集快照 {doc['source_snapshot']}"]
    for page, source in doc["sources"].items():
        if "revision" in source:
            lines.append(f"- `{page}` · 修订 {source['revision']}")
    return "\n".join(lines) + "\n"


def render_dossier(doc, *, previews=None):
    identity = doc["psychube"]
    lines = _content(doc, reader=True)
    lines.extend(_images(doc, previews))
    lines.extend(["## 来源与修订", "", f"- 心相编号 {identity['id']}", f"- 采集快照 {doc['source_snapshot']}"])
    for title, source in doc["sources"].items():
        if "revision" in source:
            lines.append(f"- `{title}` · 修订 {source['revision']}")
    return "\n".join(lines) + "\n"


def render_index(manifest):
    counts = manifest["counts"]
    lines = ["# 心相档案样本", "",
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
        preview = f"[查看 {len(row['previews'])} 张]({row['markdown']}#图片)" if row["previews"] else "待补"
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
    media = Counter(manifest["media"]["by_status"]) + Counter(manifest.get("material_media", {}).get("by_status", {}))
    lines.extend(["", "## 核对说明", "",
                  "每个状态的说明放在首次引用它的增幅下方。点击其他档位的同名词条可跳转查看。"
                  "切片前正文预览按档位附上对应说明，并将表格转为带有心相名和等级的文字。", "",
                  "角色推荐只取正式角色的推荐栏。获取途径保留版本页记载的条件，不能据此判断当前仍然开放。"
                  "强化、升维与增幅分别处理。额外属性区间沿用图鉴的显示方式。", "",
                  "Markdown 展示关键等级，JSON 保留每级数值、各级增幅原文及来源。"
                  "点击档案「图片」栏的名称即可查看本批已核验的图片。移动批次时请保留 `media/previews/`。", "",
                  f"共 {sum(media.values())} 处图片引用，"
                  + _media_summary(media) + f"。本批生成 {counts['preview_links']} 个离线链接。", ""])
    lines.extend(f"- {note}" for note in warnings)
    return "\n".join(lines) + "\n"
