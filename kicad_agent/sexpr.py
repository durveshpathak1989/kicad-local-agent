"""Minimal s-expression parser/writer for KiCad files (stdlib only)."""

from __future__ import annotations


def loads(text: str):
    """Parse an s-expression string into nested lists of str/atoms."""
    tokens = _tokenize(text)
    pos = 0

    def parse():
        nonlocal pos
        token = tokens[pos]
        pos += 1
        if token == "(":
            node = []
            while tokens[pos] != ")":
                node.append(parse())
            pos += 1
            return node
        return token

    result = parse()
    return result


def _tokenize(text: str):
    tokens, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c in "()":
            tokens.append(c)
            i += 1
        elif c == '"':
            j, out = i + 1, []
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    out.append(text[j:j + 2])
                    j += 2
                elif text[j] == '"':
                    break
                else:
                    out.append(text[j])
                    j += 1
            tokens.append(QuotedString("".join(out)))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            tokens.append(text[i:j])
            i = j
    return tokens


class QuotedString(str):
    """String that was quoted in the source and must be re-quoted on output."""


def quote(value) -> str:
    text = str(value)
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def dumps(node, indent: int = 0) -> str:
    """Serialize nested lists back to KiCad-style s-expressions."""
    if isinstance(node, QuotedString):
        return quote(node)
    if not isinstance(node, list):
        return str(node)
    flat = all(not isinstance(child, list) for child in node)
    inner = [dumps(child, indent + 1) for child in node]
    if flat or sum(len(part) for part in inner) < 70:
        return "(" + " ".join(inner) + ")"
    pad = "  " * (indent + 1)
    head = inner[0]
    parts = [f"({head}"]
    for part in inner[1:]:
        parts.append(f"\n{pad}{part}")
    parts.append(")")
    return "".join(parts)


def find_all(node, key: str):
    return [child for child in node if isinstance(child, list) and child and child[0] == key]


def find_one(node, key: str):
    matches = find_all(node, key)
    return matches[0] if matches else None
