"""Human-readable views of the exact JSON records used for retrieval and review."""
from __future__ import annotations

import re
from collections import Counter


def _media_summary(counts):
    labels = {"local_verified": "命中本地索引", "source_only": "仅有来源哈希", "catalog_only": "仅有对象记录",
              "unmatched": "缺少来源", "conflict": "哈希或大小冲突"}
    return "，".join(f"{counts[key]} 处{label}" for key, label in labels.items() if counts.get(key))


def _text(value):
    return re.sub(r"(?<=[\w%】）)])\*(?=[+-]?\d)", r"\\*", value).replace("\n", "  \n")


def _strengthen(doc):
    data, totals = doc["growth"], doc["totals"]
    levels, bonuses = data["levels"], data["bonus_ranges"]
    keys = list(levels[0]["base"])
    labels = [data["attributes"][key]["name"] for key in keys]
    header = ["等级", *labels, "累计经验", "累计利齿子儿"]
    result = ["## 强化与属性", "", "| " + " | ".join(header) + " |", "|" + " ---: |" * len(header)]
    boundaries = {s["level"] for s in doc["ascensions"]}
    for row in levels:
        level = row["level"]
        if level in (1, len(levels)) or level in boundaries or level - 1 in boundaries:
            numbers = [level, *(row["base"][key] for key in keys), row["total_exp"], row["total_coins"]]
            result.append("| " + " | ".join(f"{n:,}" for n in numbers) + " |")
    result.extend(["", "表中基础属性未计入额外百分比。累计消耗只计强化。", ""])
    if bonuses:
        key = next(iter(bonuses[0]["percent"]))
        result.extend([f"### 额外属性 · {data['attributes'][key]['name']}", "",
                       "| 等级区间 | 加成 |", "| --- | ---: |"])
        for row in bonuses:
            result.append(f"| {row['from_level']}～{row['to_level']} 级 | {row['percent'][key]:+g}% |")
        result.append("")
    else:
        result.extend(["当前数据未配置额外百分比属性。", ""])
    result.extend(["## 升维材料", "", "| 升维等级 | 材料 | 利齿子儿 |", "| --- | --- | ---: |"])
    for stage in doc["ascensions"]:
        item, coin = stage["materials"]
        result.append(f"| {stage['level']} 级 | {item['name']} ×{item['quantity']} | {coin['quantity']:,} |")
    costs = "、".join(f"{v['name']} ×{v['quantity']:,}" for v in totals["ascension"].values())
    result.extend(["", f"- **升维合计**　{costs}",
                   f"- **从 1 级培养至 {len(levels)} 级**　强化需要 {totals['strengthen_exp']:,} 经验。"
                   f"强化与升维共需 {totals['combined_coins']:,} 利齿子儿。",
                   f"- **印刻**　将这件心相用作材料时，可提供 {data['feed_exp']:,} 经验。", ""])
    return result


def _amplify(amp):
    result = ["## 增幅" + (f" · {amp['name']}" if amp["name"] else ""), ""]
    if not amp["effects"]:
        return result + ["当前数据未配置增幅技能。", ""]
    for effect in amp["effects"]:
        result.extend([f"### 增幅 {effect['level']}", "", _text(effect["text"]), ""])
    if amp["statuses"]:
        result.extend(["### 状态说明", ""])
        for row in amp["statuses"]:
            result.extend([f"**{row['title']}**　{_text(row['text'])}", ""])
    if amp["materials"]:
        result.extend(["### 增幅材料", ""])
        for item in amp["materials"]:
            result.extend([f"**{item['name']}**　{item['description']}", ""])
    return result


def render_body(doc):
    """Text for downstream slicing, without attachment links or the internal source list."""
    identity, time = doc["psychube"], doc["time"]
    version = time["version_membership"]["value"]
    released = time["release_date"]["value"]
    tags = "、".join(t["name"] for t in identity["tags"])
    roles = "、".join(r["name"] for r in doc["recommended_by"])
    title = " / ".join(filter(None, [identity["name"], identity["name_en"]]))
    lines = [f"# {title}", "", "## 基本信息", "", f"- **稀有度**　{identity['stars']} 星",
             f"- **收录版本**　{version + '版本' if version else '待核对'}",
             f"- **实装日期**　{released or '原页未填'}"]
    if tags:
        lines.append(f"- **定位**　{tags}")
    if identity["limited_label"]:
        lines.append("- **图鉴标记**　限定")
    for record in doc["acquisitions"]:
        lines.append(f"- **获取途径**　{record['text']}")
    if not doc["acquisitions"]:
        lines.append("- **获取途径**　当前核对的资料未注明")
    lines.append(f"- **推荐此心相的角色**　{roles or '当前正式角色的推荐栏未列出'}")
    lines.extend(["", "## 印象", "", _text(doc["impression"]["text"]), ""])
    lines.extend(_amplify(doc["amplification"]))
    lines.extend(_strengthen(doc))
    return "\n".join(lines)


def render_dossier(doc, *, previews=None):
    identity = doc["psychube"]
    lines = [render_body(doc)]
    images = doc["art"]["media"]["images"]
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
            lines.extend(["**暂无本地预览**　" + " · ".join(missing), ""])
        counts = Counter(i["media_status"] for i in images)
        lines.extend([_media_summary(counts) + "。", ""])
    lines.extend(["## 来源与修订", "", f"- 心相编号 {identity['id']}", f"- 采集快照 {doc['source_snapshot']}"])
    pages = [f"Data:Psych/{identity['id']}.json", identity["name"], "模块:Version", "模块:Equip/Infobox",
             "Data:Equip effectiveness.json", "Data:Equip strengthen cost.json"]
    pages.extend(a["source_ref"]["source"] for a in doc["acquisitions"])
    for title in dict.fromkeys(pages):
        if title in doc["sources"]:
            lines.append(f"- `{title}` · 修订 {doc['sources'][title]['revision']}")
    return "\n".join(lines) + "\n"


def render_index(manifest):
    counts = manifest["counts"]
    lines = ["# 心相档案样本", "",
             f"快照 `{manifest['source_snapshot']}`，共 {counts['documents']} 件心相，"
             f"{counts['effects']} 条增幅效果，{counts['levels']} 条逐级成长记录。", "",
             "[时间核对](audit/time.md) · [实体与关系](relations/README.md) · [图片绑定](media/bindings.jsonl) · "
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
    lines.extend(["", "## 核对说明", "",
                  "角色推荐只取正式角色的推荐栏。获取途径保留版本页记载的条件，不能据此判断当前仍然开放。"
                  "强化、升维与增幅分别处理。额外属性区间沿用图鉴的显示方式。", "",
                  "Markdown 展示关键等级，JSON 保留每级数值、各级增幅原文及来源。"
                  "点击档案「图片」栏的名称即可查看本批已核验的图片。移动批次时请保留 `media/previews/`。", "",
                  f"共 {manifest['media']['references']} 处图片引用，"
                  + _media_summary(manifest["media"]["by_status"]) + f"。本批生成 {counts['preview_links']} 个离线链接。", ""])
    lines.extend(f"- {note}" for note in warnings)
    return "\n".join(lines) + "\n"
