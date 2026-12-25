"""One snapshot index, with independent evidence and diagnostics per entity."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from copy import copy
from pathlib import Path

from src.corpus.media_index import MediaIndex


MANIFEST = "resources_manifest.jsonl"


class Snapshot:
    def __init__(self, root: Path, *, media_locations=None, index_data=True):
        self.root = root
        self.media_catalog = MediaIndex.load(media_locations)
        self.sources = {}
        self.reads = set()
        self.issues = []
        self.offsets = {}
        self.cache = {}
        self.resources = None
        if index_data:
            self.index("data_pages.jsonl")

    def for_entity(self):
        """Share source indexes while keeping each entity's evidence independent."""
        snapshot = copy(self)
        snapshot.cache = {}
        snapshot.sources = {}
        snapshot.reads = set()
        snapshot.issues = list(self.issues)
        return snapshot

    def index(self, filename, titles=None):
        """Index line offsets. Retain the latest revision of a uniquely identified page."""
        path = self.root / filename
        title_pattern = re.compile(rb'"title"\s*:\s*("(?:\\.|[^"\\])*")')
        offset = 0
        with path.open("rb") as file:
            for number, line in enumerate(file, 1):
                start, offset = offset, offset + len(line)
                # The wrapper title is outside the escaped content string.
                match = title_pattern.search(line)
                if not match:
                    continue
                title = json.loads(match[1])
                if titles is not None and title not in titles:
                    continue
                row = json.loads(line)
                if row.get("title") != title:
                    raise ValueError(f"Unexpected wrapper title at {filename}:{number}")
                identity = (row["site"], row["pageid"])
                revision = int(row["revid"])
                digest = row["content_sha256"]
                key = (filename, title)
                current = self.offsets.get(key)
                if current and current["identity"] != identity:
                    current["conflict"] = "同名来源对应多个页面身份"
                    continue
                if current and current["revision"] == revision and current["digest"] != digest:
                    current["conflict"] = "同一修订存在不同内容"
                    continue
                if current and (current.get("conflict") or current["revision"] >= revision):
                    continue
                self.offsets[key] = {
                    "identity": identity, "revision": revision, "digest": digest,
                    "start": start, "line": number, "invalid": row.get("json_valid") is False,
                }

    def issue(self, source, path, message):
        evidence = {"source": source, "path": path, "message": message}
        if evidence not in self.issues:
            self.issues.append(evidence)

    def record(self, title, *, wiki=False, report_missing=True):
        filename = "wikitext.jsonl" if wiki else "data_pages.jsonl"
        key = (filename, title)
        # Optional lookups matter too. A page missing today can appear in the next snapshot.
        self.reads.add(key)
        if key in self.cache:
            return self.cache[key]
        location = self.offsets.get(key)
        if location is None:
            if report_missing:
                self.issue(title, "$", "本地快照缺少源页")
            return None
        if location.get("conflict"):
            self.issue(title, "$", location["conflict"])
            return None
        with (self.root / filename).open("rb") as file:
            file.seek(location["start"])
            row = json.loads(file.readline())
        if row.get("json_valid") is False:
            self.issue(title, "$", "源页的 JSON 校验失败")
            return None
        if hashlib.sha256(row["content"].encode("utf-8")).hexdigest() != location["digest"]:
            raise ValueError(f"来源内容与快照摘要不一致 {filename} 第 {location['line']} 行 {title}")
        try:
            content = row["content"] if wiki else json.loads(row["content"])
        except json.JSONDecodeError:
            self.issue(title, "$", "源页的 JSON 无法解析")
            return None
        self.sources[title] = {
            "file": filename, "line": location["line"], "site": row["site"], "page_id": row["pageid"],
            "revision": row["revid"], "url": row["source_url"], "content_sha256": row["content_sha256"],
            "revision_timestamp": row.get("timestamp"), "fetched_at": row.get("fetched_at"),
        }
        self.cache[key] = content
        return content

    def ref(self, title, path):
        return {"source": title, "path": path}

    def media_index(self):
        catalog = {}
        path = self.root / MANIFEST
        if not path.is_file():
            self.issue(MANIFEST, "$", "本地快照缺少资源清单")
            return catalog
        with path.open(encoding="utf-8-sig") as stream:
            for line, raw in enumerate(stream, 1):
                if not raw.strip():
                    continue
                row = json.loads(raw)
                key = (row["site"], file_title(row["name"]))
                last = catalog.get(key)
                seen_at = row.get("seen_at") or ""
                if last and last["seen_at"] > seen_at:
                    continue
                identity = (row.get("sha1"), row.get("mime"), row.get("size"))
                if last and last["seen_at"] == seen_at and last["identity"] != identity:
                    last["ambiguous"] = True
                    continue
                if last and last["seen_at"] == seen_at:
                    continue
                catalog[key] = {
                    "title": row["title"], "name": row["name"], "seen_at": seen_at,
                    "identity": identity, "line": line, "url": row.get("url"),
                }
        return catalog

    def resource(self, site, filename, media_type):
        if self.resources is None:
            self.resources = self.media_index()
        if not self.resources:
            return None
        row = self.resources.get((site, file_title(filename)))
        if not row or row.get("ambiguous"):
            detail = "存在同时间的冲突资源" if row else "资源清单缺少对应文件"
            self.issue(MANIFEST, f"文件.{filename}", detail)
            return None
        sha1, mime, size = row["identity"]
        if not re.fullmatch(r"[0-9a-fA-F]{40}", sha1 or "") or not (mime or "").startswith(f"{media_type}/"):
            self.issue(MANIFEST, f"文件.{filename}", f"资源哈希或 {media_type} 类型待核对")
            return None
        title = row["title"]
        self.sources[title] = {
            "file": MANIFEST, "line": row["line"], "site": site, "url": row["url"], "sha1": sha1.lower(), "size": size,
            "mime": mime, "seen_at": row["seen_at"],
        }
        return {"filename": row["name"], "mime": mime, "source_ref": self.ref(title, "$.sha1")}


def file_title(filename):
    # MediaWiki treats underscores as spaces and capitalizes a file title's first letter.
    title = unicodedata.normalize("NFC", filename).replace("_", " ").strip()
    # A 剧情立绘 parameter can contain a full wiki title while the manifest stores a bare name.
    title = re.sub(r"^(?:File|文件):\s*", "", title, flags=re.IGNORECASE)
    return title[:1].upper() + title[1:]
