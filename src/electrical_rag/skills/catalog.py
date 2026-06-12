from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class PublicSkill:
    id: str
    name: str
    description: str
    model_calls: int
    dependencies: tuple[str, ...] = ()


PUBLIC_SKILLS = (
    PublicSkill(
        id="circuit-type",
        name="回路判断",
        description="识别图纸所属回路类型并给出置信度和证据。",
        model_calls=1,
        dependencies=("drawing-parse", "ocr"),
    ),
    PublicSkill(
        id="component-recognition",
        name="元器件识别",
        description="使用知识库参考图识别元器件和自定义图形标识。",
        model_calls=1,
        dependencies=("drawing-parse", "ocr", "component-match"),
    ),
    PublicSkill(
        id="attribute-extract",
        name="标签抽取",
        description="根据回路属性定义抽取标签、标签值、证据和置信度。",
        model_calls=1,
        dependencies=(
            "drawing-parse",
            "ocr",
            "circuit-type",
            "attribute-schema",
            "component-match",
        ),
    ),
    PublicSkill(
        id="label-correction",
        name="标签纠错",
        description="对标签名称和标签值执行属性库对齐、归一化与缺失校验。",
        model_calls=0,
        dependencies=("attribute-extract",),
    ),
)

DEFAULT_PUBLIC_SKILLS = tuple(skill.id for skill in PUBLIC_SKILLS)

SKILL_DEPENDENCIES = {
    "drawing-parse": (),
    "ocr": ("drawing-parse",),
    "circuit-type": ("drawing-parse", "ocr"),
    "attribute-schema": ("circuit-type",),
    "component-match": ("drawing-parse", "ocr"),
    "component-recognition": ("component-match",),
    "attribute-extract": (
        "attribute-schema",
        "component-match",
    ),
    "label-correction": ("attribute-extract",),
    "result-present": (),
}

SKILL_ORDER = (
    "drawing-parse",
    "ocr",
    "circuit-type",
    "attribute-schema",
    "component-match",
    "component-recognition",
    "attribute-extract",
    "label-correction",
    "result-present",
)

PRESETS = (
    {
        "id": "full",
        "name": "完整流程",
        "skills": list(DEFAULT_PUBLIC_SKILLS),
    },
    {
        "id": "circuit-only",
        "name": "仅回路判断",
        "skills": ["circuit-type"],
    },
    {
        "id": "component-only",
        "name": "仅元器件识别",
        "skills": ["component-recognition"],
    },
    {
        "id": "correction-only",
        "name": "仅标签纠错",
        "skills": ["label-correction"],
    },
)


def public_skill_catalog() -> dict[str, object]:
    return {
        "skills": [
            {
                **asdict(skill),
                "dependencies": list(skill.dependencies),
            }
            for skill in PUBLIC_SKILLS
        ],
        "presets": list(PRESETS),
        "default_skills": list(DEFAULT_PUBLIC_SKILLS),
    }


def normalize_requested_skills(
    requested: list[str] | tuple[str, ...] | None,
) -> list[str]:
    selected = list(requested or DEFAULT_PUBLIC_SKILLS)
    valid = {skill.id for skill in PUBLIC_SKILLS}
    unknown = [skill for skill in selected if skill not in valid]
    if unknown:
        raise ValueError(
            "未知 Skill: "
            + ", ".join(unknown)
            + "。可选值: "
            + ", ".join(sorted(valid))
        )
    if not selected:
        raise ValueError("至少选择一个 Skill。")
    return list(dict.fromkeys(selected))


def resolve_skill_plan(requested: list[str]) -> list[str]:
    required = {"result-present"}

    def include(skill_id: str) -> None:
        if skill_id in required:
            return
        required.add(skill_id)
        for dependency in SKILL_DEPENDENCIES.get(skill_id, ()):
            include(dependency)

    for skill_id in requested:
        include(skill_id)
    return [skill_id for skill_id in SKILL_ORDER if skill_id in required]
