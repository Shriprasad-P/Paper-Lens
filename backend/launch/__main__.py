"""Command line for the launch gallery. Run from the repository root: python -m backend.launch --help"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from pydantic import BaseModel

from ..app.ai.provider import AIProviderError
from .export import ExportBlocked, export_example, export_paper
from .pipeline import PAPERS, build_draft, check_draft, ensure_two_models, failing_claims, launch_provider, load_checks, load_draft
from .review import approve, write_review
from .snapshot import open_snapshot

ROOT = Path("launch/papers")
SITE_CONTENT = Path("site/content")
EXAMPLE = Path("backend/app/explain/examples/attention.json")


class _Ping(BaseModel):
    ok: bool


async def _ping() -> None:
    for role in ("writer", "checker"):
        provider = launch_provider(role, os.environ)
        try:
            await provider.generate_structured('Reply with the JSON {"ok": true}.', _Ping)
        except AIProviderError as exc:
            raise SystemExit(f"{role} {provider.model}: {exc.code}") from exc
        print(f"{role} {provider.model}: OK")


def _report(slug: str) -> None:
    draft = load_draft(slug, ROOT)
    failing = failing_claims(draft, load_checks(draft, ROOT))
    print(f"{slug}: {len(draft.chapters)} of 7 chapters written, {len(draft.chapters) - len(failing)} fully supported.")
    for chapter_id, texts in failing.items():
        print(f"  {chapter_id}: {len(texts)} to fix")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m backend.launch", description="Prepare the public paper gallery.")
    parser.add_argument("--database-url", default="sqlite:///./paperlens.db")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("ping", help="send one tiny request to each model")
    for name, text in (
        ("draft", "write and check a paper; resumes if interrupted"),
        ("check", "re-check edited sentences"),
        ("review", "build the review sheet"),
        ("example", "write the page the app shows on first use"),
        ("export", "write the site data, if everything is supported and approved"),
    ):
        commands.add_parser(name, help=text).add_argument("slug", choices=PAPERS)
    approval = commands.add_parser("approve", help="approve one chapter you have read")
    approval.add_argument("slug", choices=PAPERS)
    approval.add_argument("chapter_id")
    approval.add_argument("--by", required=True, metavar="NAME")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    if args.command in {"ping", "draft", "check"}:
        ensure_two_models(os.environ)
    try:
        if args.command == "ping":
            asyncio.run(_ping())
        elif args.command == "draft":
            writer, checker = launch_provider("writer", os.environ), launch_provider("checker", os.environ)
            asyncio.run(build_draft(args.slug, open_snapshot(args.database_url), writer, checker, ROOT))
            _report(args.slug)
        elif args.command == "check":
            checker = launch_provider("checker", os.environ)
            asyncio.run(check_draft(args.slug, open_snapshot(args.database_url), checker, ROOT))
            _report(args.slug)
        elif args.command == "review":
            print(write_review(args.slug, open_snapshot(args.database_url), ROOT))
        elif args.command == "approve":
            approve(args.slug, args.chapter_id, args.by, ROOT)
            print(f"{args.chapter_id} approved by {args.by}.")
        elif args.command == "example":
            print(export_example(args.slug, open_snapshot(args.database_url), ROOT, EXAMPLE))
        elif args.command == "export":
            print(export_paper(args.slug, open_snapshot(args.database_url), ROOT, SITE_CONTENT / f"{args.slug}.json"))
            if args.slug == "attention":
                print(export_example(args.slug, open_snapshot(args.database_url), ROOT, EXAMPLE))  # The app then names the reviewer too.
    except ExportBlocked as exc:
        raise SystemExit("Not ready to publish:\n- " + "\n- ".join(exc.reasons)) from exc
    except AIProviderError as exc:
        raise SystemExit(f"Stopped: {exc} Work so far is saved; run the same command to continue.") from exc


if __name__ == "__main__":
    main()
