from __future__ import annotations

import base64
import hashlib
import io
import json
import mimetypes
import random
import socket
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from .config import Settings


class VisionLanguageModel(Protocol):
    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        images: list[Path],
    ) -> dict[str, Any]: ...


class OpenAICompatibleModel:
    def __init__(self, settings: Settings) -> None:
        if not settings.api_key or not settings.model:
            raise ValueError(
                "RAG_LLM_API_KEY and RAG_LLM_MODEL are required."
            )
        self.settings = settings
        self.model_requests = 0
        self.cache_hits = 0

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        images: list[Path],
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [
            {"type": "text", "text": user_prompt}
        ]
        for image in images:
            mime = mimetypes.guess_type(image.name)[0] or "image/png"
            encoded = base64.b64encode(image.read_bytes()).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{mime};base64,{encoded}",
                        "detail": "high",
                    },
                }
            )

        payload = {
            "model": self.settings.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
            ],
        }
        cache_key = _request_cache_key(payload)
        cached = self._read_cache(cache_key)
        if cached is not None:
            self.cache_hits += 1
            return _parse_model_json(cached)
        request = urllib.request.Request(
            self.settings.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.settings.api_key}",
                "Content-Type": "application/json",
                "Connection": "close",
                "User-Agent": "electrical-drawing-rag/0.1",
            },
            method="POST",
        )
        self.model_requests += 1
        raw = self._send_with_retry(request)
        parsed = _parse_model_json(raw)
        self._write_cache(cache_key, parsed)
        return parsed

    def _send_with_retry(
        self, request: urllib.request.Request
    ) -> dict[str, Any]:
        attempts = max(1, self.settings.http_retries + 1)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                response = urllib.request.urlopen(
                    request, timeout=self.settings.request_timeout
                )
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                if exc.code not in {408, 409, 429, 500, 502, 503, 504}:
                    raise RuntimeError(
                        f"Model API error {exc.code}: {detail}"
                    ) from exc
                last_error = RuntimeError(
                    f"Model API transient error {exc.code}: {detail}"
                )
            except (
                urllib.error.URLError,
                ssl.SSLError,
                TimeoutError,
                ConnectionError,
                socket.timeout,
            ) as exc:
                last_error = exc
            else:
                try:
                    with response:
                        body = response.read()
                    return json.loads(body)
                except (
                    ssl.SSLError,
                    TimeoutError,
                    ConnectionError,
                    socket.timeout,
                    json.JSONDecodeError,
                ) as exc:
                    raise RuntimeError(
                        "Model response started but could not be read completely. "
                        "The provider may already have charged this request, so it "
                        "was not retried automatically. Re-run the command; any "
                        "previously completed stage will be loaded from cache. "
                        f"Original error: {exc}"
                    ) from exc

            if attempt < attempts:
                delay = min(8.0, 0.8 * (2 ** (attempt - 1)))
                delay += random.uniform(0.0, 0.35)
                time.sleep(delay)

        raise RuntimeError(
            f"Model request failed after {attempts} attempts: {last_error}"
        ) from last_error

    def _read_cache(self, cache_key: str) -> dict[str, Any] | None:
        path = self._cache_path(cache_key)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _write_cache(self, cache_key: str, payload: dict[str, Any]) -> None:
        path = self._cache_path(cache_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(path)

    def _cache_path(self, cache_key: str) -> Path:
        directory = Path(self.settings.response_cache_dir).expanduser()
        return directory / f"{cache_key}.json"


def _strip_json_fence(text: str) -> str:
    stripped = text.lstrip("\ufeff").strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines)
    return stripped.strip()


def _parse_model_json(payload: dict[str, Any]) -> dict[str, Any]:
    if "choices" not in payload:
        return payload

    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("模型响应中缺少 choices，无法读取结构化结果。")

    choice = choices[0] if isinstance(choices[0], dict) else {}
    message = choice.get("message")
    message = message if isinstance(message, dict) else {}
    candidates = [
        _content_to_text(message.get("content")),
        _content_to_text(message.get("output_text")),
        _content_to_text(payload.get("output_text")),
        _content_to_text(choice.get("text")),
        _content_to_text(message.get("reasoning_content")),
    ]
    content_text = next((text for text in candidates if text.strip()), "")
    finish_reason = choice.get("finish_reason") or "unknown"
    if not content_text:
        usage = payload.get("usage")
        usage_text = (
            f"，usage={json.dumps(usage, ensure_ascii=False)}"
            if isinstance(usage, dict)
            else ""
        )
        raise RuntimeError(
            "模型接口返回成功，但结果内容为空"
            f"（finish_reason={finish_reason}{usage_text}）。"
            "请检查模型是否支持视觉输入和 JSON 输出，或减少图纸页数/参考图片数量。"
        )

    stripped = _strip_json_fence(content_text)
    parse_error: json.JSONDecodeError | None = None
    candidates_to_parse = [stripped]
    for opening, closing in (("{", "}"), ("[", "]")):
        start = stripped.find(opening)
        end = stripped.rfind(closing)
        if start >= 0 and end > start:
            fragment = stripped[start : end + 1]
            if fragment not in candidates_to_parse:
                candidates_to_parse.append(fragment)

    for candidate in candidates_to_parse:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            parse_error = exc
            continue
        if not isinstance(parsed, dict):
            raise RuntimeError(
                "模型返回了有效 JSON，但顶层不是对象，无法作为抽取结果使用。"
            )
        return parsed

    preview = " ".join(stripped.split())[:320]
    raise RuntimeError(
        "模型返回内容不是有效 JSON"
        f"（finish_reason={finish_reason}，响应开头={preview!r}）。"
    ) from parse_error


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            text = item.get("text") or item.get("output_text")
            if isinstance(text, str):
                parts.append(text)
    return "\n".join(parts)


def _request_cache_key(payload: dict[str, Any]) -> str:
    normalized = _normalize_payload_for_cache(payload)
    serialized = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _normalize_payload_for_cache(value: Any) -> Any:
    if isinstance(value, dict):
        if value.get("type") == "image_url":
            image_url = value.get("image_url", {}).get("url", "")
            return {
                "type": "image_url",
                "image_hash": _image_data_hash(image_url),
                "detail": value.get("image_url", {}).get("detail", ""),
            }
        return {
            key: _normalize_payload_for_cache(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_normalize_payload_for_cache(item) for item in value]
    return value


def _image_data_hash(data_url: str) -> str:
    try:
        _header, encoded = data_url.split(",", 1)
        binary = base64.b64decode(encoded)
        with Image.open(io.BytesIO(binary)) as image:
            normalized = image.convert("RGB")
            digest = hashlib.sha256()
            digest.update(f"{normalized.width}x{normalized.height}".encode())
            digest.update(normalized.tobytes())
            return digest.hexdigest()
    except Exception:
        return hashlib.sha256(data_url.encode("utf-8")).hexdigest()
