from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class Settings:
    provider: str = "heuristic"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = ""
    render_dpi: int = 220
    max_pages: int = 12
    request_timeout: int = 180
    http_retries: int = 6
    response_cache_dir: str = "data/cache/model"
    component_reference_limit: int = 6

    @classmethod
    def from_env(
        cls, dotenv_path: str | Path | None = None
    ) -> "Settings":
        load_dotenv(dotenv_path)
        return cls(
            provider=os.getenv("RAG_LLM_PROVIDER", "heuristic"),
            base_url=os.getenv("RAG_LLM_BASE_URL", "https://api.openai.com/v1"),
            api_key=os.getenv("RAG_LLM_API_KEY", ""),
            model=os.getenv("RAG_LLM_MODEL", ""),
            render_dpi=int(os.getenv("RAG_RENDER_DPI", "220")),
            max_pages=int(os.getenv("RAG_MAX_PAGES", "12")),
            request_timeout=int(os.getenv("RAG_REQUEST_TIMEOUT", "180")),
            http_retries=int(os.getenv("RAG_HTTP_RETRIES", "6")),
            response_cache_dir=os.getenv(
                "RAG_RESPONSE_CACHE_DIR", "data/cache/model"
            ),
            component_reference_limit=int(
                os.getenv("RAG_COMPONENT_REFERENCE_LIMIT", "6")
            ),
        )


def load_dotenv(path: str | Path | None = None) -> Path | None:
    dotenv = _resolve_dotenv(path)
    if dotenv is None:
        return None
    for key, value in _parse_dotenv(dotenv).items():
        os.environ.setdefault(key, value)
    return dotenv


def _resolve_dotenv(path: str | Path | None) -> Path | None:
    if path:
        target = Path(path).expanduser().resolve()
        if not target.is_file():
            raise FileNotFoundError(f".env file not found: {target}")
        return target

    current = Path.cwd().resolve()
    for directory in (current, *current.parents):
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate

    project_candidate = Path(__file__).resolve().parents[2] / ".env"
    if project_candidate.is_file():
        return project_candidate
    return None


def _parse_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(
                f"Invalid .env line {line_number} in {path}: missing '='."
            )
        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum():
            raise ValueError(
                f"Invalid .env key on line {line_number} in {path}."
            )
        values[key] = _parse_dotenv_value(raw_value.strip())
    return values


def _parse_dotenv_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        quote = value[0]
        value = value[1:-1]
        if quote == '"':
            value = (
                value.replace(r"\n", "\n")
                .replace(r"\t", "\t")
                .replace(r"\"", '"')
                .replace(r"\\", "\\")
            )
        return value
    comment_index = value.find(" #")
    if comment_index >= 0:
        value = value[:comment_index]
    return value.strip()
