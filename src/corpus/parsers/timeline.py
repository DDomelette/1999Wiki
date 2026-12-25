"""Read selected event templates, named summon rows and story clocks from the Wiki."""
from __future__ import annotations

import re

from ..core.temporal import calendar_date, game_version, interval
from .templates import templates


POOLS = "征集系统"
STORY = "剧情时间线"


def activity_windows(title, text):
    for line, fields in templates(text, "活动数据"):
        for suffix in ("", "_gl"):
            keys = ("begin" + suffix, "end" + suffix)
            if not any(key in fields for key in keys):
                continue
            window = interval(*(calendar_date(fields.get(key)) for key in keys))
            yield {"kind": "activity", "name": title, "variant": suffix.lstrip("_") or "default",
                   "window": window, "after_update": fields.get("after_update" + suffix),
                   "source_ref": {"source": title, "line": line, "fields": keys}}


# In 征集系统 the table year supplies a missing year. A two-digit endpoint must
# agree with that year or the immediately following year. Do not guess a rollover.
_CLOCK = r"(?:\d{2}/)?\d{1,2}/\d{1,2}\s+(?:\d{1,2}:\d{2}|版本更新后)"
_RANGE = re.compile(rf"(?<![\d/])({_CLOCK}|公测开启)\s*-\s*({_CLOCK})\s*$")


def _pool_clock(raw, year):
    if year and raw != "公测开启" and "版本更新后" not in raw:
        parts = raw.split("/")
        if len(parts) == 3:
            short = int(parts.pop(0))
            year = next((n for n in (year, year + 1) if n % 100 == short), None)
        if year:
            parsed = calendar_date(f"{year}/{'/'.join(parts)}")
            return {**parsed, "raw": raw}
    return calendar_date(raw)


def pool_windows(text):
    """Only named card-pool rows. Preserve repeats, table headers and literal version tags."""
    header = None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(("{|", "|}", "==")):
            header = None
        if re.match(r"\|\s*colspan\s*=", line):
            match = re.search(r"'''(\d{4})年'''", line)
            header = (int(match[1]), i + 1) if match else None
        if not re.match(r"\|\s*\[\[(?:File|文件):卡池_", line, re.I):
            continue
        cells = []
        for j in range(i + 1, len(lines)):
            if lines[j].startswith(("|-", "|}")):
                break
            cells.append(lines[j])
        label = cells[0].split("<br")[0].lstrip("|").strip() if cells else ""
        name, _, repeat = label.partition("<sub>")
        times = [(i + n + 2, m) for n, cell in enumerate(cells) if (m := _RANGE.search(cell))]
        tags = re.findall(r"\{\{stagv\|([^|}]+)\}\}", "\n".join(cells))
        year, year_line = header or (None, None)
        stamp, pair = times[0] if len(times) == 1 else (None, None)
        window = interval(*(_pool_clock(raw, year) for raw in pair.groups())) if pair else None
        if window and window["status"] == "reversed" and pair[2].count("/") == 1:
            # An earlier month may be a rollover. Do not publish a fabricated end year.
            window["end"].update(value=None, precision=None, status="ambiguous")
            window["status"] = "incomplete"
        yield {"kind": "pool", "name": name.strip(), "subscript": repeat.removesuffix("</sub>") or None,
               "year_header": year, "versions": [game_version(t) for t in tags],
               "window": window, "raw_time": lines[stamp - 1] if stamp else None,
               "source_ref": {"source": POOLS, "line": i + 1, "year_line": year_line, "time_line": stamp}}


_FONT = re.compile(r"<font\s+color=\s*(#[0-9a-fA-F]{6})>([^<]+)</font>")
_REF = re.compile(r"<ref\b[^>]*?/\s*>|<ref\b[^>]*>.*?</ref>", re.I | re.S)
_AXES = ("暴雨纪年", "阿派朗岛纪年", "外界时空反映的年代")


def story_clocks(text):
    """Use the page legend, never infer a calendar from position or compute a civil date."""
    legend = {}
    for match in _FONT.finditer(text):
        for axis in _AXES:
            if text.startswith("为" + axis, match.end()):
                legend[match[1].lower()] = axis
    for line, fields in templates(text, "时间轴/节点"):
        raw = fields.get("时间", "")
        values = [(legend.get(color.lower()), value) for color, value in _FONT.findall(_REF.sub("", raw))]
        clocks = {}
        if len(values) == 3 and {k for k, v in values} == set(_AXES):
            for axis, value in values:
                parsed = calendar_date(value)
                if relative := re.fullmatch(r"(\d{4})\+(\d+)", value):
                    parsed.update(status="relative", base_year=relative[1], elapsed_years=int(relative[2]))
                clocks[axis] = parsed
        yield {"kind": "story", "name": fields.get("标题"), "raw_time": raw, "clocks": clocks,
               "source_ref": {"source": STORY, "line": line, "field": "时间"}}
