import hashlib
import json

import pytest

from scripts.build_huiji_character_document import (
    MANIFEST, PAGE_AUDIO, CharacterDocument, Snapshot, asset, entry, render_markdown,
)
from src.corpus.character_media import bind_document, export_bindings, iter_bindings
from src.corpus.media_index import MediaIndex, index_media, read_rows, resolve_local, write_rows


def test_renaming_and_relocating_preserve_hashes_but_wrong_bytes_never_resolve(tmp_path):
    root = tmp_path / "original"
    root.mkdir()
    path = root / "image.png"
    path.write_bytes(b"old")
    index = index_media({"assets": root})
    media_id, resource_id = index[0]["media_id"], index[0]["resource_id"]
    moved = root.rename(tmp_path / "relocated")
    roots = {"assets": moved}
    assert resolve_local(index, roots, media_id) == moved / path.name

    renamed = (moved / path.name).rename(moved / "改名.bin")
    (moved / path.name).write_bytes(b"new")
    assert resolve_local(index, roots, resource_id) is None
    (moved / "duplicate").write_bytes(renamed.read_bytes())
    refreshed = index_media(roots)
    assert len(refreshed) == 2
    row, = [r for r in refreshed if r["resource_id"] == resource_id]
    assert len(row["locations"]) == 2
    assert row["media_id"] == media_id
    assert resolve_local(refreshed, roots, resource_id).read_bytes() == b"old"
    (moved / "duplicate").unlink()
    assert resolve_local(refreshed, roots, media_id) == renamed
    row["locations"] = [{"root": "assets", "local_relpath": "../outside"}]
    (tmp_path / "outside").write_bytes(b"old")
    assert resolve_local(refreshed, roots, resource_id) is None


def test_incomplete_and_conflicting_evidence_never_gets_a_fake_content_id():
    source = {"sha1": "a" * 40, "size": 3}
    mid = "media:sha1:" + source["sha1"]
    rid = "resource:sha256:" + "b" * 64
    row = {"media_id": mid, "resource_id": rid, "locations": [], "size": 3, "object_keys": ["old/image"]}
    assert MediaIndex().match(None) == (None, None, "unmatched")
    assert MediaIndex().match(source) == (mid, None, "source_only")
    catalog = MediaIndex([row])
    assert catalog.match(source) == (mid, rid, "catalog_only")
    assert catalog.match(dict(source, size=2)) == (mid, None, "conflict")
    assert catalog.match(dict(source, content_sha256="d" * 64)) == (mid, None, "conflict")
    ambiguous = MediaIndex([row, dict(row, resource_id="resource:sha256:" + "c" * 64)])
    assert ambiguous.match(source) == (mid, None, "conflict")


def test_media_links_replaced_by_labels_and_each_slot_can_be_traced(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "completely-different-name").write_bytes(b"art")
    source = {"site": "res1999", "name": "Art.png", "title": "文件:Art.png", "mime": "image/png",
              "sha1": hashlib.sha1(b"art").hexdigest(), "size": 3, "url": "https://huijistatic.com/art"}
    write_rows(tmp_path / MANIFEST, [source, dict(source, url=None)])
    (tmp_path / "data_pages.jsonl").touch()
    snapshot = Snapshot(tmp_path, name=None)
    image = snapshot.resource("res1999", "Art.png", "image")
    assert image["source_ref"]["path"] == "$.sha1" and "url" not in image
    node = entry("献身于裂隙", children=[entry("1 星", kind="skill_variant", skill_id=31200161)])
    node["media"] = {"images": [
        dict(image, role="card_art", label="卡面"),
        dict(image, role="star", position=1, label="星标 1"),
        dict(image, role="star", position=2, label="星标 2"),
        asset("missing.png", "missing", "缺失"),
    ]}
    doc = {
        "character": {"name": "诺谛卡", "name_en": "Nautika", "id": 3120, "is_online": True, "profile_sources": []},
        "sections": [{"key": "skills", "title": "神秘术", "entries": [node]}],
        "sources": snapshot.sources, "voice_records": [], "unresolved": [],
    }
    catalog = MediaIndex(index_media({"test": root}))
    bind_document(doc, catalog)
    text = render_markdown(doc)
    assert "卡面 · 星标 1 · 星标 2" in text
    assert all(s not in text for s in ("缺失", "huijistatic", "sha1", "sha256", "Art.png"))
    (tmp_path / "entity.json").write_text(json.dumps(doc), encoding="utf8")
    documents = [{"entity": "entity.json"}]
    result = export_bindings(tmp_path, documents, catalog, scope="official")
    assert result["by_status"] == {"local_verified": 3, "unmatched": 1}
    assert result["distinct_by_type"]["image"] == {"local_verified": 1, "unmatched": 1}
    rows = list(read_rows(tmp_path / result["file"]))
    assert len({r["binding_id"] for r in rows[:3]}) == 3
    assert len({r["resource_id"] for r in rows[:3]}) == 1
    assert all(r["skill_ids"] == [31200161] for r in rows)
    assert rows[3]["binding_id"] is None and rows[3]["ref_id"]
    assert "huijistatic" not in str(rows) and "local_relpath" not in str(rows)
    with pytest.raises(ValueError, match="媒体关联"):
        export_bindings(tmp_path, documents, MediaIndex(), scope="official")


def test_portrait_and_material_media_keep_their_individual_targets():
    portrait = entry("塑造效果", kind="portrait_effect")
    portrait["media"] = {"images": [asset(f"{i}.png", "card_art", "神秘术卡面", skill_id=i)
                                    for i in (31200162, 31200172)]}
    materials = entry("素材")
    materials["media"] = {"images": [asset("CurrencyItem-203.png", "item_icon", "利齿子儿", item_type=2, item_id=203)]}
    doc = {"character": {"id": 3120, "is_online": True}, "voice_records": [],
           "sections": [{"key": "portraits", "entries": [portrait, materials]}]}
    first, second, icon = (r for _, r in iter_bindings(doc, MediaIndex()))
    assert first["skill_ids"] == [31200162]
    assert second["skill_ids"] == [31200172]
    assert (icon["item_type"], icon["item_id"]) == (2, 203)


def test_voice_merge_preserves_events_skins_and_unshown_records(tmp_path):
    (tmp_path / "data_pages.jsonl").touch()
    actor = object.__new__(CharacterDocument)
    actor.title = "Data:Char/1.json"
    actor.src = Snapshot(tmp_path, name=None)
    actor.src.sources[actor.title] = {"site": "res1999"}
    common = {"name": "初遇", "content": "你好", "sortId": 1, "skins": "101", "eventName": "hero1"}
    actor.role = {"skin": [], "character_voice": [
        common, dict(common, skins="102"), dict(common, skins="103", eventName="hero2"),
        dict(common, content="", eventName="hero3"),
    ]}
    records, groups = actor.voices()
    assert len(groups[0]["entries"]) == 1
    doc = {"character": {"id": 1, "is_online": False}, "voice_records": records,
           "sections": [{"key": "voices", "entries": groups}], "sources": actor.src.sources}
    bindings = [r for _, r in iter_bindings(doc, MediaIndex())]
    assert len(bindings) == 3 * len(PAGE_AUDIO)
    assert all(r["scope"] == "reference" for r in bindings)
    english = {r["event_name"]: r for r in bindings if r["language"] == "en"}
    assert english["hero1"]["skin_ids"] == ["101", "102"]
    assert english["hero1"]["record_indices"] == [0, 1]
    assert english["hero2"]["record_indices"] == [2]
    assert english["hero3"]["section"] == "voice-records"
