"""Read only image responses from a local capture. Never replay requests or export headers."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from urllib.parse import urlsplit


def _source_path(url):
    """Map a CDN rendition to its original path, including the wiki and storage directories."""
    parsed = urlsplit(url or "")
    if parsed.scheme != "https" or parsed.query or parsed.fragment:
        return None
    if parsed.netloc == "huiji-public.huijistatic.com":
        return parsed.path, 0
    if parsed.netloc == "huiji-thumb.huijistatic.com":
        thumb = re.fullmatch(r"(/[^/]+/uploads/)thumb/([a-f0-9]/[a-f0-9]{2}/)([^/]+)/([1-9]\d*)px-\3",
                             parsed.path)
        if thumb:
            return "".join(thumb.groups()[:3]), int(thumb[4])
    return None


def _valid_image(data, mime):
    if mime == "image/png":
        return (data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                and data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"))
    return (mime == "image/webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X") and int.from_bytes(data[4:8], "little") + 8 == len(data))


class HarPreviews:
    """Capture evidence is separate from the original's media_id, resource_id and binding."""

    def __init__(self, path):
        self.responses = {}
        content = path.read_bytes()
        self.digest = {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        entries = json.loads(content.decode("utf-8-sig")).get("log", {}).get("entries")
        if not isinstance(entries, list):
            raise ValueError("HAR 缺少 log.entries")
        for index, entry in enumerate(entries):
            response = entry.get("response", {})
            body = response.get("content", {})
            mime = body.get("mimeType")
            if (response.get("status") != 200 or body.get("encoding") != "base64"
                    or mime not in ("image/png", "image/webp") or not body.get("text")):
                continue
            key = _source_path(entry.get("request", {}).get("url"))
            if key:
                self.responses.setdefault(key[0], []).append((key[1], index, mime, body["text"]))

    def match(self, source):
        key = _source_path(source.get("url"))
        if not key or key[1] or source["mime"] != "image/png":
            return None
        # Prefer exact bytes, then the largest unambiguous rendition of this source.
        candidates = {}
        for width, index, mime, text in self.responses.get(key[0], ()):
            try:
                data = base64.b64decode(text, validate=True)
            except ValueError:
                continue
            if not _valid_image(data, mime):
                continue
            if not width and (hashlib.sha1(data).hexdigest() != source["sha1"]
                              or source["size"] not in (None, len(data)) or mime != source["mime"]):
                continue
            sha256 = hashlib.sha256(data).hexdigest()
            evidence = {"kind": "thumbnail" if width else "original", "mime": mime, "sha256": sha256,
                        "har_entry": index, "source_media_id": "media:sha1:" + source["sha1"]}
            candidates.setdefault(width, {})[sha256] = data, evidence
        if candidates:
            choices = candidates.get(0) or candidates[max(candidates)]
            if len(choices) == 1:
                return next(iter(choices.values()))
        return None
