"""Project entity dates and version membership into independently auditable records."""
from collections import Counter

from .core.manifest import write_json
from .core.registry import WIKI, entity_id, version
from .core.temporal import calendar_date, game_version
from .media_index import write_rows
from .parsers.templates import templates
from .parsers.versions import VERSION, membership, parse_versions


def release_record(snapshot, domain, identifier, name, raw, scope):
    lua = snapshot.record(VERSION, wiki=True, report_missing=False)
    inclusion = membership(parse_versions(lua) if lua else (), domain, name)
    namespace = {"psychube": "psych", "character": "character"}[domain]
    field = {"psychube": "心相", "character": "角色"}[domain]
    return {
        "subject": entity_id(namespace, identifier), "name": name, "scope": scope,
        "release_date": {**calendar_date(raw), "source_ref": snapshot.ref(name, "参数.实装日期")},
        "version_membership": {**inclusion, "source_ref": snapshot.ref(VERSION, field), "lookup": name},
    }


def character_time(character, identity, scope):
    row = release_record(character.src, "character", character.id, character.name,
                         character.params.get("实装日期"), scope)
    date = row["release_date"]
    day = date["value"] if date["precision"] == "day" else None
    if day != identity["release_date"] or row["version_membership"]["value"] != identity["release_version"]:
        raise ValueError(f"时间记录与角色档案不一致 {character.name}")
    row["birthday"] = {**calendar_date(identity["birthday"], birthday=True),
                       "source_ref": character.char_ref("$.roleBirthday")}
    return row


def psychube_times(snapshot, review, registry):
    rows = []
    for record in review["records"]:
        if record["kind"] != "psychube":
            continue
        name = record["name"]
        page = snapshot.record(name, wiki=True, report_missing=False)
        calls = list(templates(page or "", "心相数据"))
        raw = calls[0][1].get("实装日期") if len(calls) == 1 else None
        row = release_record(snapshot, "psychube", record["id"], name, raw, "psychube")
        if len(calls) == 1:
            row["release_date"]["source_ref"]["template_line"] = calls[0][0]
        elif page is not None:
            row["release_date"]["status"] = "ambiguous" if calls else "unparsed"
            row["release_date"]["raw"] = [params.get("实装日期") for _, params in calls]
        for title in (name, VERSION):
            source = snapshot.sources.get(title)
            registry.depend(row["subject"], WIKI, title, source,
                            unreadable=source is None and (WIKI, title) in snapshot.offsets)
        rows.append(row)
    return rows


def export_times(snapshot, out, rows):
    lua = snapshot.record(VERSION, wiki=True, report_missing=False)
    catalogue, flags = {}, []
    if not lua:
        flags.append("未读取到版本模块")
    latest = None
    # Check the module's newest-first order against *all* earlier entries.
    # Never infer missing dates or use a numeric ordering for special versions.
    for v in reversed(parse_versions(lua) if lua else ()):
        dates = [calendar_date(raw) for raw in v.dates]
        catalogue[v.code] = {"version": game_version(v.raw), "themes": v.themes,
                             "dates": dates, "module_line": v.line}
        if len(dates) != 1 or dates[0]["precision"] != "day":
            flags.append(f"{v.code} 缺少唯一、可解析的版本日期")
            continue
        day = dates[0]["value"]
        if latest and day < latest[1]:
            flags.append(f"{v.code}（{day}）排在 {latest[0]}（{latest[1]}）前，日期与模块倒序不符")
        else:
            latest = (v.code, day)
    write_rows(out / "relations/times.jsonl", rows)
    write_json(out / "relations/versions.json", {
        "source": VERSION, "revision": version(snapshot.sources.get(VERSION)),
        "versions": dict(reversed(catalogue.items())),
    })
    counts = Counter()
    lines = ["# 实装日期与版本收录核对", "",
             "[实体时间](../relations/times.jsonl) · [版本目录](../relations/versions.json) · "
             "[来源修订](dependencies.json)", "",
             "实装日期只取普通页的实装日期字段。版本按模块对应栏目中的全名匹配。"
             "模块日期不补入实装日期，未实装参考的收录记录也不能证明已经上线。", "",
             "## 需要复核", ""]
    details = ["## 逐项核对", "", "| 名称 | 范围 | 实装日期 | 收录版本 | 版本日期 | 生日（月日） |",
               "| --- | --- | --- | --- | --- | --- |"]
    labels = {"official": "正式", "reference": "未实装参考", "psychube": "心相"}
    for row in rows:
        name, scope = row["name"], row["scope"]
        released, included = row["release_date"], row["version_membership"]
        code = included["value"]
        dates = catalogue[code]["dates"] if code else []
        birthday = row.get("birthday", {})
        counts[scope] += 1
        counts[f"date_{released['status']}"] += 1
        counts[f"version_{included['status']}"] += 1
        if birthday:
            counts[f"birthday_{birthday['status']}"] += 1
        if code and len(dates) == 1 and dates[0]["precision"] == released["precision"] == "day":
            if released["value"] < dates[0]["value"]:
                counts["before_version_date"] += 1
                flags.append(f"{name} 实装日期 {released['value']} 早于 {code} 的模块日期 {dates[0]['value']}")
        if released["status"] not in ("ok", "missing") or included["status"] != "ok":
            flags.append(f"{name} 实装日期 {released['status']}，收录版本 {included['status']} {included['candidates']}")
        if birthday and birthday["status"] != "ok":
            flags.append(f"{name} 生日 {birthday['status']}")
        version_days = "、".join(d["value"] or "待核对" for d in dates)
        details.append(f"| {name} | {labels[scope]} | {released['value'] or '—'} | "
                       f"{code or '—'} | {version_days or '—'} | {birthday.get('raw') or '—'} |")
    lines.extend([f"- {flag}" for flag in flags] or ["未发现日期顺序或字段解析异常。"])
    lines.extend(["", f"共 {len(rows)} 条记录，实装日期缺失 {counts['date_missing']} 条。"
                  "表中 — 表示无可用值，原始值和状态见实体时间。", "", *details, ""])
    (out / "audit/time.md").write_text("\n".join(lines), encoding="utf8", newline="\n")
    return {"schema": "corpus-v2-times/v1", "versions": len(catalogue), "counts": dict(counts), "flags": flags}
