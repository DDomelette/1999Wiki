"""Walk document references and check paths against the original JSON."""
import json
import re


def resolve_path(value, path):
    """Resolve the subset of JSONPath used by corpus documents, requiring a unique match."""
    if not path.startswith("$"):
        raise ValueError(path)
    pos = 1
    while pos < len(path):
        if match := re.match(r"\.([^.\[]+)", path[pos:]):
            value = value[match[1]]
            pos += match.end()
        elif match := re.match(r"\[\?\(@\.(\w+)==(\d+)\)\]", path[pos:]):
            value, = [row for row in value if str(row.get(match[1])) == match[2]]
            pos += match.end()
        elif path[pos] == "[":
            key, end = json.JSONDecoder().raw_decode(path, pos + 1)
            if path[end] != "]":
                raise ValueError(path)
            value = value[key]
            pos = end + 1
        else:
            raise ValueError(path)
    return value


def references(value):
    if isinstance(value, list):
        for child in value:
            yield from references(child)
    elif isinstance(value, dict):
        if "source" in value and "path" in value:
            yield value
        else:
            for child in value.values():
                yield from references(child)
