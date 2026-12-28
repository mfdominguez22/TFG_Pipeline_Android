from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from contentgen.model.project import Attr, AttrSource, AttrState
from contentgen.xmlio.parser import ANDROID, APP, QName, XmlDocument, XmlElement, get_attr


# region Estilos
@dataclass(frozen=True)
class StyleInfo:
    name: str
    parent: str | None
    items: Mapping[QName, str]
    has_text_appearance: bool


StyleIndex = Mapping[str, StyleInfo]


def read_styles(docs: Iterable[XmlDocument]) -> StyleIndex:
    """Indexa todos los <style> definidos en los ficheros de values."""
    index: dict[str, StyleInfo] = {}

    for doc in docs:
        if doc.root.tag != "resources":
            continue

        for child in doc.root.children:
            if child.tag != "style":
                continue

            name = get_attr(child, None, "name")
            if not name:
                continue

            parent = get_attr(child, None, "parent")
            if parent is not None:
                parent = parent.strip()

            items: dict[QName, str] = {}
            has_ta = False
            for item in child.children:
                if item.tag != "item":
                    continue
                item_name = get_attr(item, None, "name")
                if not item_name:
                    continue
                qname = _parse_item_name(item_name)
                items[qname] = item.text.strip()
                if qname == _TEXT_APPEARANCE_QNAME:
                    has_ta = True

            index[name] = StyleInfo(name, parent, MappingProxyType(items), has_ta)

    return MappingProxyType(index)


def resolve_attribute(
    element: XmlElement,
    attr_qname: QName,
    style_index: StyleIndex,
    is_text_all_caps: bool = False,
) -> Attr[str]:
    """Busca un atributo en el nodo y, si no está, recorre su cadena de estilos."""
    # El atributo directo en el nodo siempre manda
    if attr_qname in element.attributes:
        return Attr(
            state=AttrState.PRESENT,
            value=element.attributes[attr_qname].strip(),
            source=AttrSource.ELEMENT,
        )

    saw_text_appearance = _TEXT_APPEARANCE_QNAME in element.attributes

    style_attr = get_attr(element, None, "style")
    if not style_attr:
        if is_text_all_caps and saw_text_appearance:
            return Attr(state=AttrState.UNRESOLVED)
        return Attr(state=AttrState.ABSENT)

    style_attr = style_attr.strip()
    if _is_external_style_ref(style_attr):
        return Attr(state=AttrState.UNRESOLVED)

    current_style_name: str | None = style_attr.removeprefix("@style/")
    visited: set[str] = set()

    while current_style_name is not None:
        if current_style_name in visited:
            return Attr(state=AttrState.UNRESOLVED)
        visited.add(current_style_name)

        style_info = style_index.get(current_style_name)
        if style_info is None:
            return Attr(state=AttrState.UNRESOLVED)

        if attr_qname in style_info.items:
            return Attr(
                state=AttrState.PRESENT,
                value=style_info.items[attr_qname],
                source=AttrSource.STYLE,
            )

        if style_info.has_text_appearance:
            saw_text_appearance = True

        if style_info.parent is not None:
            if style_info.parent == "":
                # parent="" corta explícitamente la herencia
                break
            if _is_external_style_ref(style_info.parent):
                return Attr(state=AttrState.UNRESOLVED)
            current_style_name = style_info.parent.removeprefix("@style/")
        else:
            # Sin parent explícito, Android hereda por prefijo de puntos
            last_dot = current_style_name.rfind(".")
            current_style_name = current_style_name[:last_dot] if last_dot != -1 else None

    if is_text_all_caps and saw_text_appearance:
        return Attr(state=AttrState.UNRESOLVED)

    return Attr(state=AttrState.ABSENT)
# endregion


# region Helpers
_TEXT_APPEARANCE_QNAME = QName(ANDROID, "textAppearance")


def _parse_item_name(name_str: str) -> QName:
    """Pasa el nombre de un <item> a QName."""
    if name_str.startswith("android:"):
        return QName(ANDROID, name_str.removeprefix("android:"))
    if name_str.startswith("app:"):
        return QName(APP, name_str.removeprefix("app:"))
    return QName(None, name_str)


def _is_external_style_ref(ref: str) -> bool:
    """True si el estilo apunta al tema (?...) o al framework (@android:style/...)."""
    return ref.startswith(("?", "@android:style/"))
# endregion