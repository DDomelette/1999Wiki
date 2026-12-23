"""Hash source files and record the generator behind a corpus build."""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
COMMON_SCRIPTS = (
    "scripts/build_corpus.py", "src/corpus/core/manifest.py", "src/corpus/core/snapshot.py",
    "src/corpus/core/source.py", "src/corpus/parsers/material.py", "src/huiji_rag/source.py",
    "src/corpus/core/registry.py", "src/corpus/relations.py", "src/corpus/parsers/psychube.py",
    "src/corpus/core/temporal.py", "src/corpus/parsers/versions.py", "src/corpus/parsers/lua.py",
    "src/corpus/parsers/templates.py", "src/corpus/times.py", "src/huiji_rag/text.py",
    "src/corpus/media_index.py", "src/huiji_rag/build/contracts.py", "src/huijiwiki/resource_downloader.py",
)


def digest(path):
    with path.open("rb") as stream:
        return {"bytes": path.stat().st_size, "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def provenance(scripts, selection):
    scripts = (*COMMON_SCRIPTS, *scripts)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    return {"branch": git("branch", "--show-current"), "commit": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--", *scripts)),
            "script_hashes": {name: digest(ROOT / name)["sha256"] for name in scripts},
            "python_version": platform.python_version(),
            "selection": selection}


def require_empty(out):
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"请使用空目录，当前目录已有文件 {out}")


def _content_hashes(artifacts):
    # The index and audit reports contain dates, build names and coverage commentary.
    return {name: item["sha256"] for name, item in artifacts.items()
            if name.startswith(("documents/", "entities/", "media/", "reference/"))}


def read_baseline(folder, scope, selected_ids=None):
    """Verify files against the previous manifest before treating them as a baseline."""
    previous = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if previous.get("scope") != scope or previous.get("selected_ids") != selected_ids:
        raise ValueError("对比批次的领域或所选编号不一致")
    hashes = _content_hashes(previous["artifacts"])
    if not hashes:
        raise ValueError("对比批次没有可比对的档案")
    root = folder.resolve()
    for name, expected in hashes.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or digest(path)["sha256"] != expected:
            raise ValueError(f"对比批次的文件与清单不一致 {name}")
    return previous


def publish_manifest(out, manifest, *, baseline=None):
    """Write the completion marker last. Compare deliverables separately from build metadata."""
    artifacts = {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
    if baseline is not None:
        old, new = _content_hashes(baseline["artifacts"]), _content_hashes(artifacts)
        common = old.keys() & new.keys()
        changed = sorted(name for name in common if old[name] != new[name])
        comparison = {
            "baseline": baseline["build"], "baseline_snapshot": baseline["source_snapshot"],
            "build": manifest["build"], "source_snapshot": manifest["source_snapshot"],
            "unchanged": len(common) - len(changed), "changed": changed,
            "added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()),
        }
        path = "audit/comparison.json"
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        write_json(out / path, comparison)
        artifacts[path] = digest(out / path)
        print(f"对比 {comparison['baseline']}，一致 {comparison['unchanged']}，变化 {len(changed)}，"
              f"新增 {len(comparison['added'])}，移除 {len(comparison['removed'])}")
    manifest["artifacts"] = artifacts
    write_json(out / "manifest.json", manifest)
