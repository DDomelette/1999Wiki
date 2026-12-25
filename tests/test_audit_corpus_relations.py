import pytest

from scripts.audit_corpus_relations import audit
from src.corpus.core.manifest import publish_manifest
from src.corpus.core.registry import DATA, Registry


def batch(folder, *, character=False, name="甲", snapshot="sample"):
    registry = Registry()

    def node(key, title, kind, label):
        source = dict(file=DATA, site="res1999", page_id=title, revision=1, content_sha256="page")
        registry.register(key, label, kind, title, source)
        return source

    psych = node("psych:3", "Psych", "psychube", name)
    if character:
        node("character:3", "Char", "character", "乙")
        registry.link("character:3", "recommends", "psych:3")
        registry.depend("character:3", DATA, "Psych", psych)
    else:
        item = node("item:2/3", "Item", "item", "货币")
        registry.link("psych:3", "consumes", "item:2/3", section="psychube-ascension", quantity=4)
        registry.depend("psych:3", DATA, "Item", item)
    registry.export(folder)
    publish_manifest(folder, {"scope": "characters" if character else "psychube-ascension-review",
                              "source_snapshot": snapshot, "build": folder.name,
                              "inputs": {DATA: "data", "wikitext.jsonl": "wiki"}})
    return folder


def test_join_resolves_shared_ids_and_fails_on_tampering(tmp_path):
    a = batch(tmp_path / "a", character=True)
    b = batch(tmp_path / "b")
    report, md = audit(a, b)
    assert report["shared"] == ["psych:3"]
    assert report["recommended_by"]["psych:3"] == ["character:3"]
    assert report["consumed_by"]["item:2/3"] == ["psych:3"]
    assert "| 甲 | 乙 | 货币 ×4 |" in md
    (b / "relations/links.jsonl").write_text("", encoding="utf8")
    with pytest.raises(ValueError, match="清单"):
        audit(a, b)


def test_join_rejects_conflicting_identity_or_snapshot(tmp_path):
    a = batch(tmp_path / "a", character=True)
    with pytest.raises(ValueError, match="冲突"):
        audit(a, batch(tmp_path / "b", name="冲突"))
    with pytest.raises(ValueError, match="同一快照"):
        audit(a, batch(tmp_path / "c", snapshot="different"))
