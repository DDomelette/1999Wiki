"""Read named fields from a template while leaving nested templates intact."""
import re

from src.huiji_rag.text import split_wikitext_top_level


WIKI_TEMPLATE_BRACES = re.compile(r"\{\{|\}\}")


def wiki_template_end(text, start):
    depth = 0
    for token in WIKI_TEMPLATE_BRACES.finditer(text, start):
        depth += 1 if token[0] == "{{" else -1
        if depth == 0:
            return token.end()
    return None


def named_wiki_params(body, separator):
    params = {}
    current_key = None
    for part in split_wikitext_top_level(body, separator):
        key, assignment, value = part.partition("=")
        if assignment and key.strip() and "\n" not in key:
            current_key = key.strip()
            params[current_key] = value
        elif current_key is not None:
            params[current_key] += separator + part
    return {key: value.strip() for key, value in params.items()}


def templates(text, name):
    """Yield (source line, fields) for literal template names, ignoring HTML comments."""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    for match in re.finditer(r"\{\{\s*" + re.escape(name) + r"\s*(?=[|}])", text):
        end = wiki_template_end(text, match.start())
        if end is None:
            raise ValueError(f"{name}模板未闭合")
        yield text.count("\n", 0, match.start()) + 1, named_wiki_params(text[match.end():end - 2], "|")
