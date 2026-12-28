import re
from dataclasses import dataclass
from pathlib import Path

from contentgen.xmlio.parser import XmlParseError, get_attr, parse


# region Proyecto
@dataclass(frozen=True)
class ProjectInfo:
    """Información básica del módulo analizado."""
    root: Path
    module: str
    namespace: str
    res_dir: Path
    layout_paths: tuple[Path, ...]
    values_paths: tuple[Path, ...]
    alternative_layouts_not_analyzed: int = 0
    source_dirs: tuple[Path, ...] = ()


def locate(project_root: Path, module: str | None = None) -> ProjectInfo:
    """Encuentra el módulo de app, saca su namespace y lista sus layouts y values por defecto."""
    module_name, module_dir = _resolve_module(project_root, module)
    namespace = _extract_namespace(module_dir, module_name)

    main_dir = module_dir / "src" / "main"
    res_dir = main_dir / "res"
    values_dir = res_dir / "values"
    layout_dir = res_dir / "layout"

    values_paths = tuple(sorted(values_dir.glob("*.xml"))) if values_dir.exists() else ()
    layout_paths = tuple(sorted(layout_dir.glob("*.xml"))) if layout_dir.exists() else ()

    alt_layouts_count = 0
    if res_dir.exists():
        for child in sorted(res_dir.iterdir()):
            if child.is_dir() and child.name.startswith("layout-"):
                alt_layouts_count += sum(1 for _ in child.glob("*.xml"))

    source_dirs = tuple(
        d for d in (main_dir / "java", main_dir / "kotlin") if d.exists() and d.is_dir()
    )

    return ProjectInfo(
        root=project_root,
        module=module_name,
        namespace=namespace,
        res_dir=res_dir,
        layout_paths=layout_paths,
        values_paths=values_paths,
        alternative_layouts_not_analyzed=alt_layouts_count,
        source_dirs=source_dirs,
    )
# endregion


# region Helpers
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", flags=re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"//[^\n]*")
_NAMESPACE_RE = re.compile(r"""\bnamespace\s*=?\s*['"]([^'"]+)['"]""")
_APP_PLUGIN_RE = re.compile(r"""com\.android\.application\b|android\.application\b""")
_LIB_PLUGIN_RE = re.compile(r"""com\.android\.library\b|android\.library\b""")
_ANDROID_BLOCK_RE = re.compile(r"""\bandroid\s*\{""")


def _resolve_module(project_root: Path, module: str | None) -> tuple[str, Path]:
    if module is not None:
        module_dir = project_root / module
        if not module_dir.exists():
            raise RuntimeError(f"No se encuentra el directorio del modulo: {module_dir}")
        return module, module_dir

    discovered = _discover_app_modules(project_root)
    if not discovered:
        raise RuntimeError(
            f"No se encontro ningun modulo de aplicacion Android en: {project_root}"
        )
    if len(discovered) > 1:
        listed = ", ".join(discovered)
        raise RuntimeError(
            f"Se encontraron varios modulos de aplicacion ({listed}). "
            f"Indica explicitamente que modulo analizar."
        )
    module_name = discovered[0]
    return module_name, project_root / module_name


def _extract_namespace(module_dir: Path, module_name: str) -> str:
    # Primero lo busca en build.gradle
    gradle_text = _read_build_gradle(module_dir)
    if gradle_text is not None:
        match = _NAMESPACE_RE.search(gradle_text)
        if match:
            return match.group(1)

    # Si no está en Gradle, probar con package en AndroidManifest.xml
    manifest_path = module_dir / "src" / "main" / "AndroidManifest.xml"
    if manifest_path.exists():
        try:
            manifest_doc = parse(manifest_path)
            pkg = get_attr(manifest_doc.root, None, "package")
            if pkg and pkg.strip():
                return pkg.strip()
        except XmlParseError:
            pass

    raise RuntimeError(f"No se pudo extraer el namespace del modulo {module_name}")


def _discover_app_modules(project_root: Path) -> list[str]:
    """Busca módulos de app: primero por plugin com.android.application y, si no, por bloque android {} sin ser librería."""
    if not project_root.exists():
        return []

    explicit_apps: list[str] = []
    implicit_apps: list[str] = []

    for child in sorted(project_root.iterdir()):
        if not child.is_dir() or child.name.startswith(".") or child.name == "build":
            continue
        gradle_text = _read_build_gradle(child)
        if gradle_text is None or _LIB_PLUGIN_RE.search(gradle_text):
            continue
        if _APP_PLUGIN_RE.search(gradle_text):
            explicit_apps.append(child.name)
        elif _ANDROID_BLOCK_RE.search(gradle_text):
            implicit_apps.append(child.name)

    return explicit_apps or implicit_apps


def _read_build_gradle(module_dir: Path) -> str | None:
    for build_file in ("build.gradle", "build.gradle.kts"):
        build_path = module_dir / build_file
        if build_path.exists():
            return _strip_gradle_comments(build_path.read_text(encoding="utf-8"))
    return None


def _strip_gradle_comments(content: str) -> str:
    no_block = _BLOCK_COMMENT_RE.sub("", content)
    return _LINE_COMMENT_RE.sub("", no_block)
# endregion