from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from contentgen.context import Context
from contentgen.model.project import (
    SUPPORTED_SCHEMA_VERSION,
    AttrSource,
    AttrState,
    Counts,
    Field,
    LayoutInfo,
    ProjectModel,
    save_project_model,
)
from contentgen.reader.code_analysis import ANALYZERS
from contentgen.reader.fields import ReaderEnv, build_field
from contentgen.reader.labels import attach_labels
from contentgen.reader.layouts import STYLE_CUSTOM_TEXT_ATTRS, scan_layout
from contentgen.reader.overwrite import mark_overwrite
from contentgen.reader.project import locate
from contentgen.reader.strings import read_strings
from contentgen.reader.styles import StyleIndex, read_styles, resolve_attribute
from contentgen.xmlio.parser import QName, XmlDocument, XmlElement, XmlParseError, parse

READER_VERSION = "1.1"


# region Lector
class Reader:
    """Etapa del Lector para ejecutarla dentro del pipeline."""
    name: str = "reader"

    def run(self, ctx: Context) -> Context:
        project_root, module, code_analysis, output_path = _extract_reader_params(ctx)
        model = run_reader_stage(
            project_root=project_root,
            code_analysis_config=code_analysis,
            module=module,
        )
        if output_path is not None:
            save_project_model(model, output_path)
        return replace(ctx, project=model)


def run_reader_stage(
    project_root: Path,
    layout_paths: Iterable[Path] | None = None,
    values_paths: Iterable[Path] | None = None,
    code_analysis_config: str = "none",
    module: str | None = None,
) -> ProjectModel:
    """Lanza la lectura completa del proyecto y devuelve el ProjectModel."""
    if code_analysis_config not in ANALYZERS:
        raise ValueError(
            f"El analizador de codigo {code_analysis_config!r} no esta implementado "
            f"(disponibles: {', '.join(sorted(ANALYZERS))})"
        )

    project_info = locate(project_root, module)
    namespace = project_info.namespace
    effective_layout_paths = (
        project_info.layout_paths if layout_paths is None else layout_paths
    )
    effective_values_paths = (
        project_info.values_paths if values_paths is None else values_paths
    )
    malformed_files: list[str] = []

    value_docs: list[XmlDocument] = []
    for path in effective_values_paths:
        try:
            value_docs.append(parse(path))
        except XmlParseError:
            malformed_files.append(_to_relative_posix(path, project_root))

    string_index = read_strings(value_docs)
    style_index = read_styles(value_docs)
    env = ReaderEnv(namespace=namespace, strings=string_index, styles=style_index)
    style_text_checker = _make_style_text_checker(style_index)

    all_fields: list[Field] = []
    layout_infos: list[LayoutInfo] = []
    text_elements = 0
    without_id = 0
    attrs_resolved = 0

    for path in effective_layout_paths:
        rel_path = _to_relative_posix(path, project_root)
        try:
            raw_doc = parse(path)
            doc = replace(raw_doc, path=rel_path)
            scan_result = scan_layout(doc, style_text_checker=style_text_checker)

            layout_infos.append(
                LayoutInfo(
                    path=rel_path,
                    includes=scan_result.includes,
                    view_stubs=scan_result.view_stubs,
                )
            )

            text_elements += scan_result.text_elements_count
            without_id += scan_result.text_elements_without_id_count

            raw_fields: list[Field] = []
            for node, parent, family in scan_result.candidates:
                field = build_field(node, family=family, doc=doc, env=env, parent_element=parent)
                attrs_resolved += _count_style_resolved_attrs(field)
                raw_fields.append(field)

            layout_fields = attach_labels(tuple(raw_fields), doc, env)
            all_fields.extend(layout_fields)

        except XmlParseError:
            malformed_files.append(rel_path)

    analyzer = ANALYZERS[code_analysis_config]
    evidence = analyzer.analyze(project_info, tuple(all_fields))
    final_fields = mark_overwrite(tuple(all_fields), evidence)

    model_counts = Counts(
        text_elements=text_elements,
        text_elements_without_id=without_id,
        attributes_resolved_from_styles=attrs_resolved,
        alternative_layouts_not_analyzed=project_info.alternative_layouts_not_analyzed,
        malformed_files=tuple(malformed_files),
    )

    model = ProjectModel(
        schema_version=SUPPORTED_SCHEMA_VERSION,
        reader_version=READER_VERSION,
        namespace=namespace,
        code_analysis=code_analysis_config,
        layouts=tuple(layout_infos),
        fields=final_fields,
        strings=tuple(string_index.values()),
        counts=model_counts,
    )
    validate_reader_postconditions(model)
    return model


def validate_reader_postconditions(model: ProjectModel | None) -> None:
    """Comprueba las postcondiciones del Lector."""
    if model is None:
        raise RuntimeError(
            "Postcondicion incumplida en etapa 'reader': ctx.project es None."
        )
    if not model.layouts:
        raise RuntimeError(
            "Postcondicion incumplida (al menos un layout analizado): "
            f"layouts_analizados=0, elementos_de_texto={model.counts.text_elements}, "
            f"ficheros_mal_formados={len(model.counts.malformed_files)}."
        )
    if not model.fields:
        raise RuntimeError(
            "Postcondicion incumplida (al menos un campo registrado): "
            f"layouts_analizados={len(model.layouts)}, "
            f"elementos_de_texto={model.counts.text_elements}, "
            f"sin_id={model.counts.text_elements_without_id}."
        )
# endregion


# region Helpers
def _get_cfg_value(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _extract_reader_params(ctx: Context) -> tuple[Path, str | None, str, Path | None]:
    """Lee las opciones del Lector desde ctx.config / ctx.run"""
    cfg = ctx.config
    raw_root = _get_cfg_value(cfg, "project_root") or _get_cfg_value(cfg, "project")
    if raw_root is None:
        raise ValueError("La configuracion no indica la ruta del proyecto ('project_root').")
    project_root = Path(raw_root)

    reader_cfg = _get_cfg_value(cfg, "reader")
    module: str | None = _get_cfg_value(cfg, "module")
    if module is None and reader_cfg is not None:
        module = _get_cfg_value(reader_cfg, "module")

    code_analysis = (
        _get_cfg_value(reader_cfg, "code_analysis") if reader_cfg is not None else None
    )
    if code_analysis is None:
        code_analysis = _get_cfg_value(cfg, "code_analysis", "none")

    raw_out = _get_cfg_value(cfg, "project_model_path")
    raw_out_dir = _get_cfg_value(cfg, "out_dir")
    if raw_out is not None:
        output_path: Path | None = Path(raw_out)
    elif raw_out_dir is not None:
        output_path = Path(raw_out_dir) / "project_model.json"
    else:
        output_path = None

    if output_path is None and ctx.run is not None:
        run_dir = _get_cfg_value(ctx.run, "run_dir") or _get_cfg_value(ctx.run, "dir")
        if run_dir is not None:
            output_path = Path(run_dir) / "project_model.json"

    return project_root, module, str(code_analysis), output_path


def _to_relative_posix(path: Path, project_root: Path) -> str:
    """Ruta relativa al proyecto siempre con barras '/'."""
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _count_style_resolved_attrs(field: Field) -> int:
    """Cuenta cuántos atributos del campo salieron de un estilo."""
    style_attrs = (
        field.input_type,
        field.max_length,
        field.max_lines,
        field.ellipsize,
        field.all_caps,
    )
    return sum(
        1
        for attr in style_attrs
        if attr.state == AttrState.PRESENT and attr.source == AttrSource.STYLE
    )


def _make_style_text_checker(style_index: StyleIndex) -> Callable[[XmlElement], bool]:
    """Comprueba si un elemento desconocido hereda atributos de texto desde su estilo."""
    def _has_style_text_attr(element: XmlElement) -> bool:
        if QName(None, "style") not in element.attributes:
            return False
        # Solo interesa lo que venga del estilo; lo del propio nodo ya se mira antes
        return any(
            (r := resolve_attribute(element, attr, style_index)).state == AttrState.PRESENT
            and r.source == AttrSource.STYLE
            for attr in STYLE_CUSTOM_TEXT_ATTRS
        )

    return _has_style_text_attr
# endregion