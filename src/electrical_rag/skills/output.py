from __future__ import annotations

from ..models import AnalysisResult, AttributeResult, Evidence
from ..validator import validate_attributes
from .base import SkillContext


class LabelCorrectionSkill:
    name = "label-correction"

    def run(self, context: SkillContext) -> dict[str, int]:
        if context.schema is None:
            raise RuntimeError("标签纠错技能缺少属性定义。")
        attributes, warnings = validate_attributes(
            context.schema, context.extraction
        )
        context.attributes = attributes
        context.label_corrections = _label_corrections(
            context.extraction, attributes
        )
        context.warnings.extend(warnings)
        return {
            "attribute_count": len(attributes),
            "correction_count": len(context.label_corrections),
            "warning_count": len(context.warnings),
        }


class ResultPresentationSkill:
    name = "result-present"

    def run(self, context: SkillContext) -> dict[str, int]:
        if context.component_references:
            context.warnings.append(
                "已召回元器件参考样本: "
                + ", ".join(
                    sample.label for sample in context.component_references
                )
            )
        context.warnings = list(
            dict.fromkeys(item for item in context.warnings if item)
        )
        attributes = context.attributes or _raw_attributes(
            context.extraction
        )
        context.result = AnalysisResult(
            document=context.input_path.name,
            circuit_type=context.circuit_type,
            circuit_confidence=float(
                context.classification.get("confidence", 0.5)
            ),
            attributes=attributes,
            requested_skills=context.requested_skills,
            detected_components=[
                item
                for item in context.extraction.get(
                    "detected_components", []
                )
                if isinstance(item, dict)
            ],
            label_corrections=context.label_corrections,
            extracted_facts=dict(
                context.extraction.get("extracted_facts", {})
            ),
            warnings=context.warnings,
        )
        return {
            "attributes": len(context.result.attributes),
            "detected_components": len(
                context.result.detected_components
            ),
        }


def _raw_attributes(payload: dict) -> list[AttributeResult]:
    results: list[AttributeResult] = []
    for item in payload.get("attributes", []):
        if not isinstance(item, dict):
            continue
        value = str(item.get("value", "图纸未提供")).strip()
        results.append(
            AttributeResult(
                code=str(item.get("code", "")).strip(),
                label=str(item.get("label", "")).strip(),
                value=value or "图纸未提供",
                confidence=_confidence(item.get("confidence", 0.5)),
                status=(
                    "missing"
                    if value in {"", "图纸未提供", "未识别"}
                    else "raw"
                ),
                evidence=[
                    Evidence(
                        page=int(evidence.get("page", 1)),
                        text=str(evidence.get("text", "")),
                        region=evidence.get("region"),
                    )
                    for evidence in item.get("evidence", [])
                    if isinstance(evidence, dict)
                ],
                notes=str(item.get("notes", "")),
            )
        )
    return results


def _label_corrections(
    payload: dict, attributes: list[AttributeResult]
) -> list[dict]:
    raw_items = [
        item
        for item in payload.get("attributes", [])
        if isinstance(item, dict)
    ]
    corrections: list[dict] = []
    for attribute in attributes:
        raw = next(
            (
                item
                for item in raw_items
                if str(item.get("code", "")).strip() == attribute.code
            ),
            None,
        )
        if raw is None:
            raw = next(
                (
                    item
                    for item in raw_items
                    if str(item.get("label", "")).strip()
                    == attribute.label
                ),
                None,
            )
        if raw is None:
            continue
        original_label = str(raw.get("label", "")).strip()
        original_value = str(raw.get("value", "")).strip()
        changes = []
        if original_label and original_label != attribute.label:
            changes.append("label")
        if original_value and original_value != attribute.value:
            changes.append("value")
        if not changes:
            continue
        corrections.append(
            {
                "code": attribute.code,
                "original_label": original_label,
                "corrected_label": attribute.label,
                "original_value": original_value,
                "corrected_value": attribute.value,
                "changes": changes,
                "status": attribute.status,
            }
        )
    return corrections


def _confidence(value: object) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 4)
    except (TypeError, ValueError):
        return 0.5


# Backward-compatible class name for integrations using the old validation skill.
ResultValidationSkill = LabelCorrectionSkill
