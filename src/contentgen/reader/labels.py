from collections.abc import Mapping
from dataclasses import replace
from typing import Protocol

from contentgen.model.project import Family, Field, LabelKind, LabelRef, StringEntry
from contentgen.reader.classes import get_family, is_field_container, resolve_element_class
from contentgen.xmlio.parser import ANDROID, APP, QName, XmlDocument, XmlElement, get_attr


# region Etiquetas
class LabelEnv(Protocol):
    """Lo mínimo del entorno que necesita labels.py"""
    @property
    def namespace (self) -> str: ...
    
    @property
    def strings(self) -> Mapping[str, StringEntry]: ...


def attach_labels(fields: tuple[Field, ...], doc: XmlDocument, env: LabelEnv) -> tuple[Field, ...]:
    """Busca y añade a cada campo sus etiquetas"""
    nodes_by_res, label_for_map = _index_dom(doc.root, env.namespace)
    updated_fields: list[Field] = []

    for field in fields:
        labels: list[LabelRef] = []
        seen_positions: set[tuple[int, ...]] = {field.position}
        node = _get_element_at(doc.root, field.position)

        # Etiquetas declaradas con android:labelFor
        if field.key.resource_name:
            for label_node in label_for_map.get(field.key.resource_name, ()):
                if label_node.position in seen_positions:
                    continue
                seen_positions.add(label_node.position)
                info = _extract_label_info(label_node, env, require_read_only=False)
                if info is not None:
                    res_name, text = info
                    labels.append(
                        LabelRef(kind=LabelKind.DECLARED, resource_name=res_name, text=text)
                    )

        # Etiqueta por restricción en ConstraintLayout
        constraint_match = _find_constraint_label(node, nodes_by_res, env)
        if constraint_match is not None:
            target_node, (res_name, text) = constraint_match
            if target_node.position not in seen_positions:
                seen_positions.add(target_node.position)
                labels.append(
                    LabelRef(kind=LabelKind.CONSTRAINT, resource_name=res_name, text=text)
                )

        # Etiquetas adyacentes en el mismo contenedor
        if field.position:
            parent_node = _get_element_at(doc.root, field.position[:-1])
            my_idx = field.position[-1]
            for adj_node, (res_name, text) in _find_adjacent_labels(parent_node, my_idx, env):
                if adj_node.position in seen_positions:
                    continue
                seen_positions.add(adj_node.position)
                labels.append(
                    LabelRef(kind=LabelKind.ADJACENT, resource_name=res_name, text=text)
                )

        updated_fields.append(replace(field, labels=tuple(labels)))

    return tuple(updated_fields)
# endregion


# region Helpers
_CONSTRAINT_ATTRS = (
    QName(APP, "layout_constraintStart_toEndOf"),
    QName(APP, "layout_constraintLeft_toRightOf"),
    QName(APP, "layout_constraintTop_toBottomOf"),
)


def _find_constraint_label(
    node: XmlElement,
    nodes_by_res: Mapping[str, list[XmlElement]],
    env: LabelEnv,
) -> tuple[XmlElement, tuple[str | None, str | None]] | None:
    for attr in _CONSTRAINT_ATTRS:
        target_id_raw = node.attributes.get(attr)
        if not target_id_raw:
            continue
        target_clean = target_id_raw.strip()
        if not target_clean or target_clean == "parent":
            continue
        target_res = _format_resource_name(target_clean, env.namespace)
        if not target_res:
            continue
        for target_node in nodes_by_res.get(target_res, ()):
            # Vale cualquier vista de solo lectura aunque no tenga texto fijo en el XML
            info = _extract_label_info(
                target_node, env, require_read_only=True, require_text=False
            )
            if info is not None:
                return target_node, info
    return None


def _find_adjacent_labels(
    parent_node: XmlElement,
    my_idx: int,
    env: LabelEnv,
) -> list[tuple[XmlElement, tuple[str | None, str | None]]]:
    """Busca la etiqueta de texto más cercana antes y después entre hermanos, parando en otro campo o contenedor."""
    children = parent_node.children
    found: list[tuple[XmlElement, tuple[str | None, str | None]]] = []
    for indices in (range(my_idx - 1, -1, -1), range(my_idx + 1, len(children))):
        for idx in indices:
            sibling = children[idx]
            if _is_barrier_sibling(sibling):
                break
            info = _extract_label_info(sibling, env, require_read_only=True)
            if info is not None:
                found.append((sibling, info))
                break
    return found


def _index_dom(
    root: XmlElement,
    namespace: str,
) -> tuple[dict[str, list[XmlElement]], dict[str, list[XmlElement]]]:
    """Indexa el árbol por id normalizado y por destino de android:labelFor."""
    nodes_by_res: dict[str, list[XmlElement]] = {}
    label_for_map: dict[str, list[XmlElement]] = {}

    def walk(node: XmlElement) -> None:
        node_res = _format_resource_name(get_attr(node, ANDROID, "id"), namespace)
        if node_res:
            nodes_by_res.setdefault(node_res, []).append(node)

        target_res = _format_resource_name(get_attr(node, ANDROID, "labelFor"), namespace)
        if target_res:
            label_for_map.setdefault(target_res, []).append(node)

        for child in node.children:
            walk(child)

    walk(root)
    return nodes_by_res, label_for_map


def _extract_label_info(
    node: XmlElement,
    env: LabelEnv,
    *,
    require_read_only: bool,
    require_text: bool | None = None,
) -> tuple[str | None, str | None] | None:
    """Saca (resource_name, text) de un nodo si cumple los filtros para ser etiqueta."""
    resolved_class = resolve_element_class(node.tag, get_attr(node, None, "class"))
    family = get_family(resolved_class)

    if require_read_only and family != Family.READ_ONLY:
        return None

    text = _resolve_node_text(node, env.strings)
    if (require_read_only if require_text is None else require_text) and not text:
        return None

    res_name = _format_resource_name(get_attr(node, ANDROID, "id"), env.namespace)
    return res_name, text


def _is_barrier_sibling(node: XmlElement) -> bool:
    """True si el hermano es otro campo o TextInputLayout y para la búsqueda de adyacentes."""
    resolved_class = resolve_element_class(node.tag, get_attr(node, None, "class"))
    if is_field_container(resolved_class):
        return True
    family = get_family(resolved_class)
    return family in (Family.EDITABLE, Family.CONTROL)


def _get_element_at(root: XmlElement, pos: tuple[int, ...]) -> XmlElement:
    """Baja por el árbol siguiendo la ruta posicional."""
    current = root
    for idx in pos:
        current = current.children[idx]
    return current


def _resolve_node_text(node: XmlElement, strings: Mapping[str, StringEntry]) -> str | None:
    raw = get_attr(node, ANDROID, "text")
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.startswith(("@{", "@={", "@android:string/")):
        return None
    if cleaned.startswith("@string/"):
        key = cleaned.removeprefix("@string/")
        return strings[key].value if key in strings else None
    return cleaned


def _format_resource_name(raw_id: str | None, namespace: str) -> str | None:
    if not raw_id:
        return None
    cleaned = raw_id.strip()
    if not cleaned:
        return None
    base_name = cleaned.split("/")[-1]
    if not base_name:
        return None
    if cleaned.startswith(("@android:id/", "@+android:id/")):
        return f"android:id/{base_name}"
    return f"{namespace}:id/{base_name}"
# endregion