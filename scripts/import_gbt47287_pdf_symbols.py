from __future__ import annotations

import argparse
import json
from pathlib import Path

import fitz
from PIL import Image, ImageOps

from electrical_rag.image_index import image_features


SYMBOLS = [
    {
        "code": "S00218",
        "page": 1,
        "rect": (145, 285, 190, 314),
        "label": "接触器功能",
        "english": "Contactor function",
        "type": "功能限定符号",
        "definition": "表示开关器件具有接触器功能。",
        "aliases": ["接触器", "contactor"],
    },
    {
        "code": "S00219",
        "page": 1,
        "rect": (145, 540, 190, 576),
        "label": "断路器功能",
        "english": "Circuit breaker function",
        "type": "功能限定符号",
        "definition": "表示开关器件具有接通、承载和分断正常电流及故障电流的断路器功能。",
        "aliases": ["断路器", "circuit breaker"],
    },
    {
        "code": "S00220",
        "page": 2,
        "rect": (145, 155, 190, 190),
        "label": "隔离器功能",
        "english": "Disconnector (isolator) function",
        "type": "功能限定符号",
        "definition": "表示开关器件具有形成符合隔离要求的断开距离的功能。",
        "aliases": ["隔离开关", "隔离器", "disconnector", "isolator"],
    },
    {
        "code": "S00221",
        "page": 2,
        "rect": (145, 415, 190, 447),
        "label": "隔离开关功能",
        "english": "Switch-disconnector function",
        "type": "功能限定符号",
        "definition": "表示开关器件同时具有负载开关和隔离器功能。",
        "aliases": ["隔离开关", "switch-disconnector"],
    },
    {
        "code": "S00222",
        "page": 2,
        "rect": (145, 690, 190, 722),
        "label": "自动释放功能",
        "english": "Automatic tripping function",
        "type": "功能限定符号",
        "definition": "表示器件可由内置或关联的脱扣机构自动释放或脱扣。",
        "aliases": ["自动脱扣", "释放", "automatic tripping"],
    },
    {
        "code": "S00223",
        "page": 3,
        "rect": (145, 285, 190, 318),
        "label": "位置开关功能",
        "english": "Position switch function",
        "type": "功能限定符号",
        "definition": "表示开关由机械位置或行程触发。",
        "aliases": ["位置开关", "行程开关", "limit switch", "position switch"],
    },
    {
        "code": "S00226",
        "page": 3,
        "rect": (145, 540, 190, 581),
        "label": "开关的正向动作",
        "english": "Positive operation of a switch",
        "type": "功能限定符号",
        "definition": "表示操作件与触点之间采用正向机械作用实现规定的开关动作。",
        "aliases": ["正向动作", "positive operation"],
    },
    {
        "code": "S00227",
        "page": 4,
        "rect": (140, 150, 195, 225),
        "label": "动合触点，一般符号；开关，一般符号",
        "english": "Make contact, general symbol; Switch, general symbol",
        "type": "触点与开关",
        "definition": "未动作时断开、动作时闭合的动合触点或开关的一般表示。",
        "aliases": ["动合触点", "常开触点", "NO contact", "make contact"],
    },
    {
        "code": "S00229",
        "page": 4,
        "rect": (140, 525, 195, 590),
        "label": "动断触点",
        "english": "Break contact",
        "type": "触点与开关",
        "definition": "未动作时闭合、动作时断开的动断触点。",
        "aliases": ["常闭触点", "NC contact", "break contact"],
    },
    {
        "code": "S00230",
        "page": 5,
        "rect": (140, 150, 195, 221),
        "label": "先断后合的转换触点",
        "english": "Change-over break before make contact",
        "type": "转换触点",
        "definition": "转换过程中先断开原触点，随后闭合另一触点。",
        "aliases": ["先断后合", "break before make", "change-over contact"],
    },
    {
        "code": "S00231",
        "page": 5,
        "rect": (140, 440, 195, 511),
        "label": "中间断开的转换触点",
        "english": "Change-over contact with off-position",
        "type": "转换触点",
        "definition": "具有两个工作位置以及一个中间全断开位置的转换触点。",
        "aliases": ["中间断开", "off-position", "change-over contact"],
    },
    {
        "code": "S00232",
        "page": 6,
        "rect": (140, 150, 195, 222),
        "label": "先合后断的双向转换触点",
        "english": "Change-over make before break contact, both ways",
        "type": "转换触点",
        "definition": "向任一方向转换时，先闭合目标触点，再断开原触点。",
        "aliases": ["先合后断", "make before break", "change-over contact"],
    },
    {
        "code": "S00233",
        "page": 6,
        "rect": (140, 465, 195, 534),
        "label": "先合后断的双向转换触点（形式2）",
        "english": "Change-over make before break contact, both ways",
        "type": "转换触点",
        "definition": "先合后断双向转换触点的另一种图形形式。",
        "aliases": ["先合后断", "make before break", "change-over contact"],
    },
    {
        "code": "S00234",
        "page": 7,
        "rect": (140, 150, 195, 218),
        "label": "双动合触点",
        "english": "Contact with two makes",
        "type": "多触点组合",
        "definition": "同一操作机构驱动两个动合触点同时动作。",
        "aliases": ["两个动合触点", "two makes"],
    },
    {
        "code": "S00235",
        "page": 7,
        "rect": (140, 420, 195, 488),
        "label": "双动断触点",
        "english": "Contact with two breaks",
        "type": "多触点组合",
        "definition": "同一操作机构驱动两个动断触点同时动作。",
        "aliases": ["两个动断触点", "two breaks"],
    },
    {
        "code": "S00236",
        "page": 7,
        "rect": (140, 680, 195, 754),
        "label": "联合时的过渡动合触点",
        "english": "Passing make contact when actuated",
        "type": "过渡触点",
        "definition": "操作机构动作过程中短暂闭合、到达最终位置后断开的过渡动合触点。",
        "aliases": ["动作时过渡触点", "passing make contact when actuated"],
    },
    {
        "code": "S00237",
        "page": 8,
        "rect": (140, 300, 195, 370),
        "label": "释放时的过渡动合触点",
        "english": "Passing make contact when released",
        "type": "过渡触点",
        "definition": "操作机构释放过程中短暂闭合的过渡动合触点。",
        "aliases": ["释放时过渡触点", "passing make contact when released"],
    },
    {
        "code": "S00238",
        "page": 8,
        "rect": (140, 590, 195, 660),
        "label": "过渡动合触点",
        "english": "Passing make contact",
        "type": "过渡触点",
        "definition": "在转换行程中的限定阶段短暂闭合的动合触点。",
        "aliases": ["过渡触点", "passing make contact"],
    },
    {
        "code": "S00239",
        "page": 9,
        "rect": (140, 195, 195, 265),
        "label": "提前闭合的动合触点",
        "english": "Make contact, early closing",
        "type": "时序触点",
        "definition": "相对于同一机构的其他触点更早闭合的动合触点。",
        "aliases": ["提前闭合", "early closing", "make contact"],
    },
    {
        "code": "S00240",
        "page": 9,
        "rect": (140, 500, 195, 576),
        "label": "滞后闭合的动合触点",
        "english": "Make contact, late closing",
        "type": "时序触点",
        "definition": "相对于同一机构的其他触点更晚闭合的动合触点。",
        "aliases": ["滞后闭合", "late closing", "make contact"],
    },
    {
        "code": "S00241",
        "page": 10,
        "rect": (140, 155, 195, 225),
        "label": "滞后断开的动断触点",
        "english": "Break contact, late opening",
        "type": "时序触点",
        "definition": "相对于同一机构的其他触点更晚断开的动断触点。",
        "aliases": ["滞后断开", "late opening", "break contact"],
    },
    {
        "code": "S00242",
        "page": 10,
        "rect": (140, 445, 195, 512),
        "label": "提前断开的动断触点",
        "english": "Break contact, early opening",
        "type": "时序触点",
        "definition": "相对于同一机构的其他触点更早断开的动断触点。",
        "aliases": ["提前断开", "early opening", "break contact"],
    },
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import cropped GB/T 4728.7-2022 symbol samples."
    )
    parser.add_argument("--pdf", required=True)
    parser.add_argument(
        "--knowledge", default="data/index/knowledge.json"
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf).resolve()
    knowledge_path = Path(args.knowledge).resolve()
    asset_dir = knowledge_path.parent / "assets" / "components"
    asset_dir.mkdir(parents=True, exist_ok=True)

    document = fitz.open(pdf_path)
    payload = json.loads(knowledge_path.read_text(encoding="utf-8"))
    imported_ids = {
        f"gbt47287-{item['code'].lower()}" for item in SYMBOLS
    }
    components = [
        item
        for item in payload.get("components", [])
        if item.get("id") not in imported_ids
    ]

    for item in SYMBOLS:
        component_id = f"gbt47287-{item['code'].lower()}"
        image_path = asset_dir / f"{component_id}.png"
        _render_symbol(
            document[item["page"] - 1],
            fitz.Rect(*item["rect"]),
            image_path,
        )
        dhash, histogram = image_features(image_path)
        components.append(
            {
                "id": component_id,
                "label": item["label"],
                "image_path": image_path.relative_to(
                    knowledge_path.parent
                ).as_posix(),
                "component_type": item["type"],
                "model": item["code"],
                "definition": item["definition"],
                "standards": ["GB/T 4728.7-2022", "IEC 60617"],
                "aliases": [
                    item["code"],
                    item["english"],
                    *item["aliases"],
                ],
                "circuit_types": [],
                "notes": (
                    "内部使用的标准页面裁剪样本；保留原符号点阵边界，"
                    "元数据为识别用途的功能性归纳。"
                ),
                "source": (
                    f"{pdf_path.name}，第 {item['page']} 页，"
                    f"标准符号编号 {item['code']}"
                ),
                "dhash": dhash,
                "color_histogram": histogram,
            }
        )

    payload["components"] = components
    knowledge_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "knowledge": str(knowledge_path),
                "imported": len(SYMBOLS),
                "component_count": len(components),
                "asset_dir": str(asset_dir),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def _render_symbol(
    page: fitz.Page,
    rect: fitz.Rect,
    output: Path,
) -> None:
    pixmap = page.get_pixmap(
        matrix=fitz.Matrix(4, 4),
        clip=rect,
        alpha=False,
    )
    image = Image.frombytes(
        "RGB",
        (pixmap.width, pixmap.height),
        pixmap.samples,
    )
    grayscale = image.convert("L")
    content = grayscale.point(lambda value: 255 if value < 245 else 0)
    bbox = content.getbbox()
    if bbox is None:
        raise ValueError(f"No symbol pixels found in crop {rect}.")
    image = image.crop(bbox)
    image = ImageOps.expand(image, border=20, fill="white")
    image.save(output, optimize=True)


if __name__ == "__main__":
    main()
