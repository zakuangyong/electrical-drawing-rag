from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..config import Settings
from ..knowledge_base import KnowledgeBase
from ..llm import VisionLanguageModel
from ..models import (
    AnalysisResult,
    AttributeResult,
    CircuitDefinition,
    ComponentSample,
)
from ..pdf_parser import ParsedDocument


@dataclass(slots=True)
class SkillTrace:
    name: str
    status: str
    elapsed_ms: float
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SkillContext:
    input_path: Path
    work_dir: Path
    render: bool
    knowledge_base: KnowledgeBase
    settings: Settings
    model: VisionLanguageModel | None = None
    document: ParsedDocument | None = None
    images: list[Path] = field(default_factory=list)
    circuit_candidates: list[str] = field(default_factory=list)
    classification: dict[str, Any] = field(default_factory=dict)
    circuit_type: str = ""
    schema: CircuitDefinition | None = None
    component_references: list[ComponentSample] = field(default_factory=list)
    component_code_mappings: list[dict[str, Any]] = field(
        default_factory=list
    )
    extraction: dict[str, Any] = field(default_factory=dict)
    attributes: list[AttributeResult] = field(default_factory=list)
    label_corrections: list[dict[str, Any]] = field(default_factory=list)
    requested_skills: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    result: AnalysisResult | None = None
    trace: list[SkillTrace] = field(default_factory=list)


class Skill(Protocol):
    name: str

    def run(self, context: SkillContext) -> dict[str, Any] | None: ...


class SkillRunner:
    def __init__(self, skills: list[Skill]) -> None:
        self.skills = skills

    def run(self, context: SkillContext) -> SkillContext:
        for skill in self.skills:
            started = time.perf_counter()
            try:
                details = skill.run(context) or {}
            except Exception:
                context.trace.append(
                    SkillTrace(
                        name=skill.name,
                        status="failed",
                        elapsed_ms=round(
                            (time.perf_counter() - started) * 1000, 2
                        ),
                    )
                )
                raise
            context.trace.append(
                SkillTrace(
                    name=skill.name,
                    status="completed",
                    elapsed_ms=round(
                        (time.perf_counter() - started) * 1000, 2
                    ),
                    details=details,
                )
            )
        return context
