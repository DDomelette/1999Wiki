"""Shared lexical subset for reading static Lua modules without executing code."""
import re


# Tokenize only the literal subset needed here. Ignore comments, keep strings opaque
# and retain line numbers so the reader can verify a field in the exact revision.
_TOKEN = re.compile(
    r"(?P<comment>--(?:\[(?P<c>=*)\[.*?\](?P=c)\]|[^\n]*))"
    r"|\[(?P<s>=*)\[.*?\](?P=s)\]"
    r"""|(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"|\w+|\.\.|==|\S", re.S,
)


def tokens(lua):
    result = []
    for token in _TOKEN.finditer(lua):
        if token["comment"] is not None:
            continue
        value = token[0]
        if token["string"]:
            value = '"' + value[1:-1] + '"'
        result.append((value, token.start()))
    return result
