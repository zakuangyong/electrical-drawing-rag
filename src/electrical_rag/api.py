from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path

try:
    from fastapi import FastAPI, File, Form, HTTPException, UploadFile
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
except ImportError as exc:
    raise RuntimeError(
        "API dependencies are missing. Install with: pip install -e .[api]"
    ) from exc

from .config import Settings
from .knowledge_base import KnowledgeBase
from .pipeline import RagPipeline
from .skills import public_skill_catalog

app = FastAPI(title="Electrical Drawing RAG", version="0.1.0")
STATIC_DIR = Path(__file__).with_name("static")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_KNOWLEDGE = PROJECT_ROOT / "data" / "index" / "knowledge.json"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/config")
def config() -> dict:
    settings = Settings.from_env()
    return {
        "provider": settings.provider,
        "base_url": settings.base_url,
        "model": settings.model,
        "api_key_configured": bool(settings.api_key),
        "render_dpi": settings.render_dpi,
        "max_pages": settings.max_pages,
        "http_retries": settings.http_retries,
        "knowledge_path": str(DEFAULT_KNOWLEDGE),
        "knowledge_exists": DEFAULT_KNOWLEDGE.is_file(),
    }


@app.get("/api/knowledge")
def knowledge() -> dict:
    if not DEFAULT_KNOWLEDGE.is_file():
        raise HTTPException(status_code=404, detail="默认知识库不存在")
    knowledge_base = KnowledgeBase.load(DEFAULT_KNOWLEDGE)
    return {
        "circuit_count": len(knowledge_base.circuits),
        "attribute_count": sum(
            len(circuit.attributes)
            for circuit in knowledge_base.circuits.values()
        ),
        "component_count": len(knowledge_base.components),
        "component_labels": sorted(
            {component.label for component in knowledge_base.components}
        ),
    }


@app.get("/api/skills")
def skills() -> dict[str, object]:
    return public_skill_catalog()


@app.post("/analyze")
def analyze(
    drawing: UploadFile | None = File(None),
    pdf: UploadFile | None = File(None),
    provider: str | None = Form(None),
    knowledge_path: str | None = Form(None),
    force_refresh: bool = Form(False),
    selected_skills: str | None = Form(None),
) -> dict:
    upload = drawing or pdf
    if upload is None or not upload.filename:
        raise HTTPException(status_code=400, detail="请上传图纸文件")
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in {".pdf", ".png"}:
        raise HTTPException(
            status_code=400, detail="仅支持 PDF 或 PNG 格式的图纸"
        )
    source = Path(knowledge_path).expanduser() if knowledge_path else DEFAULT_KNOWLEDGE
    if not source.is_file():
        raise HTTPException(status_code=404, detail=f"知识库不存在: {source}")

    with tempfile.TemporaryDirectory(prefix="electrical-rag-api-") as temp:
        input_path = Path(temp) / Path(upload.filename).name
        with input_path.open("wb") as output:
            shutil.copyfileobj(upload.file, output)
        knowledge_base = (
            KnowledgeBase.from_xlsx(source)
            if source.suffix.lower() == ".xlsx"
            else KnowledgeBase.load(source)
        )
        settings = Settings.from_env()
        if provider:
            settings.provider = provider
        if force_refresh:
            settings.response_cache_dir = str(Path(temp) / "model-cache")
        started = time.perf_counter()
        try:
            pipeline = RagPipeline(knowledge_base, settings)
            requested_skills = _parse_selected_skills(selected_skills)
            result = pipeline.analyze(
                input_path,
                selected_skills=requested_skills,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        payload = result.to_dict()
        payload["meta"] = {
            "elapsed_seconds": round(time.perf_counter() - started, 2),
            "provider": settings.provider,
            "model": settings.model if settings.provider != "heuristic" else "",
            "knowledge_path": str(source),
            "model_requests": int(
                getattr(pipeline.model, "model_requests", 0)
            ),
            "cache_hits": int(getattr(pipeline.model, "cache_hits", 0)),
            "requested_skills": result.requested_skills,
            "executed_skills": [
                item["name"] for item in result.skill_trace
            ],
        }
        return payload


def _parse_selected_skills(value: str | None) -> list[str] | None:
    if value is None or not value.strip():
        return None
    stripped = value.strip()
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list):
            raise ValueError("selected_skills 必须是字符串数组。")
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip() for item in stripped.split(",") if item.strip()]
