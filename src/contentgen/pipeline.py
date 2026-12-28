import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Protocol, cast, runtime_checkable

from contentgen.context import Context, StageOutcome
from contentgen.reader.stage import validate_reader_postconditions


class Stage(Protocol):
    name: str

    def run(self, ctx: Context) -> Context:
        ...


@runtime_checkable
class OptionalStage(Stage, Protocol):
    def noop(self, ctx: Context) -> Context:
        ...


def execute(ctx: Context, stages: Sequence[Stage]) -> Context:
    """Ejecuta las etapas, comprueba postcondiciones y va anotando la traza."""
    current = ctx
    for stage in stages:
        start_ms = _now_ms(current)
        if isinstance(stage, OptionalStage) and not _is_stage_enabled(stage.name, current):
            next_ctx = stage.noop(current)
            executed = False
        else:
            next_ctx = stage.run(current)
            executed = True

        _check_postconditions(stage.name, next_ctx)
        elapsed_ms = max(0, _now_ms(next_ctx) - start_ms)
        outcome = StageOutcome(
            stage_name=stage.name,
            executed=executed,
            duration_ms=elapsed_ms,
        )
        current = replace(next_ctx, trace=next_ctx.trace + (outcome,))

    return current


def _now_ms(ctx: Context) -> int:
    clock = ctx.clock
    if clock is not None:
        now_ms = getattr(clock, "now_ms", None)
        if callable(now_ms):
            return int(cast(int | float, now_ms()))
        if callable(clock):
            return int(cast(int | float, clock()))
    return time.perf_counter_ns() // 1_000_000


def _is_stage_enabled(stage_name: str, ctx: Context) -> bool:
    config = ctx.config
    stages_cfg = (
        config.get("stages")
        if isinstance(config, Mapping)
        else getattr(config, "stages", None)
    )
    if isinstance(stages_cfg, Mapping):
        return bool(stages_cfg.get(stage_name, True))
    if stages_cfg is not None:
        return bool(getattr(stages_cfg, stage_name, True))
    return True


def _check_postconditions(stage_name: str, ctx: Context) -> None:
    if stage_name == "reader":
        validate_reader_postconditions(ctx.project)