import tempfile
from pathlib import Path

from PIL import Image, ImageDraw
from pypdf import PdfWriter

from electrical_rag.config import Settings
from electrical_rag.knowledge_base import KnowledgeBase
from electrical_rag.models import AttributeDefinition, CircuitDefinition
from electrical_rag.pipeline import RagPipeline


def test_default_skill_pipeline_runs_in_order() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        pdf_path = root / "blank.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        with pdf_path.open("wb") as output:
            writer.write(output)

        knowledge_base = KnowledgeBase(
            {
                "测试回路": CircuitDefinition(
                    "测试回路",
                    [AttributeDefinition("A1", "控制电压", ["DC24V"])],
                )
            }
        )
        result = RagPipeline(
            knowledge_base,
            Settings(provider="heuristic"),
        ).analyze(pdf_path, render=False)

        assert [item["name"] for item in result.skill_trace] == [
            "drawing-parse",
            "ocr",
            "circuit-type",
            "attribute-schema",
            "component-match",
            "component-recognition",
            "attribute-extract",
            "label-correction",
            "result-present",
        ]
        assert all(
            item["status"] == "completed" for item in result.skill_trace
        )
        assert result.document == "blank.pdf"
        assert result.circuit_type == "测试回路"
        assert result.attributes[0].label == "控制电压"


def test_png_drawing_is_sent_to_vision_model() -> None:
    class FakeVisionModel:
        def __init__(self) -> None:
            self.calls: list[list[Path]] = []
            self.call_files_exist: list[list[bool]] = []
            self.prompts: list[str] = []

        def complete_json(
            self,
            _system_prompt: str,
            _user_prompt: str,
            images: list[Path],
        ) -> dict:
            self.calls.append(images)
            self.prompts.append(_user_prompt)
            self.call_files_exist.append(
                [image.is_file() for image in images]
            )
            if len(self.calls) == 1:
                return {
                    "circuit_type": "测试回路",
                    "confidence": 0.9,
                }
            return {
                "attributes": [
                    {
                        "code": "A1",
                        "label": "控制电压",
                        "value": "DC24V",
                        "confidence": 0.95,
                        "evidence": [
                            {"page": 1, "text": "图片中的 DC24V"}
                        ],
                    }
                ],
                "detected_components": [],
                "extracted_facts": {},
                "warnings": [],
            }

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        image_path = root / "drawing.png"
        image = Image.new("RGB", (320, 180), "white")
        draw = ImageDraw.Draw(image)
        draw.line((20, 90, 300, 90), fill="black", width=3)
        draw.text((120, 60), "DC24V", fill="black")
        image.save(image_path)

        knowledge_base = KnowledgeBase(
            {
                "测试回路": CircuitDefinition(
                    "测试回路",
                    [AttributeDefinition("A1", "控制电压", ["DC24V"])],
                )
            }
        )
        model = FakeVisionModel()
        result = RagPipeline(
            knowledge_base,
            Settings(provider="openai_compatible"),
            model=model,
        ).analyze(image_path)

        assert result.document == "drawing.png"
        assert result.attributes[0].value == "DC24V"
        assert result.skill_trace[0]["name"] == "drawing-parse"
        assert result.skill_trace[0]["details"]["source_format"] == "png"
        assert len(model.calls) == 2
        component_trace = next(
            item
            for item in result.skill_trace
            if item["name"] == "component-recognition"
        )
        assert component_trace["details"]["mode"] == "unavailable"
        assert model.calls[0][0].name == "page-1.png"
        assert model.call_files_exist[0] == [True]


def test_circuit_type_skill_can_run_alone() -> None:
    class FakeVisionModel:
        def complete_json(
            self,
            _system_prompt: str,
            _user_prompt: str,
            _images: list[Path],
        ) -> dict:
            return {"circuit_type": "测试回路", "confidence": 0.91}

    with tempfile.TemporaryDirectory() as temp:
        image_path = Path(temp) / "drawing.png"
        Image.new("RGB", (120, 80), "white").save(image_path)
        result = RagPipeline(
            KnowledgeBase(
                {"测试回路": CircuitDefinition("测试回路", [])}
            ),
            Settings(provider="openai_compatible"),
            model=FakeVisionModel(),
        ).analyze(image_path, selected_skills=["circuit-type"])

        assert result.circuit_type == "测试回路"
        assert result.attributes == []
        assert [item["name"] for item in result.skill_trace] == [
            "drawing-parse",
            "ocr",
            "circuit-type",
            "result-present",
        ]


def test_label_correction_adds_only_required_dependencies() -> None:
    class FakeVisionModel:
        def __init__(self) -> None:
            self.calls = 0

        def complete_json(
            self,
            _system_prompt: str,
            _user_prompt: str,
            _images: list[Path],
        ) -> dict:
            self.calls += 1
            if self.calls == 1:
                return {
                    "circuit_type": "测试回路",
                    "confidence": 0.9,
                }
            return {
                "attributes": [
                    {
                        "code": "A1",
                        "label": "控制电圧",
                        "value": "DC24V ",
                        "confidence": 0.9,
                    }
                ]
            }

    with tempfile.TemporaryDirectory() as temp:
        image_path = Path(temp) / "drawing.png"
        Image.new("RGB", (120, 80), "white").save(image_path)
        model = FakeVisionModel()
        result = RagPipeline(
            KnowledgeBase(
                {
                    "测试回路": CircuitDefinition(
                        "测试回路",
                        [
                            AttributeDefinition(
                                "A1", "控制电压", ["DC24V"]
                            )
                        ],
                    )
                }
            ),
            Settings(provider="openai_compatible"),
            model=model,
        ).analyze(image_path, selected_skills=["label-correction"])

        trace = [item["name"] for item in result.skill_trace]
        assert "component-recognition" not in trace
        assert trace[-2:] == ["label-correction", "result-present"]
        assert result.attributes[0].label == "控制电压"
        assert model.calls == 2


def test_component_recognition_deduplicates_reference_contamination() -> None:
    class FakeVisionModel:
        def __init__(self) -> None:
            self.prompt = ""

        def complete_json(
            self,
            _system_prompt: str,
            user_prompt: str,
            _images: list[Path],
        ) -> dict:
            self.prompt = user_prompt
            return {
                "detected_components": [
                    {
                        "label": "GSD",
                        "component_type": "图形标识",
                        "confidence": 0.96,
                        "page": 1,
                        "evidence": "图纸中的GSD",
                    },
                    {
                        "label": "GSD",
                        "component_type": "图形标识",
                        "confidence": 0.95,
                        "page": 1,
                        "evidence": "误把参考图当成第二个GSD",
                    },
                ]
            }

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        drawing = root / "drawing.png"
        reference = root / "reference.png"
        Image.new("RGB", (120, 80), "white").save(drawing)
        Image.new("RGB", (80, 80), "white").save(reference)
        knowledge_path = root / "knowledge.json"
        knowledge_base = KnowledgeBase(
            {"测试回路": CircuitDefinition("测试回路", [])}
        )
        knowledge_base.save(knowledge_path)
        knowledge_base.add_component(reference, "GSD")
        knowledge_base.save(knowledge_path)

        model = FakeVisionModel()
        result = RagPipeline(
            KnowledgeBase.load(knowledge_path),
            Settings(provider="openai_compatible"),
            model=model,
        ).analyze(
            drawing,
            selected_skills=["component-recognition"],
        )

        assert len(result.detected_components) == 1
        assert result.detected_components[0]["label"] == "GSD"
        assert "第1至第1张是待识别图纸页面" in model.prompt
        assert "第2张起全部是知识库参考图片" in model.prompt


def test_drawing_specific_component_mapping_is_loaded() -> None:
    class FakeVisionModel:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        def complete_json(
            self,
            _system_prompt: str,
            user_prompt: str,
            _images: list[Path],
        ) -> dict:
            self.prompts.append(user_prompt)
            if len(self.prompts) == 1:
                return {
                    "circuit_type": "测试回路",
                    "confidence": 0.9,
                }
            return {
                "attributes": [],
                "detected_components": [],
                "extracted_facts": {},
                "warnings": [],
            }

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        image_path = root / "1.png"
        Image.new("RGB", (120, 80), "white").save(image_path)
        knowledge_path = root / "knowledge.json"
        knowledge_base = KnowledgeBase(
            {"测试回路": CircuitDefinition("测试回路", [])}
        )
        knowledge_base.save(knowledge_path)
        (root / "component-symbol-map.json").write_text(
            """
            {
              "drawings": [
                {
                  "drawing": "1.png",
                  "records": [
                    {
                      "codes": ["FU1"],
                      "component_name": "低压熔断器"
                    }
                  ]
                }
              ]
            }
            """,
            encoding="utf-8",
        )
        loaded = KnowledgeBase.load(knowledge_path)
        model = FakeVisionModel()
        result = RagPipeline(
            loaded,
            Settings(provider="openai_compatible"),
            model=model,
        ).analyze(image_path)

        component_trace = next(
            item
            for item in result.skill_trace
            if item["name"] == "component-match"
        )
        assert component_trace["details"]["code_mapping_count"] == 1
        assert '"FU1"' in model.prompts[1]
        assert "低压熔断器" in model.prompts[1]
