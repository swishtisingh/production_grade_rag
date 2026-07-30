"""Collection-stage orchestration for the raw knowledge base."""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx
import structlog

from knowledge_base.collection.http_fetcher import HttpDownloader, HttpFetcher
from knowledge_base.collection.pdf_fetcher import PdfFetcher
from knowledge_base.collection.rate_limiter import RateLimiter
from knowledge_base.core.config import (
    DEFAULT_CONFIG_PATH,
    KnowledgeBaseConfig,
    SourceRegistry,
    load_settings,
)
from knowledge_base.core.hashing import sha256_bytes
from knowledge_base.core.models import AdapterType, FetchResult, Source
from knowledge_base.versioning.store import RawArtifactStore

logger = structlog.get_logger(__name__)
_WEB_ADAPTERS = {AdapterType.HTTP, AdapterType.LLMS_TXT, AdapterType.SITEMAP}


@dataclass(frozen=True, slots=True)
class BuildOutcome:
    """Collection outcome for one registry source."""

    source_id: str
    status: Literal["success", "failed", "skipped"]
    changed: bool = False
    message: str | None = None


@dataclass(frozen=True, slots=True)
class BuildSummary:
    """Aggregate result returned by one collection run."""

    outcomes: tuple[BuildOutcome, ...]

    @property
    def succeeded(self) -> int:
        return sum(outcome.status == "success" for outcome in self.outcomes)

    @property
    def failed(self) -> int:
        return sum(outcome.status == "failed" for outcome in self.outcomes)

    @property
    def skipped(self) -> int:
        return sum(outcome.status == "skipped" for outcome in self.outcomes)

    @property
    def changed(self) -> int:
        return sum(outcome.changed for outcome in self.outcomes)


def build_raw_knowledge_base(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    source_ids: set[str] | None = None,
) -> BuildSummary:
    """Collect selected enabled sources and persist raw artifacts."""
    config, registry = load_settings(config_path)
    sources = _select_sources(registry, source_ids)
    store = RawArtifactStore(config.paths.raw)
    limiter = RateLimiter(config.collection.rate_limit_requests_per_second)

    headers = {
        "User-Agent": config.collection.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain,*/*;q=0.8",
    }
    timeout = httpx.Timeout(config.collection.request_timeout_seconds)
    limits = httpx.Limits(max_connections=5, max_keepalive_connections=2)

    outcomes: list[BuildOutcome] = []
    with httpx.Client(
        headers=headers,
        timeout=timeout,
        limits=limits,
        follow_redirects=True,
    ) as client:
        downloader = HttpDownloader(client, config.collection, limiter)
        http_fetcher = HttpFetcher(downloader, config.collection)
        pdf_fetcher = PdfFetcher(downloader)

        for source in sources:
            outcome = _collect_one(
                source,
                config,
                store,
                http_fetcher=http_fetcher,
                pdf_fetcher=pdf_fetcher,
            )
            outcomes.append(outcome)
            logger.info(
                "source_build_complete",
                source_id=outcome.source_id,
                status=outcome.status,
                changed=outcome.changed,
                message=outcome.message,
            )

    return BuildSummary(tuple(outcomes))


def _collect_one(
    source: Source,
    config: KnowledgeBaseConfig,
    store: RawArtifactStore,
    *,
    http_fetcher: HttpFetcher,
    pdf_fetcher: PdfFetcher,
) -> BuildOutcome:
    try:
        if source.adapter in _WEB_ADAPTERS:
            result = http_fetcher.collect(source)
        elif source.adapter is AdapterType.PDF:
            result = pdf_fetcher.collect(source)
        elif source.adapter is AdapterType.LOCAL:
            result = _collect_local(source)
        else:
            return BuildOutcome(
                source_id=source.id,
                status="skipped",
                message=f"Adapter '{source.adapter}' is not implemented yet",
            )

        manifest = store.save(source, result)
        if manifest.status == "failed":
            return BuildOutcome(
                source_id=source.id,
                status="failed",
                message=manifest.error,
            )
        return BuildOutcome(
            source_id=source.id,
            status="success",
            changed=manifest.changed,
            message=str(config.paths.raw / source.id / (manifest.artifact_path or "")),
        )
    except Exception as exc:
        logger.exception("source_build_failed", source_id=source.id, error=str(exc))
        return BuildOutcome(source_id=source.id, status="failed", message=str(exc))


def _collect_local(source: Source) -> FetchResult:
    if source.path is None:
        return FetchResult(source_id=source.id, error="Local source has no path")
    try:
        content = source.path.read_bytes()
    except OSError as exc:
        return FetchResult(
            source_id=source.id,
            error=f"Unable to read local source '{source.path}': {exc}",
        )
    content_type = mimetypes.guess_type(source.path.name)[0] or "application/octet-stream"
    return FetchResult(
        source_id=source.id,
        content_type=content_type,
        content=content,
        content_hash=sha256_bytes(content),
    )


def _select_sources(registry: SourceRegistry, source_ids: set[str] | None) -> tuple[Source, ...]:
    enabled = registry.enabled_sources
    if not source_ids:
        return enabled
    known_ids = {source.id for source in registry.sources}
    unknown = sorted(source_ids - known_ids)
    if unknown:
        raise ValueError(f"Unknown source ids: {', '.join(unknown)}")
    return tuple(source for source in enabled if source.id in source_ids)
