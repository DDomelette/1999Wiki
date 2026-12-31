"""Verify the registry of a completed full build before cross-domain joins."""
import json

from .manifest import digest
from .registry import DEPENDENCIES, SCHEMA
from ..media_index import read_rows


def load_registry(folder, scope):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    # Full psychube builds also enumerate their IDs. Subsets use scope psychube-samples.
    if manifest["scope"] != scope or (scope != "psychube" and "selected_ids" in manifest):
        raise ValueError(f"需要完整的 {scope} 批次 {folder}")
    for file in ("relations/entities.jsonl", "relations/links.jsonl", DEPENDENCIES):
        if manifest["artifacts"].get(file) != digest(folder / file):
            raise ValueError(f"批次文件与清单不一致 {folder / file}")
    index = json.loads((folder / DEPENDENCIES).read_text(encoding="utf8"))
    if index["schema"] != SCHEMA:
        raise ValueError("来源依赖表版本不支持")
    entities = {}
    for row in read_rows(folder / "relations/entities.jsonl"):
        if row["id"] in entities:
            raise ValueError(f"实体重复 {row['id']}")
        entities[row["id"]] = row
    return manifest, entities, index["pages"]
