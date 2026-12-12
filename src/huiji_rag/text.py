"""Text cleanup helpers for Huiji wiki content."""
from __future__ import annotations

import html
import re


def clean_huiji_text(value: object) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\[\[([^|\]]+)\|([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return compact_lines(text)


def compact_lines(value: str) -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


def split_wikitext_top_level(text: str, separator: str) -> list[str]:
    parts = []
    start = index = link_depth = template_depth = 0
    while index < len(text):
        token = text[index:index + 2]
        if token == "[[":
            link_depth += 1
        elif token == "]]" and link_depth:
            link_depth -= 1
        elif token == "{{":
            template_depth += 1
        elif token == "}}" and template_depth:
            template_depth -= 1
        elif not link_depth and not template_depth and text.startswith(separator, index):
            parts.append(text[start:index])
            index += len(separator)
            start = index
            continue
        else:
            index += 1
            continue
        index += 2
    parts.append(text[start:])
    return parts


def short_summary(value: str, max_chars: int = 240) -> str:
    text = compact_lines(value)
    if len(text) <= max_chars:
        return text
    match = re.search(r"[。！？.!?]", text[max_chars:])
    if match and match.end() <= 40:
        return text[: max_chars + match.end()].rstrip()
    return text[:max_chars].rstrip()

