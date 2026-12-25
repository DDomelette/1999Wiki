"""Connect dossier media slots to immutable content without embedding serving locations."""
from __future__ import annotations

import json
from collections import Counter

from src.corpus.media_index import write_rows
from src.huiji_rag.build.contracts import compute_binding_id


INLINE_KEYS = ("ref_id", "media_id", "resource_id", "binding_id", "media_status")


def asset(filename, role, label, **details):
    return {"filename": filename, "role": role, "label": label, **details}


def item_images(data, prefix, *, label=None, **details):
    name = label or data["name"]
    if not data.get("icon"):
        return []
    return [
        asset(f"bgequip{(data.get('rare') or 0) + 1}.png", "item_frame", f"{name}底框", **details),
        asset(f"{prefix}{data['icon']}.png", "item_icon", name, **details),
    ]


def material_images(record, kind, identifier):
    return item_images(record, "Item-" if kind == 1 else "currencyItem-", item_type=kind, item_id=identifier)


def with_media(source, title, item, assets, *, media_type="image"):
    site = source.sources[title]["site"]
    links = []
    for spec in assets:
        resource = source.resource(site, spec["filename"], media_type)
        links.append({**spec, **(resource or {})})
    if links:
        media = item.setdefault("media", {})
        media.setdefault("images" if media_type == "image" else "audio", []).extend(links)
    return item


def _slots(document):
    """Paths are scoped to this dossier build. Keep even unresolved slots addressable."""
    def walk(section, nodes, parent):
        for index, node in enumerate(nodes):
            address = f"{parent}/{index}"
            for group, items in node.get("media", {}).items():
                for slot, item in enumerate(items):
                    yield section, parent, address, node, group, slot, item
            yield from walk(section, node.get("entries", ()), address)

    if "psychube" in document:
        page = f"psych:{document['psychube']['id']}"
        if "art" in document:  # Through v3. New dossiers bind artwork within sections.
            yield from walk("art", [document["art"]], f"{page}/art")
    elif "material" in document:
        page = document["material"]["entity_id"]
    else:
        page = f"char:{document['character']['id']}"
    for section in document.get("sections", ()):
        key = section["key"]
        yield from walk(key, section["entries"], f"{page}/{key}")
    # Events without a Chinese transcript are absent from the display tree.
    if "character" in document:
        yield from walk("voice-records", document["voice_records"], f"{page}/voice-records")


def document_images(document):
    for *_, group, slot, item in _slots(document):
        if group == "images":
            yield item


def iter_bindings(document, catalog):
    if "psychube" in document:
        owner = page = f"psych:{document['psychube']['id']}"
        scope = "psychube"
    elif "material" in document:
        owner = page = document["material"]["entity_id"]
        scope = "material"
    else:
        char = document["character"]
        owner, page = f"character:{char['id']}", f"char:{char['id']}"
        scope = "official" if char["is_online"] else "reference"
    for section, parent, address, node, group, slot, item in _slots(document):
        data = node.get("data", {})
        ref = item.get("source_ref")
        source = document["sources"][ref["source"]] if ref else None
        media_id, resource_id, status = catalog.match(source)
        token = f"{group}/{slot}"
        # Multiple cards can be illustrated in the same portrait effect.
        skill = item.get("skill_id", data.get("skill_id"))
        skills = [skill] if skill is not None else [
            child["data"]["skill_id"] for child in node.get("entries", ())
            if child.get("kind") == "skill_variant"
        ]
        row = {
            "ref_id": f"{address}#{token}", "scope": scope,
            "owner_entity_id": owner, "owner_page_id": page,
            "section": section, "parent_id": parent, "child_id": address, "source_binding_token": token,
            "title": node.get("title") or node.get("raw", {}).get("name"), "skill_ids": skills,
            "skin_id": item.get("skin_id", data.get("skin_id")), "skin_ids": item.get("skin_ids", []),
            "event_name": item.get("event_name"), "language": item.get("language"),
            "record_indices": item.get("record_indices", []),
            "asset_type": "audio" if group == "audio" else "image",
            "media_role": item["role"], "variant": item.get("position"), "label": item["label"],
            "filename": item["filename"], "source_ref": ref,
            "media_id": media_id, "resource_id": resource_id, "media_status": status,
        }
        keys = ("item_type", "item_id", "psych_id", "building_id", "record_id", "style_id")
        if scope in ("psychube", "material"):
            keys += ("attribute_id", "material_entity_id", "level", "quantity")
        for key in keys:
            if (value := item.get(key, data.get(key))) is not None:
                row[key] = value
        row["binding_id"] = compute_binding_id(row) if resource_id else None
        yield item, row


def bind_document(document, catalog):
    for item, row in iter_bindings(document, catalog):
        item.update({key: row[key] for key in INLINE_KEYS})


def export_bindings(out, documents, catalog, *, scope):
    """Recheck the on-disk entity data before publishing the independent binding table."""
    relative = ("reference/" if scope == "reference" else "") + "media/bindings.jsonl"
    if scope == "material":
        relative = "media/material-bindings.jsonl"
    counts = Counter()
    hashes = set()
    local = set()
    distinct = {"image": {}, "audio": {}}

    def rows():
        for entry in documents:
            doc = json.loads((out / entry["entity"]).read_text(encoding="utf-8"))
            seen = set()
            for item, row in iter_bindings(doc, catalog):
                if (row["scope"] != scope or row["ref_id"] in seen or "url" in item
                        or (row["media_role"] == "card_art" and not row["skill_ids"])
                        or any(item[key] != row[key] for key in INLINE_KEYS)):
                    raise ValueError(f"媒体关联不一致 {row['ref_id']}")
                seen.add(row["ref_id"])
                counts[row["media_status"]] += 1
                bucket = distinct[row["asset_type"]].setdefault(row["media_status"], set())
                bucket.add(row["media_id"] or row["filename"])
                if row["media_id"]:
                    hashes.add(row["media_id"])
                if row["media_status"] == "local_verified":
                    local.add(row["resource_id"])
                yield row

    write_rows(out / relative, rows())
    return {"file": relative, "references": sum(counts.values()), "by_status": dict(counts),
            "distinct_by_type": {kind: {status: len(ids) for status, ids in groups.items()}
                                 for kind, groups in distinct.items()},
            "distinct_media": len(hashes), "distinct_local": len(local)}
