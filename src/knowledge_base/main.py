"""Command-line entrypoint for the knowledge base builder."""

from __future__ import annotations

import argparse
from pathlib import Path

from knowledge_base.core.exceptions import KnowledgeBaseError
from knowledge_base.pipeline.build import BuildSummary, build_raw_knowledge_base


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kb-build",
        description="Collect registered sources into the raw knowledge base.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/knowledge_base.yaml"),
        help="Path to the KB builder YAML configuration.",
    )
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Collect only this source ID. Repeat for multiple sources.",
    )
    return parser


def main() -> None:
    """Run collection and report a concise summary."""
    args = _parser().parse_args()
    try:
        summary = build_raw_knowledge_base(
            args.config,
            source_ids=set(args.source) or None,
        )
    except (KnowledgeBaseError, ValueError) as exc:
        raise SystemExit(f"Knowledge base build could not start: {exc}") from exc

    _print_summary(summary)
    if summary.failed:
        raise SystemExit(1)


def _print_summary(summary: BuildSummary) -> None:
    for outcome in summary.outcomes:
        change = "changed" if outcome.changed else "unchanged"
        detail = f" — {outcome.message}" if outcome.message else ""
        print(f"[{outcome.status.upper()}] {outcome.source_id} ({change}){detail}")
    print(
        "\nBuild complete: "
        f"{summary.succeeded} succeeded, "
        f"{summary.failed} failed, "
        f"{summary.skipped} skipped, "
        f"{summary.changed} changed."
    )


if __name__ == "__main__":
    main()
