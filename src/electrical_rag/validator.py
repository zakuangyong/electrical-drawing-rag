from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from .models import (
    AttributeResult,
    CircuitDefinition,
    Evidence,
)


def validate_attributes(
    schema: CircuitDefinition, payload: dict[str, Any]
) -> tuple[list[AttributeResult], list[str]]:
    raw_by_code = {
        str(item.get("code", "")): item
        for item in payload.get("attributes", [])
    }
    raw_by_label = {
        str(item.get("label", "")): item
        for item in payload.get("attributes", [])
    }
    warnings = list(payload.get("warnings", []))
    results: list[AttributeResult] = []

    for definition in schema.attributes:
        raw = raw_by_code.get(definition.code) or raw_by_label.get(
            definition.label, {}
        )
        value = str(raw.get("value", "图纸未提供")).strip() or "图纸未提供"
        value, status, warning = _normalize_value(
            value, definition.allowed_values
        )
        if warning:
            warnings.append(f"{definition.label}: {warning}")
        evidence = [
            Evidence(
                page=int(item.get("page", 1)),
                text=str(item.get("text", "")),
                region=item.get("region"),
            )
            for item in raw.get("evidence", [])
            if isinstance(item, dict)
        ]
        results.append(
            AttributeResult(
                code=definition.code,
                label=definition.label,
                value=value,
                confidence=_clamp_confidence(raw.get("confidence", 0.5)),
                status=status,
                evidence=evidence,
                notes=str(raw.get("notes", "")),
            )
        )
    return results, _deduplicate(warnings)


def _normalize_value(
    value: str, allowed_values: list[str]
) -> tuple[str, str, str]:
    if value in {"图纸未提供", "未识别"}:
        return value, "missing", ""
    if value.startswith("属性值库未收录:"):
        return value, "out_of_vocabulary", ""
    if not allowed_values or value in allowed_values:
        return value, "matched", ""

    nearest = max(
        allowed_values,
        key=lambda candidate: SequenceMatcher(None, value, candidate).ratio(),
        default="",
    )
    similarity = (
        SequenceMatcher(None, value, nearest).ratio() if nearest else 0
    )
    if similarity >= 0.93:
        return nearest, "normalized", f"已将“{value}”归一化为“{nearest}”。"
    return (
        f"属性值库未收录:{value}",
        "out_of_vocabulary",
        "模型值不在候选枚举中。",
    )


def _clamp_confidence(value: Any) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 4)
    except (TypeError, ValueError):
        return 0.5


def _deduplicate(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))

