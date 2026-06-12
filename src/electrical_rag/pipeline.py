from __future__ import annotations

import tempfile
from dataclasses import asdict
from pathlib import Path

from .config import Settings
from .knowledge_base import KnowledgeBase
from .llm import OpenAICompatibleModel, VisionLanguageModel
from .models import AnalysisResult
from .skills import (
    AttributeExtractionSkill,
    AttributeSchemaSkill,
    CircuitTypeSkill,
    ComponentMatchSkill,
    ComponentRecognitionSkill,
    DrawingParseSkill,
    LabelCorrectionSkill,
    OcrEngine,
    OcrSkill,
    ResultPresentationSkill,
    Skill,
    SkillContext,
    SkillRunner,
    normalize_requested_skills,
    resolve_skill_plan,
)


class RagPipeline:
    def __init__(
        self,
        knowledge_base: KnowledgeBase,
        settings: Settings | None = None,
        model: VisionLanguageModel | None = None,
        ocr_engine: OcrEngine | None = None,
        skills: list[Skill] | None = None,
    ) -> None:
        self.knowledge_base = knowledge_base
        self.settings = settings or Settings.from_env()
        self.model = model
        if self.model is None and self.settings.provider != "heuristic":
            self.model = OpenAICompatibleModel(self.settings)
        self.ocr_engine = ocr_engine
        self.skills = skills

    def analyze(
        self,
        input_path: str | Path,
        work_dir: str | Path | None = None,
        render: bool = True,
        selected_skills: list[str] | tuple[str, ...] | None = None,
    ) -> AnalysisResult:
        requested = normalize_requested_skills(selected_skills)
        skills = self.skills or self._resolve_skills(requested)
        with _work_directory(work_dir) as directory:
            context = SkillContext(
                input_path=Path(input_path),
                work_dir=directory,
                render=render,
                knowledge_base=self.knowledge_base,
                settings=self.settings,
                model=self.model,
                requested_skills=requested,
            )
            SkillRunner(skills).run(context)
            if context.result is None:
                raise RuntimeError("Skill 工作流未生成分析结果。")
            context.result.skill_trace = [
                asdict(item) for item in context.trace
            ]
            return context.result

    def _resolve_skills(self, requested: list[str]) -> list[Skill]:
        registry: dict[str, Skill] = {
            "drawing-parse": DrawingParseSkill(),
            "ocr": OcrSkill(self.ocr_engine),
            "circuit-type": CircuitTypeSkill(),
            "attribute-schema": AttributeSchemaSkill(),
            "component-match": ComponentMatchSkill(),
            "component-recognition": ComponentRecognitionSkill(),
            "attribute-extract": AttributeExtractionSkill(),
            "label-correction": LabelCorrectionSkill(),
            "result-present": ResultPresentationSkill(),
        }
        return [
            registry[skill_id]
            for skill_id in resolve_skill_plan(requested)
        ]


class _work_directory:
    def __init__(self, path: str | Path | None) -> None:
        self.path = Path(path) if path else None
        self.temp: tempfile.TemporaryDirectory[str] | None = None

    def __enter__(self) -> Path:
        if self.path:
            self.path.mkdir(parents=True, exist_ok=True)
            return self.path
        self.temp = tempfile.TemporaryDirectory(prefix="electrical-rag-")
        return Path(self.temp.name)

    def __exit__(self, *_args: object) -> None:
        if self.temp:
            self.temp.cleanup()
