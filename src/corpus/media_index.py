"""Content-addressed media locations, kept separate from corpus text and bindings."""
from __future__ import annotations

import json
import os
import re
import stat
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.huiji_rag.build.contracts import compute_media_id, compute_resource_id, validate_media_v3_row
from src.huijiwiki.resource_downloader import file_digests


def write_rows(path: Path, rows):
    """Publish a complete JSONL in one replacement, even when refreshing a live index."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8", newline="\n") as stream:
            temp = Path(stream.name)
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def read_rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def _linked(path):
    return path.is_symlink() or (os.name == "nt" and path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _scan_error(error):
    raise error


def parse_roots(specs):
    """Use the same logical directory names for indexing and offline lookup."""
    roots = {}
    for spec in specs:
        key, _, folder = spec.partition("=")
        if (not re.fullmatch(r"[A-Za-z0-9_-]+", key) or key in roots
                or not folder or not Path(folder).is_dir()):
            raise ValueError(f"资源目录无效或重复 {spec}")
        roots[key] = Path(folder).resolve()
    return roots


def scan_files(roots):
    """Read the bytes under explicitly named media roots, regardless of the file name."""
    for name, folder in sorted(roots.items()):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or not folder.is_dir():
            raise ValueError(f"无效资源根目录 {name}")
        root = folder.resolve()
        for current, folders, files in os.walk(root, onerror=_scan_error):
            directory = Path(current)
            folders[:] = sorted(d for d in folders if not _linked(directory / d))
            for filename in sorted(files):
                path = directory / filename
                if _linked(path) or not path.is_file() or filename.endswith(".part"):
                    continue
                before = path.stat()
                sha1, sha256 = file_digests(path)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError(f"扫描期间资源发生变化 {filename}")
                yield (compute_media_id(sha1), compute_resource_id(sha256), after.st_size,
                       {"root": name, "local_relpath": path.relative_to(root).as_posix()})


def index_media(roots, catalogs=()):
    """Merge identical files and retain conflicting SHA-256 candidates for review."""
    records = {}

    def add(media_id, resource_id, size):
        key = media_id, resource_id
        row = records.setdefault(key, {"media_id": media_id, "resource_id": resource_id, "size": size,
                                       "locations": [], "object_keys": []})
        if row["size"] != size:
            raise ValueError(f"同一内容编号对应不同大小 {resource_id}")
        return row

    for media_id, resource_id, size, location in scan_files(roots):
        add(media_id, resource_id, size)["locations"].append(location)
    for catalog in catalogs:
        for item in read_rows(catalog):
            validate_media_v3_row(item)
            row = add(item["media_id"], item["resource_id"], item["size"])
            if item["object_key"] and item["object_key"] not in row["object_keys"]:
                row["object_keys"].append(item["object_key"])
    return [records[key] for key in sorted(records)]


def resolve_local(index, roots, identifier):
    """Return a checked local file or None. Never fall back to a remote URL or a file name."""
    candidates = [r for r in index if identifier in (r["resource_id"], r["media_id"])]
    if len({r["resource_id"] for r in candidates}) != 1:
        return None
    for row in candidates:
        for location in row["locations"]:
            folder = roots.get(location["root"])
            if not folder:
                continue
            root = folder.resolve()
            rel = Path(location["local_relpath"])
            if rel.anchor or ".." in rel.parts:
                continue
            path = root / rel
            if not path.is_file() or not path.resolve().is_relative_to(root) or path.stat().st_size != row["size"]:
                continue
            sha1, sha256 = file_digests(path)
            if compute_resource_id(sha256) == row["resource_id"] and compute_media_id(sha1) == row["media_id"]:
                return path
    return None


class MediaIndex:
    def __init__(self, rows=()):
        self.by_media_id = defaultdict(list)
        for row in rows:
            if not re.fullmatch(r"media:sha1:[0-9a-f]{40}", row["media_id"]) or not re.fullmatch(
                r"resource:sha256:[0-9a-f]{64}", row["resource_id"]
            ):
                raise ValueError("媒体索引包含无效哈希")
            self.by_media_id[row["media_id"]].append(row)

    @classmethod
    def load(cls, path):
        return cls(read_rows(path)) if path else cls()

    def match(self, source):
        if not source:
            return None, None, "unmatched"
        media_id = compute_media_id(source["sha1"])
        rows = self.by_media_id.get(media_id)
        if not rows:
            return media_id, None, "source_only"
        if len(rows) != 1:
            return media_id, None, "conflict"
        row = rows[0]
        if source.get("size") is not None and source["size"] != row["size"]:
            return media_id, None, "conflict"
        if source.get("content_sha256") and compute_resource_id(source["content_sha256"]) != row["resource_id"]:
            return media_id, None, "conflict"
        return media_id, row["resource_id"], "local_verified" if row["locations"] else "catalog_only"
