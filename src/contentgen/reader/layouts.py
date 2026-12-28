from collections.abc import Callable
from dataclasses import dataclass

from contentgen.model.project import Family
from contentgen.reader.classes import get_family, is_field_container, resolve_element_class
from contentgen.xmlio.parser import ANDROID, APP, TOOLS, QName, XmlDocument, XmlElement, get_attr


# region Layouts
CUSTOM_TEXT_ATTRS = (
    QName(ANDROID, "text"),
    QName(ANDROID, "hint"),
    QName(ANDROID, "inputType"),
    QName(ANDROID, "autofillHints"),
    QName(APP, "autofillHints"),
    QName(APP, "text"),
    QName(APP, "hint"),
    QName(APP, "inputType"),
    QName(TOOLS, "text"),
)

# tools:* no existe en estilos, así que se excluye al buscar en <style>
STYLE_CUSTOM_TEXT_ATTRS = tuple(attr for attr in CUSTOM_TEXT_ATTRS if attr.uri != TOOLS)


@dataclass(frozen=True)
class LayoutScan:
    """Resultado de recorrer un layout."""
    candidates: tuple[tuple[XmlElement, XmlElement | None, Family], ...]
    includes: tuple[str, ...]
    view_stubs: int
    text_elements_count: int
    text_elements_without_id_count: int


def scan_layout(
    doc: XmlDocument,
    style_text_checker: Callable[[XmlElement], bool] | None = None,
) -> LayoutScan:
    """Recorre el layout, registra includes/ViewStubs y recoge los nodos candidatos a campo."""
    candidates: list[tuple[XmlElement, XmlElement | None, Family]] = []
    includes: list[str] = []
    view_stubs = 0
    text_elements = 0
    without_id = 0

    def traverse(node: XmlElement, parent: XmlElement | None) -> None:
        nonlocal view_stubs, text_elements, without_id

        if node.tag == "include":
            layout_ref = get_attr(node, None, "layout")
            if layout_ref and layout_ref.strip():
                includes.append(layout_ref.strip().removeprefix("@layout/"))
            return

        if node.tag in _VIEW_STUB_TAGS:
            view_stubs += 1
            return

        effective_parent = parent if node.tag == "merge" else node

        resolved_class = resolve_element_class(node.tag, get_attr(node, None, "class"))
        family = get_family(resolved_class)

        is_text_element = (
            family is not None
            or (
                not is_field_container(resolved_class)
                and _is_custom_text_element(node, style_text_checker)
            )
        )

        if is_text_element:
            text_elements += 1
            raw_id = (get_attr(node, ANDROID, "id") or "").strip()
            if raw_id:
                candidates.append((node, parent, family or Family.UNKNOWN))
            else:
                without_id += 1

        for child in node.children:
            traverse(child, effective_parent)

    traverse(doc.root, None)

    return LayoutScan(
        candidates=tuple(candidates),
        includes=tuple(includes),
        view_stubs=view_stubs,
        text_elements_count=text_elements,
        text_elements_without_id_count=without_id,
    )
# endregion


# region Helpers
_VIEW_STUB_TAGS = frozenset({
    "ViewStub",
    "android.view.ViewStub",
    "androidx.appcompat.widget.ViewStubCompat",
})


def _is_custom_text_element(
    element: XmlElement,
    style_text_checker: Callable[[XmlElement], bool] | None = None,
) -> bool:
    """Comprueba si una vista desconocida tiene atributos de texto """
    return any(attr in element.attributes for attr in CUSTOM_TEXT_ATTRS) or (
        style_text_checker is not None and style_text_checker(element)
    )
# endregion