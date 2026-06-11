from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class AttributeDefinition:
    code: str
    label: str
    allowed_values: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CircuitDefinition:
    name: str
    attributes: list[AttributeDefinition] = field(default_factory=list)


@dataclass(slots=True)
class ComponentSample:
    id: str
    label: str
    image_path: str
    component_type: str = ""
    model: str = ""
    aliases: list[str] = field(default_factory=list)
    circuit_types: list[str] = field(default_factory=list)
    notes: str = ""
    source: str = ""
    dhash: str = ""
    color_histogram: list[float] = field(default_factory=list)


@dataclass(slots=True)
class Evidence:
    page: int
    text: str
    region: list[float] | None = None


@dataclass(slots=True)
class AttributeResult:
    code: str
    label: str
    value: str
    confidence: float
    status: str = "matched"
    evidence: list[Evidence] = field(default_factory=list)
    notes: str = ""


@dataclass(slots=True)
class AnalysisResult:
    document: str
    circuit_type: str
    circuit_confidence: float
    attributes: list[AttributeResult]
    detected_components: list[dict[str, Any]] = field(default_factory=list)
    extracted_facts: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
