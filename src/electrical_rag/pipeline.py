from __future__ import annotations

import tempfile
from pathlib import Path

from .config import Settings
from .heuristics import classify as heuristic_classify
from .heuristics import extract as heuristic_extract
from .knowledge_base import KnowledgeBase
from .llm import OpenAICompatibleModel, VisionLanguageModel
from .models import AnalysisResult, ComponentSample
from .pdf_parser import PdfParser
from .prompts import SYSTEM_PROMPT, classification_prompt, extraction_prompt
from .validator import validate_attributes


class RagPipeline:
    def __init__(
        self,
        knowledge_base: KnowledgeBase,
        settings: Settings | None = None,
        model: VisionLanguageModel | None = None,
    ) -> None:
        self.knowledge_base = knowledge_base
        self.settings = settings or Settings.from_env()
        self.model = model
        if self.model is None and self.settings.provider != "heuristic":
            self.model = OpenAICompatibleModel(self.settings)

    def analyze(
        self,
        pdf_path: str | Path,
        work_dir: str | Path | None = None,
        render: bool = True,
    ) -> AnalysisResult:
        with _work_directory(work_dir) as directory:
            document = PdfParser(
                render_dpi=self.settings.render_dpi,
                max_pages=self.settings.max_pages,
            ).parse(pdf_path, directory, render=render)
            candidates = self.knowledge_base.retrieve_types(
                document.text, limit=10
            )
            images = [
                page.image_path
                for page in document.pages
                if page.image_path is not None
            ]

            if self.model:
                try:
                    classification = self.model.complete_json(
                        SYSTEM_PROMPT,
                        classification_prompt(document.text, candidates),
                        images,
                    )
                except Exception as exc:
                    raise RuntimeError(
                        f"回路分类阶段的模型请求失败: {exc}"
                    ) from exc
            else:
                classification = heuristic_classify(document.text, candidates)

            circuit_type = str(classification.get("circuit_type", "")).strip()
            if circuit_type not in self.knowledge_base.circuits:
                circuit_type = candidates[0]

            schema = self.knowledge_base.get(circuit_type)
            if self.model:
                references = self._component_references(
                    document.text, circuit_type
                )
                reference_images = [
                    self.knowledge_base.component_image_path(sample)
                    for sample in references
                ]
                try:
                    extraction = self.model.complete_json(
                        SYSTEM_PROMPT,
                        extraction_prompt(document.text, schema, references),
                        images + reference_images,
                    )
                except Exception as exc:
                    raise RuntimeError(
                        f"属性抽取阶段的模型请求失败: {exc}"
                    ) from exc
            else:
                references = []
                extraction = heuristic_extract(document.text, schema)

            attributes, warnings = validate_attributes(schema, extraction)
            return AnalysisResult(
                document=Path(pdf_path).name,
                circuit_type=circuit_type,
                circuit_confidence=float(
                    classification.get("confidence", 0.5)
                ),
                attributes=attributes,
                detected_components=[
                    item
                    for item in extraction.get("detected_components", [])
                    if isinstance(item, dict)
                ],
                extracted_facts=dict(extraction.get("extracted_facts", {})),
                warnings=warnings
                + (
                    [
                        "已召回元器件参考样本: "
                        + ", ".join(sample.label for sample in references)
                    ]
                    if references
                    else []
                ),
            )

    def _component_references(
        self, document_text: str, circuit_type: str
    ) -> list[ComponentSample]:
        limit = self.settings.component_reference_limit
        references = [
            sample
            for _score, sample in self.knowledge_base.search_components(
                query=document_text,
                circuit_type=circuit_type,
                limit=limit,
            )
        ]
        seen = {sample.id for sample in references}
        for sample in self.knowledge_base.components:
            if len(references) >= limit:
                break
            if sample.id not in seen:
                references.append(sample)
                seen.add(sample.id)
        return references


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
