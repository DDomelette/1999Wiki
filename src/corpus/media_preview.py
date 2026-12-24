"""Resolve verified bindings into portable offline attachments for Markdown views."""
from __future__ import annotations

import hashlib
from pathlib import Path

from .media_index import MediaIndex, resolve_local


def export_image_previews(out: Path, images, catalog: MediaIndex, roots) -> dict[str, str]:
    """Map each published ref_id to a batch-relative file, keeping paths out of the entity."""
    paths = {}
    if not roots:
        return paths
    for image in images:
        if image["media_status"] != "local_verified" or image.get("mime") != "image/png":
            continue
        rows = catalog.by_media_id.get(image["media_id"], ())
        resource_id = image["resource_id"]
        if len(rows) != 1 or rows[0]["resource_id"] != resource_id:
            continue
        source = resolve_local(rows, roots, resource_id)
        if source is None:
            continue
        content = source.read_bytes()
        sha256 = hashlib.sha256(content).hexdigest()
        if (f"resource:sha256:{sha256}" != resource_id
                or not content.startswith(b"\x89PNG\r\n\x1a\n")):
            raise ValueError(f"预览图片内容与绑定不一致 {image['ref_id']}")
        path = out / "media" / "previews" / f"{sha256}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(content)
        if path.read_bytes() != content:
            raise ValueError(f"预览图片写入后复核失败 {image['ref_id']}")
        paths[image["ref_id"]] = path.relative_to(out).as_posix()
    return paths
