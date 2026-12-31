"""Resolve one typed item reference without assuming who consumes it."""
import re


def item_record(source, expected, *, report_missing=True):
    """Resolve the typed source ID independently of any quantity or consumer."""
    title = f"Data:Item/{expected}.json"
    data = source.record(title, report_missing=report_missing)
    if data and str(data.get("id")) != expected:
        source.issue(title, "$.id", f"物品页的 ID 应为 {expected}")
        return None
    return data


def resolve_material(source, code):
    """Keep the type in the key. The caller owns the consumption rule and its source."""
    match = re.fullmatch(r"([12])#(\d+)#(\d+)", code)
    if not match:
        return None
    kind, identifier, count = match.groups()
    expected = f"{kind}/{identifier}"
    title = f"Data:Item/{expected}.json"
    data = item_record(source, expected) or {}
    return {
        "type": int(kind), "item_id": int(identifier), "quantity": int(count),
        "name": data.get("name"), "source_ref": source.ref(title, "$.name"),
    }
