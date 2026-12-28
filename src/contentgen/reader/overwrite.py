from dataclasses import replace

from contentgen.model.project import Field, OverwriteLevel, Reason
from contentgen.reader.code_analysis import CodeEvidence


def mark_overwrite(fields: tuple[Field, ...], evidence: CodeEvidence) -> tuple[Field, ...]:
    """Actualiza la marca de sobrescritura de cada campo con lo que haya encontrado el analizador."""
    updated_fields: list[Field] = []

    for field in fields:
        has_code_assignment = evidence.assignments.get(field.key.resource_name, False)

        current_mark = field.overwrite
        new_level = current_mark.level
        new_reasons = current_mark.reasons

        if has_code_assignment:
            # Si el nivel no era CERTAIN, subir a PROBABLE
            if new_level != OverwriteLevel.CERTAIN:
                new_level = OverwriteLevel.PROBABLE
            if Reason.CODE_ASSIGNMENT not in new_reasons:
                new_reasons = new_reasons + (Reason.CODE_ASSIGNMENT,)
        elif evidence.analyzed and new_level == OverwriteLevel.NOT_ANALYZED:
            # Hubo análisis de código y no se encontró asignación
            new_level = OverwriteLevel.NOT_DETECTED

        if new_level == current_mark.level and new_reasons == current_mark.reasons:
            updated_fields.append(field)
        else:
            updated_mark = replace(current_mark, level=new_level, reasons=new_reasons)
            updated_fields.append(replace(field, overwrite=updated_mark))

    return tuple(updated_fields)