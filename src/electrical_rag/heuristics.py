from __future__ import annotations

import re
from typing import Any

from .models import CircuitDefinition


def classify(text: str, candidates: list[str]) -> dict[str, Any]:
    lowered = text.lower()
    rules = [
        ("双电源回路", ("双电源", "常用电源", "备用电源", "asco")),
        ("柜原理", ("控制电源图", "plc24v供电", "柜内")),
        ("计量回路", ("计量", "电流输入", "电压输入")),
        ("PT回路", ("电压互感器", "pt回路")),
        ("电容回路", ("电容补偿", "电容回路")),
    ]
    best_name = candidates[0]
    best_score = -1
    evidence: list[dict[str, Any]] = []
    for name, keywords in rules:
        if name not in candidates:
            continue
        hits = [keyword for keyword in keywords if keyword in lowered]
        if len(hits) > best_score:
            best_name = name
            best_score = len(hits)
            evidence = [{"page": 1, "text": hit} for hit in hits[:3]]
    return {
        "circuit_type": best_name,
        "confidence": min(0.95, 0.55 + max(0, best_score) * 0.12),
        "evidence": evidence,
        "reason": "基于标题和关键字的离线分类。",
    }


def extract(text: str, schema: CircuitDefinition) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for attribute in schema.attributes:
        value, confidence, evidence = _attribute_value(
            attribute.label, attribute.allowed_values, text
        )
        results.append(
            {
                "code": attribute.code,
                "label": attribute.label,
                "value": value,
                "confidence": confidence,
                "evidence": evidence,
                "notes": "离线规则结果，建议使用视觉模型复核。",
            }
        )

    facts: dict[str, Any] = {}
    if "220VDC/24VDC" in text or "DC220V" in text and "24VDC" in text:
        facts["电源转换"] = "DC220V/DC24V"
    model_match = re.search(r"TM200CE40T", text, re.IGNORECASE)
    if model_match:
        facts["PLC型号"] = model_match.group(0).upper()
    if "PSM" in text:
        facts["电源模块"] = "PSM"
    return {
        "attributes": results,
        "extracted_facts": facts,
        "warnings": ["当前使用离线启发式模式，未进行页面视觉识别。"],
    }


def _attribute_value(
    label: str, allowed_values: list[str], text: str
) -> tuple[str, float, list[dict[str, Any]]]:
    exact_matches = [
        value for value in allowed_values if value not in {"-", "无"} and value in text
    ]
    if exact_matches:
        value = max(exact_matches, key=len)
        return value, 0.92, [{"page": 1, "text": value}]

    if label == "二次原理细分" and (
        "控制电源图" in text or "PLC24V供电" in text
    ):
        candidate = next(
            (value for value in allowed_values if value == "控制小母线回路"),
            "属性值库未收录:24V控制电源回路",
        )
        return candidate, 0.78, [{"page": 1, "text": "PLC24V供电"}]
    if label == "保护方式" and "ASCO" in text and "Q1" in text and "Q2" in text:
        if "PC+固定开关保护" in allowed_values:
            return (
                "PC+固定开关保护",
                0.7,
                [{"page": 1, "text": "Q1、Q2前级开关 + ASCO双电源"}],
            )
    if label == "互感器数量":
        ct_count = len(set(re.findall(r"\bT[123]\b", text)))
        if ct_count == 3 and "0CT+3CT" in allowed_values:
            return "0CT+3CT", 0.72, [{"page": 1, "text": "T1、T2、T3"}]
    if label == "表计品牌" and "DV322" in text:
        return (
            "属性值库未收录:DV322",
            0.88,
            [{"page": 1, "text": "DV322"}],
        )
    if label == "浪涌保护器配置" and not any(
        keyword in text for keyword in ("浪涌", "SPD", "过电压保护")
    ):
        if "无" in allowed_values:
            return "无", 0.66, [{"page": 1, "text": "未发现浪涌保护器标识"}]
    if label == "系统电压":
        for value in ("AC400V", "AC690V"):
            if value in allowed_values and value.replace("AC", "") in text:
                return value, 0.78, [{"page": 1, "text": value}]
        if (
            "AC400V" in allowed_values
            and all(phase in text for phase in ("L1", "L2", "L3", "N"))
        ):
            return (
                "AC400V",
                0.68,
                [{"page": 1, "text": "L1/L2/L3/N三相四线制"}],
            )
    if label == "控制电压":
        checks = [
            ("AC220V", ("220V 50/60HZ", "AC220V")),
            ("DC24V", ("24VDC", "DC24V")),
            ("DC220V", ("220VDC", "DC220V")),
        ]
        for value, variants in checks:
            if value in allowed_values and any(item in text for item in variants):
                return value, 0.78, [{"page": 1, "text": variants[0]}]
    if label == "行业" and "南网储能" in text:
        return (
            "属性值库未收录:南网储能/电力储能项目",
            0.82,
            [{"page": 1, "text": "南网储能"}],
        )
    if label == "行业" and "成都地铁" in text:
        return (
            "属性值库未收录:成都地铁轨道交通18号线",
            0.9,
            [{"page": 1, "text": "成都地铁轨道交通18号线"}],
        )
    if label == "设计院":
        return "图纸未提供", 0.85, []
    return "图纸未提供", 0.55, []
