import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from electrical_rag.config import Settings
from electrical_rag.llm import _parse_model_json, _request_cache_key
from electrical_rag.knowledge_base import KnowledgeBase
from electrical_rag.heuristics import extract
from electrical_rag.models import AttributeDefinition, CircuitDefinition
from electrical_rag.validator import validate_attributes


def test_retrieve_double_power_type() -> None:
    kb = KnowledgeBase(
        {
            "双电源回路": CircuitDefinition("双电源回路"),
            "柜原理": CircuitDefinition("柜原理"),
        }
    )
    assert kb.retrieve_types("常用电源 备用电源 ASCO")[0] == "双电源回路"


def test_unknown_value_is_preserved() -> None:
    schema = CircuitDefinition(
        "双电源回路",
        [AttributeDefinition("A1", "表计品牌", ["PMU", "无"])],
    )
    results, warnings = validate_attributes(
        schema,
        {
            "attributes": [
                {
                    "code": "A1",
                    "label": "表计品牌",
                    "value": "DV322",
                    "confidence": 0.9,
                }
            ]
        },
    )
    assert results[0].value == "属性值库未收录:DV322"
    assert warnings


def test_double_power_offline_rules() -> None:
    schema = CircuitDefinition(
        "双电源回路",
        [
            AttributeDefinition(
                "A1",
                "保护方式",
                ["PC", "PC+固定开关保护"],
            ),
            AttributeDefinition("A2", "表计品牌", ["PMU", "无"]),
            AttributeDefinition("A3", "系统电压", ["AC400V", "AC690V"]),
        ],
    )
    payload = extract(
        "成都地铁轨道交通18号线 ASCO Q1 Q2 DV322 L1 L2 L3 N",
        schema,
    )
    values = {
        item["label"]: item["value"] for item in payload["attributes"]
    }
    assert values["保护方式"] == "PC+固定开关保护"
    assert values["表计品牌"] == "属性值库未收录:DV322"
    assert values["系统电压"] == "AC400V"


def test_component_image_storage_and_search() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        knowledge_path = root / "knowledge.json"
        image_path = root / "source.png"
        image = Image.new("RGB", (120, 80), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((25, 15, 95, 65), outline="black", width=4)
        draw.text((45, 32), "K1", fill="black")
        image.save(image_path)

        kb = KnowledgeBase({"柜原理": CircuitDefinition("柜原理")})
        kb.save(knowledge_path)
        sample = kb.add_component(
            image=image_path,
            label="继电器",
            component_type="控制元件",
            model="CAD32M7C",
            definition="由输入量驱动并改变关联触点状态的控制元件",
            standards=["GB/T 4728.7-2022"],
            aliases=["K1"],
            circuit_types=["柜原理"],
        )
        kb.save(knowledge_path)

        loaded = KnowledgeBase.load(knowledge_path)
        text_matches = loaded.search_components(
            query="K1 CAD32M7C", circuit_type="柜原理"
        )
        image_matches = loaded.search_components(image=image_path)

        assert loaded.component_image_path(sample).is_file()
        assert text_matches[0][1].label == "继电器"
        assert text_matches[0][1].standards == ["GB/T 4728.7-2022"]
        assert image_matches[0][1].id == sample.id


def test_settings_load_dotenv_without_overriding_environment() -> None:
    with tempfile.TemporaryDirectory() as temp:
        dotenv = Path(temp) / ".env"
        dotenv.write_text(
            'RAG_LLM_PROVIDER=openai_compatible\n'
            'RAG_LLM_MODEL="vision-model"\n'
            'RAG_LLM_API_KEY=test-key # local secret\n',
            encoding="utf-8",
        )
        previous_provider = os.environ.get("RAG_LLM_PROVIDER")
        previous_model = os.environ.get("RAG_LLM_MODEL")
        previous_key = os.environ.get("RAG_LLM_API_KEY")
        try:
            os.environ["RAG_LLM_PROVIDER"] = "heuristic"
            os.environ.pop("RAG_LLM_MODEL", None)
            os.environ.pop("RAG_LLM_API_KEY", None)
            settings = Settings.from_env(dotenv)
            assert settings.provider == "heuristic"
            assert settings.model == "vision-model"
            assert settings.api_key == "test-key"
        finally:
            _restore_env("RAG_LLM_PROVIDER", previous_provider)
            _restore_env("RAG_LLM_MODEL", previous_model)
            _restore_env("RAG_LLM_API_KEY", previous_key)


def test_request_cache_ignores_png_metadata() -> None:
    with tempfile.TemporaryDirectory() as temp:
        first = Path(temp) / "first.png"
        second = Path(temp) / "second.png"
        image = Image.new("RGB", (20, 20), "white")
        image.save(first, pnginfo=None)
        image.save(second, optimize=True)

        def payload(path: Path) -> dict:
            import base64

            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            return {
                "model": "test",
                "messages": [
                    {
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{encoded}",
                                    "detail": "high",
                                },
                            }
                        ]
                    }
                ],
            }

        assert _request_cache_key(payload(first)) == _request_cache_key(
            payload(second)
        )


def test_parse_model_json_handles_fenced_and_wrapped_content() -> None:
    payload = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "content": "结果如下：\n```json\n{\"value\": \"GSD\"}\n```"
                },
            }
        ]
    }

    assert _parse_model_json(payload) == {"value": "GSD"}


def test_parse_model_json_reports_empty_content() -> None:
    payload = {
        "choices": [
            {
                "finish_reason": "length",
                "message": {"content": ""},
            }
        ],
        "usage": {"total_tokens": 100},
    }

    try:
        _parse_model_json(payload)
    except RuntimeError as exc:
        assert "结果内容为空" in str(exc)
        assert "finish_reason=length" in str(exc)
    else:
        raise AssertionError("Expected an empty model response to fail.")


def _restore_env(key: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = value
