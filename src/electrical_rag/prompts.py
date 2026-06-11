from __future__ import annotations

import json

from .models import CircuitDefinition, ComponentSample


SYSTEM_PROMPT = """你是成套低压电气原理图信息抽取助手。
必须依据图纸证据回答，不得补全图纸没有的信息。
合法枚举中存在准确值时优先选择枚举。
图纸明确值不在枚举中时输出“属性值库未收录:<原值>”。
图纸没有相关证据时输出“图纸未提供”。
只输出严格JSON，不要输出Markdown。"""


def classification_prompt(text: str, candidates: list[str]) -> str:
    return f"""判断这份电气图纸最匹配的回路类型。
候选类型：{json.dumps(candidates, ensure_ascii=False)}

PDF文本层：
{text[:24000]}

输出格式：
{{
  "circuit_type": "候选类型之一",
  "confidence": 0.0,
  "evidence": [{{"page": 1, "text": "证据"}}],
  "reason": "简短理由"
}}"""


def extraction_prompt(
    text: str,
    schema: CircuitDefinition,
    component_references: list[ComponentSample] | None = None,
) -> str:
    attributes = [
        {
            "code": attribute.code,
            "label": attribute.label,
            "allowed_values": attribute.allowed_values,
        }
        for attribute in schema.attributes
    ]
    references = [
        {
            "reference_image_index": index + 1,
            "id": sample.id,
            "label": sample.label,
            "component_type": sample.component_type,
            "model": sample.model,
            "aliases": sample.aliases,
            "notes": sample.notes,
        }
        for index, sample in enumerate(component_references or [])
    ]
    return f"""回路类型已经确定为：{schema.name}
请只抽取下面定义的正式属性：
{json.dumps(attributes, ensure_ascii=False)}

元器件参考图片元数据：
{json.dumps(references, ensure_ascii=False)}

输入图片顺序说明：
1. 首先是待识别PDF的页面图片；
2. 随后是上述reference_image_index对应的知识库参考图片；
3. 参考图片只用于识别元器件，不得把参考图上的型号或标签直接当作PDF事实；
4. 只有待识别PDF中存在相符视觉或文字证据时，才能采用参考样本标签。
5. 逐一检查参考图片是否出现在PDF页面中，匹配结果必须写入detected_components。

PDF文本层：
{text[:30000]}

输出格式：
{{
  "attributes": [
    {{
      "code": "属性编码",
      "label": "属性名",
      "value": "值",
      "confidence": 0.0,
      "evidence": [{{"page": 1, "text": "图纸中的直接或推断证据"}}],
      "notes": ""
    }}
  ],
  "detected_components": [
    {{
      "label": "参考样本中的标签",
      "component_type": "元器件或图形类型",
      "confidence": 0.0,
      "page": 1,
      "evidence": "PDF页面中的视觉位置或邻近文字"
    }}
  ],
  "extracted_facts": {{"补充字段": "不属于正式属性但有价值的信息"}},
  "warnings": []
}}"""
