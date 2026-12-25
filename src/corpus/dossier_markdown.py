"""Common list layout for entries, their children and attached media."""
from __future__ import annotations

import re


def _labels(item):
    for key, title in (("images", "图片"), ("audio", "音频")):
        links = item.get("media", {}).get(key, [])
        labels = dict.fromkeys(link["label"] for link in links if link.get("source_ref"))
        if labels:
            yield title, " · ".join(labels)


def entry_lines(item, *, depth=0, format_entry=None, media_labels=_labels):
    label, text = format_entry(item) if format_entry else (item["title"], item["text"])
    margin = "  " * depth
    yield f"{margin}- **{label}**"
    data = item.get("data", {})
    paragraph_labels = data.get("paragraph_labels", ())
    for index, line in enumerate(text.splitlines()):
        if item.get("kind") == "voice" or "step_id" in data:
            line = line.replace("<", "&lt;").replace(">", "&gt;")
        line = re.sub(r"(?<=[\w%】）)])\*(?=[+-]?\d)", r"\\*", line)
        if index < len(paragraph_labels):
            line = f"**{paragraph_labels[index]}** {line}"
        yield f"{margin}  {line}" if line else ""
    for child in item.get("entries", []):
        yield from entry_lines(child, depth=depth + 1, format_entry=format_entry, media_labels=media_labels)
    for title, labels in media_labels(item):
        yield f"{margin}  - **{title}**"
        yield f"{margin}    {labels}"
