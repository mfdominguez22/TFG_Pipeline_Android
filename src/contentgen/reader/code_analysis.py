from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from contentgen.model.project import Field


class ProjectInfoLike(Protocol):
    """Interfaz mínima de ProjectInfo para no importar reader.project"""
    @property
    def root(self) -> Path: ...
    @property
    def module(self) -> str: ...
    @property
    def namespace(self) -> str: ...
    @property
    def res_dir(self) -> Path: ...
    @property
    def source_dirs(self) -> tuple[Path, ...]: ...


@dataclass(frozen=True)
class CodeEvidence:
    """Para cada clave de campo, un booleano que indica si hay asignacion en codigo."""
    assignments: Mapping[str, bool]
    analyzed: bool = True


class CodeAnalyzer(Protocol):
    def analyze(self, project: ProjectInfoLike, fields: tuple[Field, ...]) -> CodeEvidence:
        ...


class NoCodeAnalysis:
    """Implementación nula: no inspecciona código fuente."""
    def analyze(self, project: ProjectInfoLike, fields: tuple[Field, ...]) -> CodeEvidence:
        return CodeEvidence(assignments={}, analyzed=False)


# region Analizadores
ANALYZERS: dict[str, CodeAnalyzer] = {
    "none": NoCodeAnalysis()
}

#endregion
