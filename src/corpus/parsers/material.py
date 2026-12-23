"""Resolve one typed item reference without assuming who consumes it."""
import re


def resolve_material(source, code):
    """Keep the type in the key. The caller owns the consumption rule and its source."""
    match = re.fullmatch(r"([12])#(\d+)#(\d+)", code)
    if not match:
        return None
    kind, identifier, count = match.groups()
    expected = f"{kind}/{identifier}"
    title = f"Data:Item/{expected}.json"
    data = source.record(title) or {}
    if data and str(data.get("id")) != expected:
        source.issue(title, "$.id", f"物品页的 ID 应为 {expected}")
        data = {}
    return {
        "type": int(kind), "item_id": int(identifier), "quantity": int(count),
        "name": data.get("name"), "source_ref": source.ref(title, "$.name"),
    }
