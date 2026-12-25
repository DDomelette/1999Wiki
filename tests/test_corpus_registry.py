import hashlib
import json
from types import SimpleNamespace

import pytest

from src.corpus.character_reuse import CharacterReuse
from src.corpus.core.manifest import publish_manifest, read_baseline, write_json
from src.corpus.core.registry import DATA, DEPENDENCIES, Registry, entity_id
from src.corpus.core.snapshot import Snapshot


def source_row(title, content="{}", revision=1):
    return {"title": title, "site": "res1999", "revid": revision, "pageid": title, "source_url": "",
            "content": content, "content_sha256": hashlib.sha256(content.encode()).hexdigest()}


def snapshot(folder, *rows):
    folder.mkdir()
    (folder / DATA).write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
    return Snapshot(folder)


def test_keys_separate_namespaces_types_and_display_names():
    reg = Registry()
    src = dict(file=DATA, site="res1999", page_id=55, revision=1, content_sha256="abc")
    for key in (entity_id("psych", 3), entity_id("character", 3), entity_id("item", 1, 3), entity_id("item", 2, 3)):
        reg.register(key, "同名", "example", "same", src)
    assert len(reg.entities) == 4
    with pytest.raises(ValueError, match="冲突"):
        reg.register("item:2/3", "异名", "example", "same", src)
    with pytest.raises(ValueError, match="缺少已登记"):
        reg.link("character:3", "consumes", "item:1/4")
    with pytest.raises(ValueError, match="无效实体"):
        entity_id("item", True)


def test_reject_stale_digest(tmp_path):
    row = source_row("A")
    src = snapshot(tmp_path / "s", {**row, "content": '{"changed":1}'})
    with pytest.raises(ValueError, match="快照摘要"):
        src.record("A")


def make_baseline(tmp_path):
    original = snapshot(tmp_path / "before", source_row("A"), source_row("B"), source_row("shared"))
    out = tmp_path / "baseline"
    (out / "entities").mkdir(parents=True)
    registry = Registry()
    docs = []
    for i, title in enumerate(("A", "B"), 1):
        actor = original.for_entity()
        actor.record(title)
        actor.record("shared")
        if title == "A":
            actor.record("optional", report_missing=False)
        owner = registry.register(f"character:{i}", title, "character", title, actor.sources[title])
        for filename, page in actor.reads:
            registry.depend(owner, filename, page, actor.sources.get(page))
        filename = f"entities/{i}.json"
        write_json(out / filename, {"character": {"id": i}, "source_snapshot": "before", "sources": actor.sources})
        docs.append(dict(id=i, name=title, is_online=True, entity=filename))
    registry.export(out)
    publish_manifest(out, dict(build="previous", scope="characters", inputs={}, generator={"script_hashes": {}},
                               documents=docs, reference_documents=[]))
    return out, read_baseline(out, "characters")


@pytest.mark.parametrize(("rows", "expected"), [
    ([source_row("B"), source_row("shared"), source_row("A")], []),
    ([source_row("A", revision=2), source_row("B"), source_row("shared")], ["character:1"]),
    ([source_row("A"), source_row("B"), source_row("shared", '{"v":1}')], ["character:1", "character:2"]),
    ([source_row("A"), source_row("B"), source_row("shared"), source_row("optional")], ["character:1"]),
    ([source_row("A"), source_row("shared")], ["character:2"]),
])
def test_reuse_refreshes_evidence_and_tracks_missing_pages(tmp_path, rows, expected):
    out, base = make_baseline(tmp_path)
    current = snapshot(tmp_path / "after", *rows)
    reuse = CharacterReuse(out, base, {}, base["generator"])
    for i, title in enumerate(("A", "B"), 1):
        actor = current.for_entity()
        doc = reuse(SimpleNamespace(src=actor, id=i, name=title), "official")
        if f"character:{i}" in expected:
            assert doc is None
        else:
            assert doc["source_snapshot"] == "after"
            assert doc["sources"][title]["line"] == 1 + [r["title"] for r in rows].index(title)
            if i == 1:
                assert (DATA, "optional") in actor.reads
    assert sorted(reuse.rebuilt) == expected


def test_media_or_generator_change_forces_rebuild_and_bad_index_fails(tmp_path):
    out, base = make_baseline(tmp_path)
    reuse = CharacterReuse(out, base, {"media_locations": {"sha256": "changed"}}, {"script_hashes": {"a": "b"}})
    assert reuse.reset == ["media_locations", "generator"]
    assert reuse(SimpleNamespace(src=None, id=1), "official") is None
    (out / DEPENDENCIES).write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="来源依赖表"):
        CharacterReuse(out, base, {}, base["generator"])
    del base["artifacts"][DEPENDENCIES]
    assert CharacterReuse(out, base, {}, base["generator"]).reset == ["missing_dependencies"]
