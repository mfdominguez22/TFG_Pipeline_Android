from dataclasses import dataclass

from contentgen.model.project import (
    Attr,
    AttrSource,
    AttrState,
    Container,
    Family,
    Field,
    FieldKey,
    Hint,
    OverwriteLevel,
    OverwriteMark,
    PreviewKind,
    PreviewText,
    Reason,
    TextOrigin,
    TextValue,
)
from contentgen.reader.classes import is_field_container, resolve_element_class
from contentgen.reader.strings import StringIndex
from contentgen.reader.styles import StyleIndex, resolve_attribute
from contentgen.xmlio.parser import ANDROID, APP, TOOLS, QName, XmlDocument, XmlElement, get_attr


# region Campos
@dataclass(frozen=True)
class ReaderEnv:
    """Datos compartidos al recorrer los layouts."""
    namespace: str
    strings: StringIndex
    styles: StyleIndex


def build_field(
    element: XmlElement,
    family: Family,
    doc: XmlDocument,
    env: ReaderEnv,
    parent_element: XmlElement | None,
) -> Field:
    """Extrae todos los metadatos de un nodo candidato y devuelve su Field."""
    resource_name = format_resource_name(get_attr(element, ANDROID, "id"), env.namespace) or ""
    key = FieldKey(layout_path=doc.path, resource_name=resource_name)
    resolved_class = resolve_element_class(element.tag, get_attr(element, None, "class"))

    container_info, hint_obj = _resolve_container_and_hint(element, family, parent_element, env)

    raw_text = get_attr(element, ANDROID, "text")
    if raw_text is None:
        raw_text = get_attr(element, APP, "text")
    text_val = _parse_text_origin(raw_text, env.strings)
    preview_text = _parse_preview_text(element)
    content_desc = _resolve_string_attr(get_attr(element, ANDROID, "contentDescription"), env.strings)

    input_type = _resolve_input_type(element, env.styles)
    autofill_raw = get_attr(element, ANDROID, "autofillHints")
    autofill_hints = tuple(x.strip() for x in autofill_raw.split(",") if x.strip()) if autofill_raw else ()

    # android:enabled solo se mira en el propio nodo, no en estilos
    is_enabled = (get_attr(element, ANDROID, "enabled") or "true").strip().lower() != "false"
    is_editable = (
        family == Family.EDITABLE
        and (not input_type.value or "none" not in input_type.value)
        and is_enabled
    )

    return Field(
        key=key,
        position=element.position,
        element_class=resolved_class,
        family=family,
        text=text_val,
        preview_text=preview_text,
        hint=hint_obj,
        content_description=content_desc,
        input_type=input_type,
        autofill_hints=autofill_hints,
        important_for_autofill=get_attr(element, ANDROID, "importantForAutofill"),
        max_length=_resolve_max_length(element, env.styles),
        max_lines=_resolve_max_lines(element, env.styles),
        ellipsize=_resolve_ellipsize(element, env.styles),
        all_caps=_resolve_all_caps(element, env.styles),
        labels=(),
        editable=is_editable,
        container=container_info,
        visibility=get_attr(element, ANDROID, "visibility"),
        overwrite=_initial_overwrite_mark(text_val, preview_text),
    )


def format_resource_name(raw_id: str | None, namespace: str) -> str | None:
    """Normaliza un android:id respetando los IDs del framework (@android:id/...)."""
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


# region Helpers
def _resolve_container_and_hint(
    element: XmlElement,
    family: Family,
    parent_element: XmlElement | None,
    env: ReaderEnv,
) -> tuple[Container | None, Hint | None]:
    container_info: Container | None = None
    hint_raw = get_attr(element, ANDROID, "hint") or get_attr(element, APP, "hint")
    hint_from_container = False

    if parent_element is not None:
        parent_res_name = format_resource_name(get_attr(parent_element, ANDROID, "id"), env.namespace)
        parent_resolved_class = resolve_element_class(
            parent_element.tag,
            get_attr(parent_element, None, "class"),
        )
        container_info = Container(element_class=parent_resolved_class, resource_name=parent_res_name)

        # Si el padre es un TextInputLayout, el campo hereda su hint si no tiene uno propio
        if family == Family.EDITABLE and is_field_container(parent_resolved_class):
            parent_hint = get_attr(parent_element, ANDROID, "hint") or get_attr(parent_element, APP, "hint")
            if parent_hint and not hint_raw:
                hint_raw = parent_hint
                hint_from_container = True

    resolved_hint = _resolve_string_attr(hint_raw, env.strings)
    hint_obj = Hint(value=resolved_hint, from_container=hint_from_container) if resolved_hint is not None else None
    return container_info, hint_obj


def _resolve_string_attr(raw_value: str | None, strings: StringIndex) -> str | None:
    """Resuelve @string/ si existe en el índice; si no, devuelve el valor tal cual."""
    if raw_value is None:
        return None
    cleaned = raw_value.strip()
    if not cleaned:
        return None
    if cleaned.startswith("@string/"):
        key = cleaned.removeprefix("@string/")
        if key in strings:
            return strings[key].value
    return cleaned


def _parse_text_origin(raw_value: str | None, strings: StringIndex) -> TextValue:
    """Determina de dónde sale android:text"""
    if raw_value is None:
        return TextValue(origin=TextOrigin.ABSENT, key=None, value=None)

    raw_value = raw_value.strip()

    if raw_value.startswith(("@{", "@={")):
        return TextValue(origin=TextOrigin.DATA_BINDING, key=None, value=None)

    if raw_value.startswith("@android:string/"):
        return TextValue(origin=TextOrigin.FRAMEWORK_RESOURCE, key=None, value=None)

    if raw_value.startswith("@string/"):
        key = raw_value.removeprefix("@string/")
        resolved_value = strings[key].value if key in strings else None
        return TextValue(origin=TextOrigin.STRING_RESOURCE, key=key, value=resolved_value)

    return TextValue(origin=TextOrigin.LITERAL, key=None, value=raw_value)


def _parse_preview_text(element: XmlElement) -> PreviewText | None:
    """Unifica tools:text y @tools:sample/*."""
    tools_text = get_attr(element, TOOLS, "text")
    if not tools_text:
        return None

    stripped = tools_text.strip()
    if not stripped:
        return None

    if stripped.startswith("@tools:sample/"):
        return PreviewText(
            kind=PreviewKind.SAMPLE,
            value=stripped.removeprefix("@tools:sample/"),
        )
    return PreviewText(kind=PreviewKind.TEXT, value=tools_text)


def _initial_overwrite_mark(text_val: TextValue, preview_text: PreviewText | None) -> OverwriteMark:
    """Marca inicial de sobrescritura solo con lo que se ve en el layout."""
    reasons: list[Reason] = []
    level = OverwriteLevel.NOT_ANALYZED
    if text_val.origin == TextOrigin.DATA_BINDING:
        level = OverwriteLevel.CERTAIN
        reasons.append(Reason.DATA_BINDING)
    if preview_text:
        if level != OverwriteLevel.CERTAIN:
            level = OverwriteLevel.PROBABLE
        reasons.append(Reason.PREVIEW_TEXT)
    return OverwriteMark(level=level, reasons=tuple(reasons))
# endregion


# region Atributos
def _resolve_input_type(element: XmlElement, styles: StyleIndex) -> Attr[tuple[str, ...]]:
    raw_attr = resolve_attribute(element, QName(ANDROID, "inputType"), styles)
    if raw_attr.state == AttrState.ABSENT:
        app_input_type = get_attr(element, APP, "inputType")
        if app_input_type is not None:
            raw_attr = Attr(
                state=AttrState.PRESENT,
                value=app_input_type.strip(),
                source=AttrSource.ELEMENT,
            )

    if raw_attr.state != AttrState.PRESENT or raw_attr.value is None:
        return Attr(state=raw_attr.state)

    parts = tuple(x.strip() for x in raw_attr.value.split("|") if x.strip())
    if parts and not any(p.startswith(("@", "?")) for p in parts):
        return Attr(state=AttrState.PRESENT, value=parts, source=raw_attr.source)
    return Attr(state=AttrState.UNRESOLVED)


def _resolve_max_length(element: XmlElement, styles: StyleIndex) -> Attr[int]:
    raw_attr = resolve_attribute(element, QName(ANDROID, "maxLength"), styles)
    if raw_attr.state != AttrState.PRESENT or raw_attr.value is None:
        return Attr(state=raw_attr.state)

    ml_str = raw_attr.value.strip()
    if ml_str.isdigit():
        return Attr(state=AttrState.PRESENT, value=int(ml_str), source=raw_attr.source)
    return Attr(state=AttrState.UNRESOLVED)


def _resolve_max_lines(element: XmlElement, styles: StyleIndex) -> Attr[int]:
    """Combina maxLines, lines y singleLine quedándose con el límite más restrictivo."""
    candidates = (
        (resolve_attribute(element, QName(ANDROID, "maxLines"), styles), False),
        (resolve_attribute(element, QName(ANDROID, "lines"), styles), False),
        (resolve_attribute(element, QName(ANDROID, "singleLine"), styles), True),
    )

    declared_values: list[tuple[int, AttrSource | None]] = []
    has_unresolved = False

    for attr, is_single in candidates:
        if attr.state == AttrState.PRESENT and attr.value is not None:
            val_str = attr.value.strip()
            if is_single:
                lower_val = val_str.lower()
                if lower_val == "true":
                    declared_values.append((1, attr.source))
                elif lower_val != "false":
                    has_unresolved = True
            else:
                try:
                    declared_values.append((int(val_str), attr.source))
                except ValueError:
                    has_unresolved = True
        elif attr.state == AttrState.UNRESOLVED:
            has_unresolved = True

    if declared_values:
        min_val, min_source = min(
            declared_values,
            key=lambda x: (x[0], 0 if x[1] == AttrSource.ELEMENT else 1),
        )
        return Attr(state=AttrState.PRESENT, value=min_val, source=min_source)

    if has_unresolved:
        return Attr(state=AttrState.UNRESOLVED)

    return Attr(state=AttrState.ABSENT)


def _resolve_ellipsize(element: XmlElement, styles: StyleIndex) -> Attr[str]:
    raw_attr = resolve_attribute(element, QName(ANDROID, "ellipsize"), styles)
    if raw_attr.state != AttrState.PRESENT or raw_attr.value is None:
        return Attr(state=raw_attr.state)

    el_str = raw_attr.value.strip()
    if el_str and not el_str.startswith(("@", "?")):
        return Attr(state=AttrState.PRESENT, value=el_str, source=raw_attr.source)
    return Attr(state=AttrState.UNRESOLVED)


def _resolve_all_caps(element: XmlElement, styles: StyleIndex) -> Attr[bool]:
    raw_attr = resolve_attribute(
        element,
        QName(ANDROID, "textAllCaps"),
        styles,
        is_text_all_caps=True,
    )
    if raw_attr.state != AttrState.PRESENT or raw_attr.value is None:
        return Attr(state=raw_attr.state)

    ac_str = raw_attr.value.strip().lower()
    if ac_str == "true":
        return Attr(state=AttrState.PRESENT, value=True, source=raw_attr.source)
    if ac_str == "false":
        return Attr(state=AttrState.PRESENT, value=False, source=raw_attr.source)
    return Attr(state=AttrState.UNRESOLVED)
# endregion