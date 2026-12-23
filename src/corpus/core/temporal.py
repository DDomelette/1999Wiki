"""Partial calendar dates, local or offset clocks, and opaque game version identifiers."""
from __future__ import annotations

import re
from datetime import date, datetime


_DAY = re.compile(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})"
                  r"(?:\s*[T ](\d{1,2}):(\d\d)(?::(\d\d))?(Z|[+-]\d\d:\d\d)?)?")
_CHINESE_DAY = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日")
_MONTH_DAY = re.compile(r"(\d{1,2})/(\d{1,2})|(\d{1,2})月(\d{1,2})日")


def _result(raw, value=None, precision=None, status=None):
    if status is None:
        status = "ok" if value is not None else "missing" if raw is None or str(raw).strip() == "" else "unparsed"
    return {"raw": raw, "value": value, "precision": precision, "status": status}


def game_version(raw):
    """Never convert a version to a number. S-series IDs have no numeric ordering here."""
    text = raw.strip() if isinstance(raw, str) else ""
    match = re.fullmatch(r"[vV]?([0-9]+(?:\.[0-9]+)+|S[0-9]+)(?:\s*版本)?", text)
    result = _result(raw, match[1] if match else None)
    result.pop("precision")
    result["series"] = ("special" if match[1].startswith("S") else "numbered") if match else None
    return result


def version_label(code):
    return f"{code}版本" if code and not code.startswith("S") else code or ""


def calendar_date(raw, *, birthday=False):
    """Return only the precision supplied. A month/day can never become a release date."""
    text = raw.strip() if isinstance(raw, str) else ""
    try:
        if birthday:
            if match := _MONTH_DAY.fullmatch(text):
                month, day = map(int, filter(None, match.groups()))
                date(2000, month, day)  # Validate recurring Feb 29, never emit a birth year.
                return _result(raw, f"--{month:02}-{day:02}", "month_day")
        elif match := _CHINESE_DAY.fullmatch(text):
            return _result(raw, date(*map(int, match.groups())).isoformat(), "day")
        elif match := _DAY.fullmatch(text):
            year, _, month, day, hour, minute, second, zone = match.groups()
            ymd = date(int(year), int(month), int(day)).isoformat()
            if hour is None:
                return _result(raw, ymd, "day")
            if zone and zone != "Z" and (int(zone[1:3]) > 23 or int(zone[-2:]) > 59):
                raise ValueError("invalid offset")
            clock = f"{ymd}T{int(hour):02}:{minute}" + (f":{second}" if second else "") + (zone or "")
            datetime.fromisoformat(clock.replace("Z", "+00:00"))
            return _result(raw, clock, "second" if second else "minute")
        elif match := re.fullmatch(r"(\d{4})(?:年|[-/](\d{1,2})|年(\d{1,2})月)?", text):
            year, month = int(match[1]), match[2] or match[3]
            date(year, int(month or 1), 1)
            if month:
                return _result(raw, f"{year:04}-{int(month):02}", "month")
            return _result(raw, f"{year:04}", "year")
    except ValueError:
        return _result(raw, status="invalid")
    return _result(raw)


def interval(start, end):
    """Validate a pair of normalized calendar values without changing either endpoint."""
    result = {"start": start, "end": end, "status": "incomplete"}
    if start["status"] != "ok" or end["status"] != "ok":
        return result
    precision = start["precision"]
    if precision != end["precision"] or precision not in {"day", "minute", "second", "month", "year"}:
        result["status"] = "incomparable"
        return result
    a, b = start["value"], end["value"]
    if precision in {"minute", "second"}:
        a, b = (datetime.fromisoformat(value.replace("Z", "+00:00")) for value in (a, b))
        if (a.tzinfo is None) != (b.tzinfo is None):
            result["status"] = "incomparable"
            return result
    result["status"] = "reversed" if a > b else "ok"
    return result
