"""Stable, source-qualified identities and two independent kinds of edges."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from src.corpus.core.manifest import write_json
from src.corpus.media_index import write_rows


DEPENDENCIES = "audit/dependencies.json"
SCHEMA = "corpus-v2-dependencies/v1"
DATA = "data_pages.jsonl"
WIKI = "wikitext.jsonl"


def entity_id(namespace: str, *parts: int) -> str:
    """Use source IDs, never display names, aliases, list positions or a computed kind."""
    if not namespace.isidentifier() or not parts or any(type(p) is not int or p < 0 for p in parts):
        raise ValueError(f"无效实体编号 {namespace} {parts}")
    return f"{namespace}:" + "/".join(map(str, parts))


def version(source):
    """Keep revision identity separate from line numbers and fetch timestamps."""
    if source is None:
        return None
    return {key: source[key] for key in ("site", "page_id", "revision", "content_sha256")}


def changed_page(page, offsets):
    """Compare logical revisions, ignoring the physical position in a new snapshot."""
    row = offsets.get((page["file"], page["title"]))
    if row is None:
        return page["version"] is not None
    if row.get("conflict") or row.get("invalid"):
        return True
    site, page_id = row["identity"]
    return page["version"] != {"site": site, "page_id": page_id, "revision": row["revision"],
                               "content_sha256": row["digest"]}


class Registry:
    def __init__(self):
        self.entities = {}
        self.links = []
        self.pages = {}

    def register(self, key, name, kind, title, source, *, scope=None):
        if not name or not source:
            raise ValueError(f"实体缺少名称或来源 {key}")
        row = {"id": key, "name": name, "kind": kind, "source": title, **version(source)}
        if scope:
            row["scope"] = scope
        if self.entities.setdefault(key, row) != row:
            raise ValueError(f"同一编号的实体信息冲突 {key}")
        return key

    def link(self, subject, predicate, target, **evidence):
        if subject not in self.entities or target not in self.entities:
            raise ValueError(f"关联缺少已登记的实体 {subject} → {target}")
        row = {"subject": subject, "predicate": predicate, "object": target, **evidence}
        if scope := self.entities[subject].get("scope"):
            row["scope"] = scope
        self.links.append(row)

    def depend(self, owner, filename, title, source, *, unreadable=False):
        """A reader depends only on the pages it actually uses, including missing pages."""
        if owner not in self.entities or (source and source["file"] != filename):
            raise ValueError(f"依赖与实体或来源不符 {owner} {title}")
        revision = {"unreadable": True} if unreadable else version(source)
        page = self.pages.setdefault((filename, title), {"version": revision, "owners": set()})
        if page["version"] != revision:
            raise ValueError(f"同批来源修订冲突 {filename} {title}")
        page["owners"].add(owner)

    def export(self, out: Path):
        pages = [{"file": file, "title": title, "version": meta["version"], "owners": sorted(meta["owners"])}
                 for (file, title), meta in sorted(self.pages.items())]
        summary = {"entities": dict(Counter(r["kind"] for r in self.entities.values())),
                   "links": dict(Counter(r["predicate"] for r in self.links)),
                   "pages": len(pages), "missing_pages": sum(p["version"] is None for p in pages)}
        write_rows(out / "relations/entities.jsonl", (self.entities[k] for k in sorted(self.entities)))
        write_rows(out / "relations/links.jsonl", self.links)
        (out / "audit").mkdir(parents=True, exist_ok=True)
        write_json(out / DEPENDENCIES, {"schema": SCHEMA, "pages": pages})
        return summary
