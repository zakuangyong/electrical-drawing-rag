from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Settings
from .knowledge_base import KnowledgeBase
from .pipeline import RagPipeline


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    try:
        if args.command == "build-kb":
            knowledge_base = KnowledgeBase.from_xlsx(args.xlsx)
            knowledge_base.save(args.output)
            print(
                json.dumps(
                    {
                        "output": str(Path(args.output).resolve()),
                        "circuit_count": len(knowledge_base.circuits),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        if args.command == "analyze":
            settings = Settings.from_env(args.env_file)
            if args.provider:
                settings.provider = args.provider
            knowledge_base = _load_knowledge_base(args.knowledge)
            result = RagPipeline(knowledge_base, settings).analyze(
                args.input,
                work_dir=args.work_dir,
                render=not args.no_render,
                selected_skills=_split_values(args.skills) or None,
            )
            output = json.dumps(
                result.to_dict(), ensure_ascii=False, indent=2
            )
            if args.output:
                target = Path(args.output)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(output, encoding="utf-8")
            print(output)
            return

        if args.command == "show-config":
            settings = Settings.from_env(args.env_file)
            print(
                json.dumps(
                    {
                        "provider": settings.provider,
                        "base_url": settings.base_url,
                        "model": settings.model,
                        "api_key_configured": bool(settings.api_key),
                        "render_dpi": settings.render_dpi,
                        "max_pages": settings.max_pages,
                        "request_timeout": settings.request_timeout,
                        "http_retries": settings.http_retries,
                        "response_cache_dir": settings.response_cache_dir,
                        "component_reference_limit": (
                            settings.component_reference_limit
                        ),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        if args.command == "web":
            try:
                import uvicorn
            except ImportError as exc:
                raise RuntimeError(
                    'Web dependencies are missing. Install with: pip install -e ".[api]"'
                ) from exc
            uvicorn.run(
                "electrical_rag.api:app",
                host=args.host,
                port=args.port,
                reload=args.reload,
            )
            return

        if args.command == "add-component":
            source = Path(args.knowledge)
            if source.suffix.lower() != ".json":
                raise ValueError(
                    "Component images require a compiled JSON knowledge base."
                )
            knowledge_base = KnowledgeBase.load(source)
            sample = knowledge_base.add_component(
                image=args.image,
                label=args.label,
                component_type=args.component_type or "",
                model=args.model or "",
                definition=args.definition or "",
                standards=_split_values(args.standards),
                aliases=_split_values(args.aliases),
                circuit_types=_split_values(args.circuit_types),
                notes=args.notes or "",
                source=args.source or "",
                component_id=args.id,
            )
            knowledge_base.save(source)
            print(
                json.dumps(
                    {
                        "id": sample.id,
                        "label": sample.label,
                        "image_path": sample.image_path,
                        "knowledge": str(source.resolve()),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        if args.command == "search-components":
            knowledge_base = KnowledgeBase.load(args.knowledge)
            matches = knowledge_base.search_components(
                query=args.query or "",
                circuit_type=args.circuit_type or "",
                image=args.image,
                limit=args.limit,
            )
            print(
                json.dumps(
                    [
                        {
                            "score": round(score, 4),
                            "id": sample.id,
                            "label": sample.label,
                            "component_type": sample.component_type,
                            "model": sample.model,
                            "definition": sample.definition,
                            "standards": sample.standards,
                            "aliases": sample.aliases,
                            "circuit_types": sample.circuit_types,
                            "image_path": str(
                                knowledge_base.component_image_path(sample)
                            ),
                        }
                        for score, sample in matches
                    ],
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        parser.print_help()
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _load_knowledge_base(path: str) -> KnowledgeBase:
    source = Path(path)
    if source.suffix.lower() == ".xlsx":
        return KnowledgeBase.from_xlsx(source)
    return KnowledgeBase.load(source)


def _split_values(value: str | None) -> list[str]:
    if not value:
        return []
    return [
        item.strip()
        for item in value.replace("，", ",").split(",")
        if item.strip()
    ]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="electrical-rag",
        description="Extract constrained label-value pairs from electrical drawings.",
    )
    subparsers = parser.add_subparsers(dest="command")

    build = subparsers.add_parser("build-kb", help="Build JSON KB from XLSX.")
    build.add_argument("--xlsx", required=True)
    build.add_argument("--output", required=True)

    analyze = subparsers.add_parser(
        "analyze", help="Analyze one PDF or PNG drawing."
    )
    analyze.add_argument(
        "--input",
        "--pdf",
        dest="input",
        required=True,
        help="PDF or PNG drawing. --pdf remains available for compatibility.",
    )
    analyze.add_argument(
        "--knowledge",
        required=True,
        help="Knowledge-base XLSX or compiled JSON.",
    )
    analyze.add_argument("--output")
    analyze.add_argument("--work-dir")
    analyze.add_argument(
        "--env-file",
        help="Path to a .env file. Defaults to the nearest project .env.",
    )
    analyze.add_argument(
        "--provider",
        choices=["heuristic", "openai_compatible"],
    )
    analyze.add_argument(
        "--no-render",
        action="store_true",
        help="Skip PDF rendering; intended for offline diagnostics.",
    )
    analyze.add_argument(
        "--skills",
        help=(
            "Comma-separated public Skills: circuit-type, "
            "component-recognition, attribute-extract, label-correction."
        ),
    )

    add_component = subparsers.add_parser(
        "add-component",
        help="Add a labeled component image to a JSON knowledge base.",
    )
    add_component.add_argument("--knowledge", required=True)
    add_component.add_argument("--image", required=True)
    add_component.add_argument("--label", required=True)
    add_component.add_argument("--component-type")
    add_component.add_argument("--model")
    add_component.add_argument("--definition")
    add_component.add_argument(
        "--standards", help="Comma-separated standards or reference documents."
    )
    add_component.add_argument(
        "--aliases", help="Comma-separated aliases or drawing codes."
    )
    add_component.add_argument(
        "--circuit-types", help="Comma-separated applicable circuit types."
    )
    add_component.add_argument("--notes")
    add_component.add_argument("--source")
    add_component.add_argument("--id")

    search = subparsers.add_parser(
        "search-components",
        help="Search component samples by text and/or a query image.",
    )
    search.add_argument("--knowledge", required=True)
    search.add_argument("--query")
    search.add_argument("--image")
    search.add_argument("--circuit-type")
    search.add_argument("--limit", type=int, default=6)

    show_config = subparsers.add_parser(
        "show-config",
        help="Show effective model configuration without revealing the API key.",
    )
    show_config.add_argument(
        "--env-file",
        help="Path to a .env file. Defaults to the nearest project .env.",
    )

    web = subparsers.add_parser(
        "web",
        help="Start the local inference web interface.",
    )
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8766)
    web.add_argument("--reload", action="store_true")
    return parser


if __name__ == "__main__":
    main()
