import re
import string
from collections.abc import Iterable, Mapping
from types import MappingProxyType

from contentgen.model.project import Placeholder, PlaceholderType, StringEntry
from contentgen.xmlio.parser import XmlDocument, get_attr

StringIndex = Mapping[str, StringEntry]


# region Strings
def read_strings(docs: Iterable[XmlDocument]) -> StringIndex:
    """Lee las entradas <string> de los ficheros de values."""
    string_index: dict[str, StringEntry] = {}
    for doc in docs:
        if doc.root.tag != "resources":
            continue
        for child in doc.root.children:
            if child.tag != "string":
                continue
            key = get_attr(child, None, "name")
            if not key:
                continue

            translatable_str = get_attr(child, None, "translatable") or "true"
            translatable = translatable_str.lower() != "false"

            value = _clean_android_string(child.text)
            placeholders = _extract_placeholders(value)

            string_index[key] = StringEntry(
                key=key,
                value=value,
                translatable=translatable,
                placeholders=placeholders,
            )
    return MappingProxyType(string_index)
# endregion


# region Helpers
_PLACEHOLDER_RE = re.compile(
    r"%%|%(\d+\$)?[\-\+#0,(]*\d*(?:\.\d+)?([tT][a-zA-Z]|[bBhHsScCdioxXeEfgGaA])"
)
_MARKUP_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")

_SIMPLE_ESCAPES = {
    "'": "'",
    '"': '"',
    "n": "\n",
    "t": "\t",
    "@": "@",
    "?": "?",
    "\\": "\\",
}
_INTEGER_CONVERSIONS = frozenset({"d", "i", "o", "x", "X"})
_DECIMAL_CONVERSIONS = frozenset({"f", "e", "E", "g", "G", "a", "A"})


def _clean_android_string(raw_text: str) -> str:
    """Limpia un recurso string de Android"""
    if not raw_text:
        return ""

    s = raw_text.strip()
    out: list[str] = []
    in_quotes = False
    pending_space = False
    i = 0
    n = len(s)

    def flush_space() -> None:
        nonlocal pending_space
        if pending_space and out:
            out.append(" ")
        pending_space = False

    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            flush_space()
            nxt = s[i + 1]
            if nxt in _SIMPLE_ESCAPES:
                out.append(_SIMPLE_ESCAPES[nxt])
                i += 2
                continue
            if (
                nxt == "u"
                and i + 5 < n
                and all(c in string.hexdigits for c in s[i + 2 : i + 6])
            ):
                out.append(chr(int(s[i + 2 : i + 6], 16)))
                i += 6
                continue
            out.append(ch)
            i += 1
            continue

        if ch == '"':
            if not in_quotes:
                flush_space()
            in_quotes = not in_quotes
            i += 1
            continue

        if not in_quotes and ch.isspace():
            pending_space = True
            i += 1
            continue

        flush_space()
        out.append(ch)
        i += 1

    return _MARKUP_TAG_RE.sub("", "".join(out))


def _extract_placeholders(text: str) -> tuple[Placeholder, ...]:
    placeholders: list[Placeholder] = []
    for match in _PLACEHOLDER_RE.finditer(text):
        if match.group(0) == "%%":
            continue
        placeholders.append(
            Placeholder(
                position=match.start(),
                type=_parse_placeholder_type(match.group(2)),
            )
        )
    return tuple(placeholders)


def _parse_placeholder_type(conversion_char: str) -> PlaceholderType:
    if conversion_char in _INTEGER_CONVERSIONS:
        return PlaceholderType.INTEGER
    if conversion_char in _DECIMAL_CONVERSIONS:
        return PlaceholderType.DECIMAL
    return PlaceholderType.TEXT
# endregion