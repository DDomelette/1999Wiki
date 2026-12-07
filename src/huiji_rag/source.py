"""Read-only access to Huiji source manifests and source inventory evidence."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from src.huiji_rag.models import SourceInventory


_LOG = logging.getLogger(__name__)
_SNAPSHOT_NAME = re.compile(r"res1999_([0-9]{10})|incremental-([0-9]{8})")
_REVISION_FILES = ("wikitext.jsonl", "data_pages.jsonl")
_SNAPSHOT_FILES = (*_REVISION_FILES, "resources_manifest.jsonl")


def resolve_raw_snapshot(path: str | Path) -> Path:
    """Use a pinned snapshot or select the newest published snapshot in a parent directory."""
    root = Path(path).resolve()
    if all((root / name).is_file() for name in _REVISION_FILES):
        return root
    if not root.is_dir():
        raise FileNotFoundError(f"采集目录不存在：{root}")

    candidates = []
    for folder in root.iterdir():
        match = _SNAPSHOT_NAME.fullmatch(folder.name)
        if not match or not folder.is_dir():
            continue
        stamp = match[1] or (match[2] + "00")
        try:
            timestamp = datetime.strptime(stamp, "%Y%m%d%H")
        except ValueError:
            _LOG.warning("跳过日期无效的快照目录 %s", folder)
            continue
        candidates.append((timestamp, bool(match[1]), folder))

    for _, published_name, folder in sorted(candidates, reverse=True):
        problem = _snapshot_problem(folder, require_run_report=not published_name)
        if problem is None:
            return folder.resolve()
        _LOG.warning("跳过快照 %s，%s", folder, problem)

    legacy = root / "res1999"
    if _snapshot_problem(legacy) is None:
        return legacy.resolve()
    raise FileNotFoundError(f"采集目录下没有可用的完整快照：{root}")


def _snapshot_problem(folder: Path, *, require_run_report: bool = False) -> str | None:
    for name in _SNAPSHOT_FILES:
        file = folder / name
        if not file.is_file() or file.stat().st_size == 0:
            return f"{name} 缺失或为空"

    for name, key, expected in (
        ("incremental_report.json", "status", "completed"),
        ("integrity_report.json", "ok", True),
    ):
        report = folder / name
        if not report.is_file():
            if name == "incremental_report.json" and require_run_report:
                return "缺少增量完成报告"
            continue
        try:
            data = json.loads(report.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return f"{name} 无法读取"
        if not isinstance(data, dict) or type(data.get(key)) is not type(expected) or data[key] != expected:
            return f"{name} 未确认采集成功"
    return None


def iter_jsonl(path: str | Path) -> Iterator[dict[str, Any]]:
    target = Path(path)
    if not target.exists():
        return
    with target.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"JSONL row must be an object: {target}")
                yield row


def canonical_json_bytes(value: object) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        + "\n"
    ).encode("utf-8")


def sha256_json(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _resolve_under_root(raw_root: Path, value: str | Path) -> Path:
    candidate = (raw_root / Path(value)).resolve()
    try:
        candidate.relative_to(raw_root)
    except ValueError as error:
        raise ValueError(f"path escapes raw root: {value}") from error
    if candidate.suffix.casefold() == ".pyc":
        raise ValueError(f".pyc inputs are not permitted: {value}")
    return candidate


def _sorted_rows(rows: Iterator[dict[str, Any]]) -> tuple[dict[str, object], ...]:
    return tuple(
        sorted(
            (dict(row) for row in rows),
            key=canonical_json_bytes,
        )
    )


def capture_source_inventory(raw_root: Path) -> SourceInventory:
    root = Path(raw_root).resolve()
    if root.suffix.casefold() == ".pyc":
        raise ValueError(f".pyc inputs are not permitted: {raw_root}")
    if not root.is_dir():
        raise FileNotFoundError(f"raw root does not exist: {root}")

    pages_path = _resolve_under_root(root, "pages.jsonl")
    resources_path = _resolve_under_root(root, "resources_manifest.jsonl")
    if not pages_path.is_file() or not resources_path.is_file():
        raise FileNotFoundError("raw source manifests pages.jsonl and resources_manifest.jsonl are required")

    entity_rows = _sorted_rows(iter_jsonl(pages_path))
    resource_rows = _sorted_rows(iter_jsonl(resources_path))
    for row in resource_rows:
        local_relpath = row.get("local_relpath")
        if local_relpath:
            _resolve_under_root(root, str(local_relpath))

    inventory_payload = {
        "entity_rows": entity_rows,
        "resource_rows": resource_rows,
    }
    return SourceInventory(
        source_inventory_sha256=sha256_json(inventory_payload),
        entity_rows=entity_rows,
        resource_rows=resource_rows,
    )


class HuijiCrawlerDataSource:
    def __init__(self, raw_root: str | Path) -> None:
        self.raw_root = Path(raw_root)

    def _path(self, name: str) -> Path:
        return self.raw_root / name

    def iter_pages(self) -> Iterator[dict[str, Any]]:
        yield from iter_jsonl(self._path("pages.jsonl"))

    def iter_wikitext(self) -> Iterator[dict[str, Any]]:
        yield from iter_jsonl(self._path("wikitext.jsonl"))

    def iter_data_pages(self, prefix: str | None = None) -> Iterator[dict[str, Any]]:
        for row in iter_jsonl(self._path("data_pages.jsonl")):
            if prefix is not None and not str(row.get("title", "")).startswith(prefix):
                continue
            yield row

    def iter_resources(self) -> Iterator[dict[str, Any]]:
        yield from iter_jsonl(self._path("resources_manifest.jsonl"))

    def local_file_exists(self, local_relpath: str) -> bool:
        return (self.raw_root / local_relpath).exists()
