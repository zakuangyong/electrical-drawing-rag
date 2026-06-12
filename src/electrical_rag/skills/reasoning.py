from __future__ import annotations

import json

from ..heuristics import classify as heuristic_classify
from ..heuristics import extract as heuristic_extract
from ..prompts import (
    SYSTEM_PROMPT,
    classification_prompt,
    component_recognition_prompt,
    extraction_prompt,
)
from .base import SkillContext


class CircuitTypeSkill:
    name = "circuit-type"

    def run(self, context: SkillContext) -> dict[str, object]:
        if context.document is None:
            raise RuntimeError("回路分类技能需要先执行文档解析。")

        candidates = context.knowledge_base.retrieve_types(
            context.document.text, limit=10
        )
        if not candidates:
            raise RuntimeError("知识库中没有可用的回路类型。")
        context.circuit_candidates = candidates

        if context.model:
            try:
                classification = context.model.complete_json(
                    SYSTEM_PROMPT,
                    classification_prompt(context.document.text, candidates),
                    context.images,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"回路分类阶段的模型请求失败: {exc}"
                ) from exc
        else:
            classification = heuristic_classify(
                context.document.text, candidates
            )

        circuit_type = str(
            classification.get("circuit_type", "")
        ).strip()
        if circuit_type not in context.knowledge_base.circuits:
            circuit_type = candidates[0]
        context.classification = classification
        context.circuit_type = circuit_type
        return {
            "circuit_type": circuit_type,
            "candidate_count": len(candidates),
            "mode": "model" if context.model else "heuristic",
        }


class AttributeSchemaSkill:
    name = "attribute-schema"

    def run(self, context: SkillContext) -> dict[str, int | str]:
        if not context.circuit_type:
            raise RuntimeError("属性检索技能需要先确定回路类型。")
        context.schema = context.knowledge_base.get(context.circuit_type)
        return {
            "circuit_type": context.circuit_type,
            "attribute_count": len(context.schema.attributes),
        }


class ComponentMatchSkill:
    name = "component-match"

    def run(self, context: SkillContext) -> dict[str, object]:
        if context.document is None:
            raise RuntimeError("元器件匹配技能需要先执行文档解析。")
        context.component_code_mappings = self._load_code_mappings(context)
        if context.model is None:
            context.component_references = []
            return {
                "reference_count": 0,
                "code_mapping_count": len(
                    context.component_code_mappings
                ),
                "mode": "disabled",
            }

        limit = context.settings.component_reference_limit
        component_query = "\n".join(
            page.text for page in context.document.pages if page.text.strip()
        )
        ranked = [
            sample
            for _score, sample in context.knowledge_base.search_components(
                query=component_query,
                circuit_type=context.circuit_type,
                limit=max(limit * 4, len(context.knowledge_base.components)),
            )
        ]
        references = []
        seen_labels: set[str] = set()
        for sample in ranked:
            label_key = sample.label.strip().casefold() or sample.id
            if label_key in seen_labels:
                continue
            references.append(sample)
            seen_labels.add(label_key)
            if len(references) >= limit:
                break
        context.component_references = references
        return {
            "reference_count": len(references),
            "code_mapping_count": len(context.component_code_mappings),
            "labels": [sample.label for sample in references],
        }

    def _load_code_mappings(
        self, context: SkillContext
    ) -> list[dict[str, object]]:
        root = context.knowledge_base.root_dir
        if root is None:
            return []
        path = root / "component-symbol-map.json"
        if not path.is_file():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            context.warnings.append("元件图标映射文件无法读取。")
            return []
        drawing_name = context.input_path.name.lower()
        for drawing in payload.get("drawings", []):
            if str(drawing.get("drawing", "")).lower() == drawing_name:
                return [
                    record
                    for record in drawing.get("records", [])
                    if isinstance(record, dict)
                ]
        return []


class AttributeExtractionSkill:
    name = "attribute-extract"

    def run(self, context: SkillContext) -> dict[str, object]:
        if context.document is None or context.schema is None:
            raise RuntimeError("属性抽取技能缺少文档或属性定义。")

        if context.model:
            reference_images = [
                context.knowledge_base.component_image_path(sample)
                for sample in context.component_references
            ]
            try:
                extraction = context.model.complete_json(
                    SYSTEM_PROMPT,
                    extraction_prompt(
                        context.document.text,
                        context.schema,
                        context.component_references,
                        context.component_code_mappings,
                    ),
                    context.images + reference_images,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"属性抽取阶段的模型请求失败: {exc}"
                ) from exc
        else:
            extraction = heuristic_extract(
                context.document.text, context.schema
            )
        context.extraction = _merge_extraction(context.extraction, extraction)
        return {
            "raw_attribute_count": len(
                extraction.get("attributes", [])
            ),
            "detected_component_count": len(
                extraction.get("detected_components", [])
            ),
            "mode": "model" if context.model else "heuristic",
        }


class ComponentRecognitionSkill:
    name = "component-recognition"

    def run(self, context: SkillContext) -> dict[str, object]:
        if context.document is None:
            raise RuntimeError("元器件识别技能需要先执行图纸解析。")
        if not context.component_references:
            context.extraction = _merge_extraction(
                context.extraction,
                {
                    "detected_components": [],
                    "warnings": ["知识库中没有可用于视觉比对的元器件样本。"],
                },
            )
            return {
                "detected_component_count": 0,
                "reference_count": 0,
                "mode": "unavailable",
            }
        if context.model is None:
            context.extraction = _merge_extraction(
                context.extraction,
                {
                    "detected_components": [],
                    "warnings": ["离线规则模式不执行元器件视觉识别。"],
                },
            )
            return {
                "detected_component_count": 0,
                "reference_count": len(context.component_references),
                "mode": "disabled",
            }

        reference_images = [
            context.knowledge_base.component_image_path(sample)
            for sample in context.component_references
        ]
        try:
            recognition = context.model.complete_json(
                SYSTEM_PROMPT,
                component_recognition_prompt(
                    context.document.text,
                    context.component_references,
                    len(context.images),
                    context.component_code_mappings,
                ),
                context.images + reference_images,
            )
        except Exception as exc:
            raise RuntimeError(
                f"元器件识别阶段的模型请求失败: {exc}"
            ) from exc

        context.extraction = _merge_extraction(
            context.extraction, recognition
        )
        return {
            "detected_component_count": len(
                recognition.get("detected_components", [])
            ),
            "reference_count": len(context.component_references),
            "mode": "model",
        }


def _merge_extraction(
    current: dict[str, object], incoming: dict[str, object]
) -> dict[str, object]:
    merged = dict(current)
    if isinstance(incoming.get("attributes"), list):
        merged["attributes"] = incoming["attributes"]

    components = [
        item
        for item in merged.get("detected_components", [])
        if isinstance(item, dict)
    ]
    components.extend(
        item
        for item in incoming.get("detected_components", [])
        if isinstance(item, dict)
    )
    unique_components: list[dict[str, object]] = []
    seen_components: set[tuple[str, int]] = set()
    for item in components:
        key = (
            str(item.get("label", "")).casefold(),
            int(item.get("page", 1) or 1),
        )
        if key in seen_components:
            continue
        unique_components.append(item)
        seen_components.add(key)
    if unique_components:
        merged["detected_components"] = unique_components

    facts = dict(merged.get("extracted_facts", {}))
    incoming_facts = incoming.get("extracted_facts", {})
    if isinstance(incoming_facts, dict):
        facts.update(incoming_facts)
    if facts:
        merged["extracted_facts"] = facts

    warnings = [
        str(item)
        for item in merged.get("warnings", [])
        if str(item).strip()
    ]
    warnings.extend(
        str(item)
        for item in incoming.get("warnings", [])
        if str(item).strip()
    )
    if warnings:
        merged["warnings"] = list(dict.fromkeys(warnings))
    return merged
