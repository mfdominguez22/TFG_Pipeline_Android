from __future__ import annotations
import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from enum import Enum
from pathlib import Path
from typing import Any, Generic, TypeVar

T = TypeVar("T")

SUPPORTED_SCHEMA_VERSION = "1.0"

# region Modelo

@dataclass(frozen=True)
class ProjectModel:
    schema_version: str
    reader_version: str
    namespace: str
    code_analysis: str
    layouts: tuple[LayoutInfo, ...]
    fields: tuple[Field, ...]
    strings: tuple[StringEntry, ...]
    counts: Counts
    _key_index: dict[FieldKey, tuple[Field, ...]] = dataclass_field(
        init=False, repr=False, compare=False, default_factory=dict
    )

    def __post_init__(self) -> None:
        # Índice por clave para búsquedas rápidas; no se guarda en el JSON
        index: dict[FieldKey, list[Field]] = {}
        for f in self.fields:
            index.setdefault(f.key, []).append(f)
        object.__setattr__(self, "_key_index", {k: tuple(v) for k, v in index.items()})

    def summarize(self) -> Summary:
        """Agrupa los recuentos a partir de los campos."""
        family_counts: Counter[str] = Counter()
        origin_counts: Counter[str] = Counter()
        overwrite_counts: Counter[str] = Counter()
        unresolved_fields = 0

        for f in self.fields:
            family_counts[f.family.value] += 1
            origin_counts[f.text.origin.value] += 1
            overwrite_counts[f.overwrite.level.value] += 1

            style_attrs = (
                f.input_type,
                f.max_length,
                f.max_lines,
                f.ellipsize,
                f.all_caps,
            )
            if any(attr.state == AttrState.UNRESOLVED for attr in style_attrs):
                unresolved_fields += 1

        return Summary(
            total_fields=len(self.fields),
            fields_by_family=dict(family_counts),
            fields_by_origin=dict(origin_counts),
            fields_by_overwrite=dict(overwrite_counts),
            fields_with_unresolved_attrs=unresolved_fields,
            text_elements=self.counts.text_elements,
            text_elements_without_id=self.counts.text_elements_without_id,
            unknown_class_fields=family_counts.get(Family.UNKNOWN.value, 0),
            code_analysis=self.code_analysis,
            attributes_resolved_from_styles=self.counts.attributes_resolved_from_styles,
            alternative_layouts_not_analyzed=self.counts.alternative_layouts_not_analyzed,
            malformed_files=self.counts.malformed_files,
        )

    def fields_by_key(self, key: FieldKey) -> tuple[Field, ...]:
        """Devuelve todos los campos que comparten la misma clave."""
        return self._key_index.get(key, ())
    
@dataclass(frozen=True)
class Summary:
    """Resumen de recuentos del modelo."""
    total_fields: int
    fields_by_family: dict[str, int]
    fields_by_origin: dict[str, int]
    fields_by_overwrite: dict[str, int]
    fields_with_unresolved_attrs: int
    text_elements: int = 0
    text_elements_without_id: int = 0
    unknown_class_fields: int = 0
    code_analysis: str = "none"
    attributes_resolved_from_styles: int = 0
    alternative_layouts_not_analyzed: int = 0
    malformed_files: tuple[str, ...] = ()


@dataclass(frozen=True)
class Counts:
    text_elements: int
    text_elements_without_id: int
    attributes_resolved_from_styles: int
    alternative_layouts_not_analyzed: int
    malformed_files: tuple[str, ...]


@dataclass(frozen=True)
class LayoutInfo:
    path: str
    includes: tuple[str, ...]
    view_stubs: int
    
    
@dataclass(frozen=True)
class StringEntry:
    key: str
    value: str
    translatable: bool
    placeholders: tuple[Placeholder, ...]
    
@dataclass(frozen=True)
class Placeholder:
    position: int
    type: PlaceholderType

# endregion

# region Fields

@dataclass(frozen=True)
class Field:
    key: FieldKey
    position: tuple[int, ...]
    element_class: str
    family: Family
    text: TextValue
    preview_text: PreviewText | None
    hint: Hint | None
    content_description: str | None
    input_type: Attr[tuple[str, ...]]
    autofill_hints: tuple[str, ...]
    important_for_autofill: str | None
    max_length: Attr[int]
    max_lines: Attr[int]
    ellipsize: Attr[str]
    all_caps: Attr[bool]
    labels: tuple[LabelRef, ...]
    editable: bool
    container: Container | None
    visibility: str | None
    overwrite: OverwriteMark
    
@dataclass(frozen=True)
class FieldKey:
    layout_path: str
    resource_name: str
    
@dataclass(frozen=True)
class Attr(Generic[T]):
    state: AttrState
    value: T | None = None
    source: AttrSource | None = None

@dataclass(frozen=True)
class TextValue:
    origin: TextOrigin
    key: str | None
    value: str | None

@dataclass(frozen=True)
class PreviewText:
    kind: PreviewKind
    value: str


@dataclass(frozen=True)
class Hint:
    value: str
    from_container: bool
    
@dataclass(frozen=True)
class LabelRef:
    kind: LabelKind
    resource_name: str | None
    text: str | None


@dataclass(frozen=True)
class Container:
    element_class: str
    resource_name: str | None


@dataclass(frozen=True)
class OverwriteMark:
    level: OverwriteLevel
    reasons: tuple[Reason, ...]

# endregion

# region Enums

class Family(Enum):
    READ_ONLY = "READ_ONLY"
    EDITABLE = "EDITABLE"
    CONTROL = "CONTROL"
    UNKNOWN = "UNKNOWN"


class AttrState(Enum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    UNRESOLVED = "UNRESOLVED"


class AttrSource(Enum):
    ELEMENT = "ELEMENT"
    STYLE = "STYLE"


class TextOrigin(Enum):
    LITERAL = "LITERAL"
    STRING_RESOURCE = "STRING_RESOURCE"
    FRAMEWORK_RESOURCE = "FRAMEWORK_RESOURCE"
    DATA_BINDING = "DATA_BINDING"
    ABSENT = "ABSENT"


class PreviewKind(Enum):
    TEXT = "TEXT"
    SAMPLE = "SAMPLE"


class LabelKind(Enum):
    DECLARED = "DECLARED"
    CONSTRAINT = "CONSTRAINT"
    ADJACENT = "ADJACENT"


class OverwriteLevel(Enum):
    CERTAIN = "CERTAIN"
    PROBABLE = "PROBABLE"
    NOT_DETECTED = "NOT_DETECTED"
    NOT_ANALYZED = "NOT_ANALYZED"


class Reason(Enum):
    DATA_BINDING = "DATA_BINDING"
    PREVIEW_TEXT = "PREVIEW_TEXT"
    CODE_ASSIGNMENT = "CODE_ASSIGNMENT"


class PlaceholderType(Enum):
    INTEGER = "INTEGER"
    DECIMAL = "DECIMAL"
    TEXT = "TEXT"

# endregion

# region Serialización

def to_dict(model: ProjectModel) -> dict[str, Any]:
    """Convierte el modelo a diccionario para guardar como JSON."""
    return {
        "schemaVersion": model.schema_version,
        "readerVersion": model.reader_version,
        "namespace": model.namespace,
        "codeAnalysis": model.code_analysis,
        "layouts": [
            {
                "path": layout.path,
                "includes": list(layout.includes),
                "viewStubs": layout.view_stubs,
            }
            for layout in model.layouts
        ],
        "fields": [_field_to_dict(f) for f in model.fields],
        "strings": [
            {
                "key": s.key,
                "value": s.value,
                "translatable": s.translatable,
                "placeholders": [
                    {"position": ph.position, "type": ph.type.value}
                    for ph in s.placeholders
                ],
            }
            for s in model.strings
        ],
        "counts": {
            "textElements": model.counts.text_elements,
            "textElementsWithoutId": model.counts.text_elements_without_id,
            "attributesResolvedFromStyles": model.counts.attributes_resolved_from_styles,
            "alternativeLayoutsNotAnalyzed": model.counts.alternative_layouts_not_analyzed,
            "malformedFiles": list(model.counts.malformed_files),
        },
    }


def from_dict(data: Mapping[str, Any]) -> ProjectModel:
    """Reconstruye el modelo desde un diccionario JSON comprobando schemaVersion."""
    schema_version = data.get("schemaVersion")
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise ValueError(
            f"schemaVersion no soportado: {schema_version!r} "
            f"(se esperaba {SUPPORTED_SCHEMA_VERSION!r})"
        )

    layouts = tuple(
        LayoutInfo(
            path=item["path"],
            includes=tuple(item["includes"]),
            view_stubs=item["viewStubs"],
        )
        for item in data["layouts"]
    )

    fields = tuple(_field_from_dict(item) for item in data["fields"])

    strings = tuple(
        StringEntry(
            key=item["key"],
            value=item["value"],
            translatable=item["translatable"],
            placeholders=tuple(
                Placeholder(
                    position=ph["position"],
                    type=PlaceholderType(ph["type"]),
                )
                for ph in item["placeholders"]
            ),
        )
        for item in data["strings"]
    )

    counts_data = data["counts"]
    counts = Counts(
        text_elements=counts_data["textElements"],
        text_elements_without_id=counts_data["textElementsWithoutId"],
        attributes_resolved_from_styles=counts_data["attributesResolvedFromStyles"],
        alternative_layouts_not_analyzed=counts_data["alternativeLayoutsNotAnalyzed"],
        malformed_files=tuple(counts_data["malformedFiles"]),
    )

    return ProjectModel(
        schema_version=schema_version,
        reader_version=data["readerVersion"],
        namespace=data["namespace"],
        code_analysis=data["codeAnalysis"],
        layouts=layouts,
        fields=fields,
        strings=strings,
        counts=counts,
    )


def save_project_model(model: ProjectModel, path: Path) -> None:
    """Guarda el modelo en disco en formato JSON"""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(to_dict(model), indent=2, ensure_ascii=False)
    path.write_text(payload + "\n", encoding="utf-8")


def load_project_model(path: Path) -> ProjectModel:
    """Carga un modelo desde disco"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return from_dict(data)

# endregion

# region Helpers

def _field_to_dict(f: Field) -> dict[str, Any]:
    return {
        "key": {
            "layoutPath": f.key.layout_path,
            "resourceName": f.key.resource_name,
        },
        "position": list(f.position),
        "elementClass": f.element_class,
        "family": f.family.value,
        "text": {
            "origin": f.text.origin.value,
            "key": f.text.key,
            "value": f.text.value,
        },
        "previewText": (
            {"kind": f.preview_text.kind.value, "value": f.preview_text.value}
            if f.preview_text is not None
            else None
        ),
        "hint": (
            {"value": f.hint.value, "fromContainer": f.hint.from_container}
            if f.hint is not None
            else None
        ),
        "contentDescription": f.content_description,
        "inputType": _attr_to_dict(f.input_type),
        "autofillHints": list(f.autofill_hints),
        "importantForAutofill": f.important_for_autofill,
        "maxLength": _attr_to_dict(f.max_length),
        "maxLines": _attr_to_dict(f.max_lines),
        "ellipsize": _attr_to_dict(f.ellipsize),
        "allCaps": _attr_to_dict(f.all_caps),
        "labels": [
            {
                "kind": lbl.kind.value,
                "resourceName": lbl.resource_name,
                "text": lbl.text,
            }
            for lbl in f.labels
        ],
        "editable": f.editable,
        "container": (
            {
                "elementClass": f.container.element_class,
                "resourceName": f.container.resource_name,
            }
            if f.container is not None
            else None
        ),
        "visibility": f.visibility,
        "overwrite": {
            "level": f.overwrite.level.value,
            "reasons": [r.value for r in f.overwrite.reasons],
        },
    }


def _field_from_dict(item: Mapping[str, Any]) -> Field:
    return Field(
        key=FieldKey(
            layout_path=item["key"]["layoutPath"],
            resource_name=item["key"]["resourceName"],
        ),
        position=tuple(item["position"]),
        element_class=item["elementClass"],
        family=Family(item["family"]),
        text=TextValue(
            origin=TextOrigin(item["text"]["origin"]),
            key=item["text"]["key"],
            value=item["text"]["value"],
        ),
        preview_text=(
            PreviewText(
                kind=PreviewKind(item["previewText"]["kind"]),
                value=item["previewText"]["value"],
            )
            if item["previewText"] is not None
            else None
        ),
        hint=(
            Hint(
                value=item["hint"]["value"],
                from_container=item["hint"]["fromContainer"],
            )
            if item["hint"] is not None
            else None
        ),
        content_description=item["contentDescription"],
        input_type=_attr_from_dict(item["inputType"], as_tuple=True),
        autofill_hints=tuple(item["autofillHints"]),
        important_for_autofill=item["importantForAutofill"],
        max_length=_attr_from_dict(item["maxLength"]),
        max_lines=_attr_from_dict(item["maxLines"]),
        ellipsize=_attr_from_dict(item["ellipsize"]),
        all_caps=_attr_from_dict(item["allCaps"]),
        labels=tuple(
            LabelRef(
                kind=LabelKind(lbl["kind"]),
                resource_name=lbl["resourceName"],
                text=lbl["text"],
            )
            for lbl in item["labels"]
        ),
        editable=item["editable"],
        container=(
            Container(
                element_class=item["container"]["elementClass"],
                resource_name=item["container"]["resourceName"],
            )
            if item["container"] is not None
            else None
        ),
        visibility=item["visibility"],
        overwrite=OverwriteMark(
            level=OverwriteLevel(item["overwrite"]["level"]),
            reasons=tuple(Reason(r) for r in item["overwrite"]["reasons"]),
        ),
    )


def _attr_to_dict(attr: Attr[Any]) -> dict[str, Any]:
    if attr.state == AttrState.PRESENT:
        value = list(attr.value) if isinstance(attr.value, tuple) else attr.value
        source = attr.source.value if attr.source is not None else None
        return {"state": attr.state.value, "value": value, "source": source}
    return {"state": attr.state.value, "value": None, "source": None}


def _attr_from_dict(data: Mapping[str, Any], *, as_tuple: bool = False) -> Attr[Any]:
    state = AttrState(data["state"])
    if state != AttrState.PRESENT:
        return Attr(state=state, value=None, source=None)
    raw_val = data["value"]
    value = tuple(raw_val) if as_tuple and raw_val is not None else raw_val
    source = AttrSource(data["source"]) if data["source"] is not None else None
    return Attr(state=state, value=value, source=source)

# endregion