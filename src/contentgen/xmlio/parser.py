from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

# URIs
ANDROID = "http://schemas.android.com/apk/res/android"
APP = "http://schemas.android.com/apk/res-auto"
TOOLS = "http://schemas.android.com/tools"


# region Tipos
@dataclass(frozen=True)
class QName:
    uri: str | None
    local: str


@dataclass(frozen=True)
class XmlElement:
    tag: str
    attributes: Mapping[QName, str]
    children: tuple[XmlElement, ...]
    position: tuple[int, ...]
    text: str


@dataclass(frozen=True)
class XmlDocument:
    path: str
    root: XmlElement


class XmlParseError(Exception):
    pass
# endregion


# region Parser
def parse(path: Path) -> XmlDocument:
    """Parsea un XML a XmlDocument o lanza XmlParseError si no es válido"""
    try:
        tree = ET.parse(path)
    except ET.ParseError as e:
        raise XmlParseError(str(e)) from e

    root_node = tree.getroot()
    if root_node is None:
        raise XmlParseError(f"Documento XML vacío: {path}")

    return XmlDocument(path=str(path), root=_build_element(root_node, ()))


def get_attr(element: XmlElement, uri: str | None, local: str) -> str | None:
    """Atajo para leer un atributo por URI y nombre local."""
    return element.attributes.get(QName(uri, local))
# endregion


# region Helpers
def _build_element(node: ET.Element, current_position: tuple[int, ...]) -> XmlElement:
    attributes = MappingProxyType({_parse_qname(k): v for k, v in node.attrib.items()})
    children = tuple(
        _build_element(child, current_position + (index,))
        for index, child in enumerate(node)
    )
    return XmlElement(
        tag=_parse_qname(node.tag).local,
        attributes=attributes,
        children=children,
        position=current_position,
        text="".join(node.itertext()),
    )


def _parse_qname(raw_name: str) -> QName:
    """Separa '{uri}local' de ElementTree en un QName."""
    if raw_name.startswith("{"):
        uri, _, local = raw_name[1:].partition("}")
        return QName(uri=uri, local=local)
    return QName(uri=None, local=raw_name)
# endregion