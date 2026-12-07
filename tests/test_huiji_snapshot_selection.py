import json
from pathlib import Path

import pytest

from src.huiji_rag.source import resolve_raw_snapshot


def _snapshot(root: Path, name: str) -> Path:
    folder = root / name
    folder.mkdir()
    for filename in ("wikitext.jsonl", "data_pages.jsonl", "resources_manifest.jsonl"):
        (folder / filename).write_text("{}\n", encoding="utf-8")
    return folder


def test_parent_selects_latest_published_calendar_hour(tmp_path: Path):
    old = _snapshot(tmp_path, "res1999_2026120208")
    latest = _snapshot(tmp_path, "res1999_2026120223")
    _snapshot(tmp_path, "res1999_2026120224")
    _snapshot(tmp_path, "res1999_2026120300.partial")
    incomplete = _snapshot(tmp_path, "res1999_2026120301")
    (incomplete / "data_pages.jsonl").write_bytes(b"")
    failed = _snapshot(tmp_path, "res1999_2026120302")
    (failed / "integrity_report.json").write_text('{"ok": false}', encoding="utf-8")

    assert resolve_raw_snapshot(tmp_path) == latest
    assert resolve_raw_snapshot(old) == old


def test_legacy_incremental_requires_a_completed_report(tmp_path: Path):
    legacy = _snapshot(tmp_path, "res1999")
    old_incremental = _snapshot(tmp_path, "incremental-20261201")
    newer_incremental = _snapshot(tmp_path, "incremental-20261202")

    assert resolve_raw_snapshot(tmp_path) == legacy

    (old_incremental / "incremental_report.json").write_text(
        json.dumps({"status": "completed"}), encoding="utf-8",
    )
    (newer_incremental / "incremental_report.json").write_text(
        json.dumps({"status": "running"}), encoding="utf-8",
    )
    assert resolve_raw_snapshot(tmp_path) == old_incremental


def test_no_snapshot_reports_the_parent_directory(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="没有可用的完整快照") as error:
        resolve_raw_snapshot(tmp_path)
    assert str(tmp_path) in str(error.value)
