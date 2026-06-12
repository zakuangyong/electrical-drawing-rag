from __future__ import annotations

from pathlib import Path
from typing import Protocol

from PIL import Image, ImageOps

from ..pdf_parser import ParsedDocument, ParsedPage
from ..pdf_parser import PdfParser
from .base import SkillContext


class OcrEngine(Protocol):
    def extract_text(self, image_path: Path) -> str: ...


class DrawingParseSkill:
    name = "drawing-parse"

    def run(self, context: SkillContext) -> dict[str, int | str]:
        suffix = context.input_path.suffix.lower()
        if suffix == ".pdf":
            document = PdfParser(
                render_dpi=context.settings.render_dpi,
                max_pages=context.settings.max_pages,
            ).parse(
                context.input_path,
                context.work_dir,
                render=context.render,
            )
            source_format = "pdf"
        elif suffix == ".png":
            document = self._parse_png(context.input_path, context.work_dir)
            source_format = "png"
        else:
            raise ValueError("仅支持 PDF 或 PNG 格式的图纸。")

        context.document = document
        context.images = [
            page.image_path
            for page in document.pages
            if page.image_path is not None
        ]
        return {
            "source_format": source_format,
            "pages": len(document.pages),
            "rendered_images": len(context.images),
        }

    def _parse_png(
        self, image_path: Path, work_dir: Path
    ) -> ParsedDocument:
        output_dir = work_dir / "pages"
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / "page-1.png"
        try:
            with Image.open(image_path) as source:
                ImageOps.exif_transpose(source).convert("RGB").save(output)
        except OSError as exc:
            raise ValueError(f"无法读取 PNG 图纸: {exc}") from exc
        return ParsedDocument(
            path=image_path,
            pages=[ParsedPage(number=1, text="", image_path=output)],
        )


# Backward-compatible import for integrations that used the old class name.
PdfParseSkill = DrawingParseSkill


class OcrSkill:
    name = "ocr"

    def __init__(self, engine: OcrEngine | None = None) -> None:
        self.engine = engine

    def run(self, context: SkillContext) -> dict[str, int | str]:
        if context.document is None:
            raise RuntimeError("OCR 技能需要先执行图纸解析技能。")

        missing_pages = [
            page for page in context.document.pages if not page.text.strip()
        ]
        if not missing_pages:
            return {"mode": "document-text-layer", "ocr_pages": 0}

        if self.engine is None:
            fallback = (
                "将由视觉模型直接识别页面。"
                if context.model
                else "离线规则无法识别这些页面中的文字。"
            )
            context.warnings.append(
                f"{len(missing_pages)} 页没有可提取文本，当前未配置 OCR 引擎，"
                + fallback
            )
            return {
                "mode": (
                    "vision-fallback"
                    if context.model
                    else "unavailable"
                ),
                "ocr_pages": 0,
            }

        completed = 0
        for page in missing_pages:
            if page.image_path is None:
                continue
            page.text = self.engine.extract_text(page.image_path).strip()
            completed += 1
        return {"mode": type(self.engine).__name__, "ocr_pages": completed}
