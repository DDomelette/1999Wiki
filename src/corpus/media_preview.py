"""Resolve verified bindings into portable offline attachments for Markdown views."""
from __future__ import annotations

import hashlib
from pathlib import Path

from .media_index import MediaIndex, resolve_local


def _local_bytes(image, catalog, roots):
    if not roots or image["media_status"] != "local_verified" or image.get("mime") != "image/png":
        return None
    rows = catalog.by_media_id.get(image["media_id"], ())
    resource_id = image["resource_id"]
    if len(rows) != 1 or rows[0]["resource_id"] != resource_id:
        return None
    source = resolve_local(rows, roots, resource_id)
    if source is None:
        return None
    content = source.read_bytes()
    if (f"resource:sha256:{hashlib.sha256(content).hexdigest()}" != resource_id
            or not content.startswith(b"\x89PNG\r\n\x1a\n")):
        raise ValueError(f"预览图片内容与绑定不一致 {image['ref_id']}")
    return content


def export_image_previews(out: Path, images, catalog: MediaIndex, roots, *, capture=None, sources=None) -> dict[str, str]:
    """Map each published ref_id to a batch-relative file, keeping paths out of the entity."""
    paths = {}
    for image in images:
        content = _local_bytes(image, catalog, roots)
        suffix = "png"
        if content is None:
            if not capture or image["media_status"] in ("conflict", "unmatched"):
                continue
            result = capture.match(sources[image["source_ref"]["source"]])
            if result is None:
                continue
            content, evidence = result
            image["preview"] = evidence
            suffix = evidence["mime"].split("/")[1]
        sha256 = hashlib.sha256(content).hexdigest()
        path = out / "media" / "previews" / f"{sha256}.{suffix}"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(content)
        if path.read_bytes() != content:
            raise ValueError(f"预览图片写入后复核失败 {image['ref_id']}")
        paths[image["ref_id"]] = path.relative_to(out).as_posix()
    return paths
