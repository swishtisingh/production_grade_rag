"""PDF collector with content validation."""

from __future__ import annotations

import httpx
import structlog

from knowledge_base.collection.http_fetcher import HttpDownloader
from knowledge_base.core.exceptions import CollectionError
from knowledge_base.core.hashing import sha256_bytes
from knowledge_base.core.models import AdapterType, FetchResult, Source

logger = structlog.get_logger(__name__)


class PdfFetcher:
    """Collect PDF sources using the shared HTTP downloader."""

    def __init__(self, downloader: HttpDownloader) -> None:
        self._downloader = downloader

    def collect(self, source: Source) -> FetchResult:
        """Fetch a PDF and verify that the response is really a PDF."""
        if source.adapter is not AdapterType.PDF:
            raise ValueError(f"PdfFetcher cannot collect adapter '{source.adapter}'")
        if source.url is None:
            raise ValueError(f"Source '{source.id}' has no URL")

        requested_url = str(source.url)
        try:
            response = self._downloader.download(requested_url)
            if not response.content.startswith(b"%PDF-"):
                raise CollectionError(
                    f"Source '{source.id}' did not return PDF content "
                    f"(content-type={response.content_type!r})"
                )
            return FetchResult(
                source_id=source.id,
                requested_url=response.requested_url,
                final_url=response.final_url,
                status_code=response.status_code,
                content_type=response.content_type,
                content=response.content,
                content_hash=sha256_bytes(response.content),
            )
        except (CollectionError, httpx.HTTPError) as exc:
            logger.warning("source_collection_failed", source_id=source.id, error=str(exc))
            return FetchResult(
                source_id=source.id,
                requested_url=source.url,
                error=str(exc),
            )
