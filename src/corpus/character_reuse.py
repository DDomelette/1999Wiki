"""Reuse parsed character content only when its inputs still agree with the old build."""
from __future__ import annotations

import json
from collections import defaultdict

from .core.manifest import digest, write_json
from .core.registry import DEPENDENCIES, SCHEMA, WIKI, changed_page, entity_id
from .core.snapshot import MANIFEST


class CharacterReuse:
    def __init__(self, folder, baseline, inputs, generator):
        self.folder = folder
        self.previous = baseline
        self.old = {r["id"]: r for r in baseline["documents"] + baseline["reference_documents"]}
        self.dependencies = defaultdict(list)
        self.rebuilt = {}
        self.reused = []
        self.reset = []
        for key in (MANIFEST, "media_locations"):
            if inputs.get(key) != baseline["inputs"].get(key):
                self.reset.append(key)
        if baseline["generator"].get("script_hashes") != generator["script_hashes"]:
            self.reset.append("generator")
        if DEPENDENCIES not in baseline["artifacts"]:
            self.reset.append("missing_dependencies")
            return
        path = folder / DEPENDENCIES
        if digest(path) != baseline["artifacts"][DEPENDENCIES]:
            raise ValueError("基准批次的来源依赖表与清单不符")
        index = json.loads(path.read_text(encoding="utf8"))
        if index["schema"] != SCHEMA:
            self.reset.append("dependency_schema")
            return
        for page in index["pages"]:
            for key in page["owners"]:
                self.dependencies[key].append(page)

    def __call__(self, character, scope):
        actor = character.src
        key = entity_id("character", character.id)
        old = self.old.get(character.id)
        pages = self.dependencies.get(key)
        if self.reset:
            self.rebuilt[key] = ["global"]
            return None
        if (not old or not pages or old["name"] != character.name
                or old["is_online"] != (scope == "official")):
            self.rebuilt[key] = ["new_or_changed_identity"]
            return None
        changed = sorted(page["title"] for page in pages if changed_page(page, actor.offsets))
        if changed:
            self.rebuilt[key] = changed
            return None

        # The manifest and content hashes have already been checked by read_baseline.
        relative = old["entity"]
        if relative not in self.previous["artifacts"] or not relative.startswith(("entities/", "reference/")):
            raise ValueError(f"未校验的基准档案 {relative}")
        doc = json.loads((self.folder / relative).read_text(encoding="utf8"))
        expected = {(p["file"], p["title"]) for p in pages}
        recorded = {(s["file"], t) for t, s in doc["sources"].items() if s["file"] != MANIFEST}
        if not (actor.reads | recorded) <= expected or doc["character"]["id"] != character.id:
            raise ValueError(f"基准依赖与角色档案不一致 {key}")
        # Preserve original source order. Line numbers, fetch timestamps and snapshot names
        # can change even if every source revision is identical. Validation runs again below.
        actor.reads.update(expected)
        for title, source in doc["sources"].items():
            if source["file"] == MANIFEST:
                actor.sources[title] = source
                continue
            if actor.record(title, wiki=source["file"] == WIKI) is None:
                raise ValueError(f"复用档案时无法读取来源 {title}")
            doc["sources"][title] = actor.sources[title]
        doc["source_snapshot"] = actor.root.name
        self.reused.append(key)
        return doc

    def export(self, out, exported):
        removed = sorted(set(self.old) - set(exported))
        data = {"baseline": self.previous["build"], "global_reasons": self.reset,
                "rebuilt": self.rebuilt, "reused": self.reused,
                "removed": [entity_id("character", i) for i in removed]}
        write_json(out / "audit/rebuild.json", data)
        return {"baseline": data["baseline"], "rebuilt": len(self.rebuilt),
                "reused": len(self.reused), "removed": len(removed)}
