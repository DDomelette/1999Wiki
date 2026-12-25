import hashlib
import json

import pytest

from scripts import build_corpus
from src.corpus.core.manifest import publish_manifest, read_baseline
from src.corpus.core.snapshot import Snapshot


def prepare_snapshot(folder):
    folder.mkdir()
    row = {"title": "Data:Test", "pageid": 1, "revid": 2, "site": "sample",
           "content_sha256": hashlib.sha256(b'{"id":1}').hexdigest(),
           "source_url": "", "content": '{"id":1}'}
    lines = [row, {**row, "revid": 1, "content": "null"}]
    (folder / "data_pages.jsonl").write_text("\n".join(map(json.dumps, lines)), encoding="utf8")
    (folder / "wikitext.jsonl").touch()
    return folder


def test_independent_entities_share_index_but_not_evidence(tmp_path):
    snapshot = Snapshot(prepare_snapshot(tmp_path / "raw"))
    first, second = snapshot.for_entity(), snapshot.for_entity()
    assert first.offsets is second.offsets
    assert first.record("Data:Test") == {"id": 1}
    assert first.sources["Data:Test"]["revision"] == 2
    first.record("missing")
    assert first.issues and not second.issues and not snapshot.issues
    assert not second.sources and not second.cache and not snapshot.sources


@pytest.mark.parametrize("flags", [
    ["--all", "--id", "3028"], ["--all", "--review"], ["--domain", "psychube", "--compare-to", "previous"],
    ["--all", "--include-materials"], ["--domain", "psychube", "--review", "--include-materials"],
    ["--domain", "character", "--review"], ["--domain", "unknown"],
    ["--domain", "psychube", "--review", "--id", "1"],
])
def test_unsupported_combinations_never_publish(tmp_path, flags):
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as ex:
        build_corpus.main(["--raw-root", str(prepare_snapshot(tmp_path / "raw")), "--output-dir", str(out), *flags])
    assert ex.value.code == 2
    assert not out.exists()


def test_all_excludes_reviews_and_rejects_source_and_existing_output(monkeypatch, tmp_path):
    root, out = prepare_snapshot(tmp_path / "raw"), tmp_path / "out"
    runs = []
    monkeypatch.setattr(build_corpus, "BUILDERS", {"character": lambda *a: runs.append(a[:2])})
    monkeypatch.setattr(build_corpus, "REVIEWS", {"psychube": lambda *a: pytest.fail("implicit preview")})
    argv = ["--all", "--raw-root", str(root), "--output-dir"]
    build_corpus.main([*argv, str(out)])
    assert runs == [(root.resolve(), out.resolve())]
    out.mkdir()
    (out / "keep").touch()
    for forbidden in (root / "new", out):
        with pytest.raises(SystemExit):
            build_corpus.main([*argv, str(forbidden)])
    assert (out / "keep").exists() and len(runs) == 1


def test_compare_checks_baseline_and_distinguishes_content_from_audit(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for folder in (old, new):
        for name in ("documents/1.md", "reference/1.json", "media/bindings.jsonl", "README.md"):
            path = folder / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("shared" if name.startswith("reference") else folder.name, encoding="utf8")
    (old / "documents/old.md").touch()
    (new / "documents/new.md").touch()
    common = {"source_snapshot": "one", "scope": "characters", "selected_ids": [1]}
    publish_manifest(old, {**common, "build": "old"})
    with pytest.raises(ValueError, match="所选编号"):
        read_baseline(old, "characters")
    baseline = read_baseline(old, "characters", [1])
    publish_manifest(new, {**common, "build": "new"}, baseline=baseline)
    diff = json.loads((new / "audit/comparison.json").read_text(encoding="utf8"))
    assert diff["unchanged"] == 1
    assert diff["changed"] == ["documents/1.md", "media/bindings.jsonl"]
    assert diff["added"] == ["documents/new.md"]
    assert diff["removed"] == ["documents/old.md"]
    (old / "documents/1.md").write_text("tampered", encoding="utf8")
    with pytest.raises(ValueError, match="文件与清单"):
        read_baseline(old, "characters", [1])
