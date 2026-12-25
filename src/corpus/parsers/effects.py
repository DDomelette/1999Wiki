"""Common skill text and references for character and psychube dossiers."""
import json
import re

from src.huiji_rag.text import clean_huiji_text


STATUSES = "Data:Skill eff desc.json"
BUFF_TYPES = "Data:Skill buff desc.json"
STATUS_TEMPLATE = re.compile(r"\{\{s\|([^|{}]+)(?:\|[^{}]*)?\}\}")


def fields(value, delimiter="|"):
    return [part.strip() for part in str(value or "").split(delimiter) if part.strip()]


def entry(title, text="", *, refs=(), children=(), kind=None, **details):
    item = {"title": title, "text": text, "source_refs": list(refs)}
    if kind:
        item["kind"] = kind
    if details:
        item["data"] = details
    if children:
        item["entries"] = list(children)
    return item


def plain(value):
    text = STATUS_TEMPLATE.sub(r"【\1】", str(value or ""))
    text = text.replace("{{!}}", "|")
    text = re.sub(r"【([^】]+)<id:\d+>】", r"【\1】", text)
    return clean_huiji_text(text)


def status_notes(source, statuses, buff_types, raw, status_code=None):
    notes = []
    hints = set(fields(status_code, "#"))
    names = dict.fromkeys(m[1].strip() for m in STATUS_TEMPLATE.finditer(str(raw or "")))
    for name in names:
        row = statuses.get(name)
        path = f"$[{json.dumps(name, ensure_ascii=False)}]"
        if isinstance(row, list):
            options = [(i, candidate) for i, candidate in enumerate(row)
                       if isinstance(candidate, dict) and candidate.get("id") is not None]
            matches = [(i, candidate) for i, candidate in options if str(candidate["id"]) in hints]
            if len(options) == 1 or len(matches) == 1:
                index, row = (matches or options)[0]
                path += f"[{index}]"
            else:
                candidates = [
                    {"status_id": item["id"], "description": plain(item.get("desc")),
                     "type": item.get("type"), "source_ref": source.ref(STATUSES, f"{path}[{i}]")}
                    for i, item in options
                ]
                descriptions = {item["description"] for item in candidates}
                explanation = "存在同名定义，具体版本待核对。"
                if len(descriptions) == 1 and (common := next(iter(descriptions))):
                    explanation = f"{common}（同名定义的说明一致，编号待核对）"
                notes.append(entry(name.split("<id:", 1)[0], explanation, raw_name=name,
                                   refs=[source.ref(STATUSES, path)], kind="status_reference",
                                   resolution_status="ambiguous", candidates=candidates))
                continue
        # Character/Buff displays an undecorated label when the named definition has no description.
        if not isinstance(row, dict) or not row.get("desc"):
            continue
        buff_type = str(row.get("type", ""))
        references = [source.ref(STATUSES, path)]
        if buff_type in buff_types:
            references.append(source.ref(BUFF_TYPES, f'$["{buff_type}"]'))
        category = buff_types.get(buff_type)
        text = " · ".join(filter(None, [category, plain(row["desc"])]))
        notes.append(entry(name.split("<id:", 1)[0], text, refs=references,
                           kind="status", status_id=row["id"], category=category))
    return notes
