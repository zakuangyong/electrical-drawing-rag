from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass(slots=True)
class ParsedPage:
    number: int
    text: str
    image_path: Path | None = None


@dataclass(slots=True)
class ParsedDocument:
    path: Path
    pages: list[ParsedPage]

    @property
    def text(self) -> str:
        return "\n\n".join(
            f"===== PAGE {page.number} =====\n{page.text}" for page in self.pages
        )


class PdfParser:
    def __init__(self, render_dpi: int = 220, max_pages: int = 12) -> None:
        self.render_dpi = render_dpi
        self.max_pages = max_pages

    def parse(
        self,
        pdf_path: str | Path,
        work_dir: str | Path,
        render: bool = True,
    ) -> ParsedDocument:
        path = Path(pdf_path)
        reader = PdfReader(path)
        page_count = min(len(reader.pages), self.max_pages)
        pages = [
            ParsedPage(
                number=index + 1,
                text=reader.pages[index].extract_text() or "",
            )
            for index in range(page_count)
        ]
        if render:
            self._render(path, Path(work_dir), pages)
        return ParsedDocument(path=path, pages=pages)

    def _render(
        self, pdf_path: Path, work_dir: Path, pages: list[ParsedPage]
    ) -> None:
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError(
                "PDF image rendering requires PyMuPDF. "
                "Install the project dependencies or use --no-render."
            ) from exc

        output_dir = work_dir / "pages"
        output_dir.mkdir(parents=True, exist_ok=True)
        document = fitz.open(pdf_path)
        zoom = self.render_dpi / 72
        matrix = fitz.Matrix(zoom, zoom)
        for parsed_page in pages:
            output = output_dir / f"page-{parsed_page.number}.png"
            document[parsed_page.number - 1].get_pixmap(
                matrix=matrix, alpha=False
            ).save(output)
            parsed_page.image_path = output

