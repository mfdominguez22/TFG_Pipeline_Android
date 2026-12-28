from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from random import Random
from types import MappingProxyType
from typing import Any

from contentgen.model.project import ProjectModel

# Temporales hasta que existan el resto de etapas
Config = Any
RunRecordBuilder = Any
Clock = Any
TypingResult = Any
Calibration = Any
Candidate = Any
Catalog = Any

EMPTY: Mapping[Any, Any] = MappingProxyType({})


class Source(Enum):
    PSEUDO = "pseudo"
    LLM = "llm"
    LLM_RETRIEVAL = "llm_retrieval"


@dataclass(frozen=True)
class StageOutcome:
    """Resultado de ejecutar una etapa."""
    stage_name: str
    executed: bool
    duration_ms: int
    discarded: tuple[str, ...] = ()


@dataclass(frozen=True)
class Context:
    """El contexto inmutable que circula por el pipeline."""
    config: Config
    run: RunRecordBuilder
    rng: Random
    clock: Clock
    project: ProjectModel | None = None
    typing: TypingResult | None = None
    calibration: Calibration | None = None
    candidates: Mapping[Source, tuple[Candidate, ...]] = EMPTY
    selection: Mapping[Source, tuple[Candidate, ...]] = EMPTY
    catalogs: Mapping[Source, Catalog] = EMPTY
    trace: tuple[StageOutcome, ...] = ()