"""HTTP collection for web pages, text indexes, and linked images."""

from __future__ import annotations

import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import httpx
import structlog
from bs4 import BeautifulSoup
from pydantic import AnyHttpUrl, TypeAdapter
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from knowledge_base.collection.rate_limiter import RateLimiter
from knowledge_base.core.config import CollectionConfig
from knowledge_base.core.exceptions import (
    CollectionError,
    ResponseTooLargeError,
    RetryableCollectionError,
)
from knowledge_base.core.hashing import sha256_bytes
from knowledge_base.core.models import AdapterType, Asset, AssetType, FetchResult, Source

logger = structlog.get_logger(__name__)
_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")
_WEB_ADAPTERS = {AdapterType.HTTP, AdapterType.LLMS_TXT, AdapterType.SITEMAP}
_HTTP_URL_ADAPTER = TypeAdapter(AnyHttpUrl)


@dataclass(frozen=True, slots=True)
class DownloadedResponse:
    """In-memory response returned by the shared downloader."""

    requested_url: AnyHttpUrl
    final_url: AnyHttpUrl
    status_code: int
    content_type: str | None
    content: bytes


class HttpDownloader:
    """Rate-limited HTTP downloader with retries and size limits."""

    def __init__(
        self,
        client: httpx.Client,
        config: CollectionConfig,
        rate_limiter: RateLimiter,
    ) -> None:
        self._client = client
        self._config = config
        self._rate_limiter = rate_limiter

    def download(self, url: str) -> DownloadedResponse:
        """Download a URL, retrying only transient failures."""
        retrying = Retrying(
            stop=stop_after_attempt(self._config.max_retries + 1),
            wait=wait_exponential(multiplier=0.5, min=0.5, max=8),
            retry=retry_if_exception_type((httpx.TransportError, RetryableCollectionError)),
            reraise=True,
        )
        for attempt in retrying:
            with attempt:
                return self._download_once(url)
        raise AssertionError("retry loop completed without a response")

    def _download_once(self, url: str) -> DownloadedResponse:
        self._rate_limiter.wait()
        with self._client.stream("GET", url) as response:
            if response.status_code == 429 or response.status_code >= 500:
                raise RetryableCollectionError(
                    f"Transient HTTP {response.status_code} while fetching '{url}'"
                )
            response.raise_for_status()
            self._validate_content_length(response, url)

            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > self._config.max_response_size_bytes:
                    raise ResponseTooLargeError(
                        f"Response from '{url}' exceeds "
                        f"{self._config.max_response_size_bytes} bytes"
                    )

            content_type = response.headers.get("content-type")
            if content_type is not None:
                content_type = content_type.partition(";")[0].strip().lower()
            return DownloadedResponse(
                requested_url=_HTTP_URL_ADAPTER.validate_python(url),
                final_url=_HTTP_URL_ADAPTER.validate_python(str(response.url)),
                status_code=response.status_code,
                content_type=content_type,
                content=bytes(content),
            )

    def _validate_content_length(self, response: httpx.Response, url: str) -> None:
        raw_length = response.headers.get("content-length")
        if raw_length is None:
            return
        try:
            content_length = int(raw_length)
        except ValueError:
            logger.warning("invalid_content_length", url=url, value=raw_length)
            return
        if content_length > self._config.max_response_size_bytes:
            raise ResponseTooLargeError(
                f"Response from '{url}' declares {content_length} bytes; limit is "
                f"{self._config.max_response_size_bytes}"
            )


class HttpFetcher:
    """Collect a web source and optionally its same-host images."""

    def __init__(self, downloader: HttpDownloader, config: CollectionConfig) -> None:
        self._downloader = downloader
        self._config = config

    def collect(self, source: Source) -> FetchResult:
        """Fetch the source and return a result suitable for raw storage."""
        if source.adapter not in _WEB_ADAPTERS:
            raise ValueError(f"HttpFetcher cannot collect adapter '{source.adapter}'")
        if source.url is None:
            raise ValueError(f"Source '{source.id}' has no URL")

        requested_url = str(source.url)
        try:
            response = self._downloader.download(requested_url)
            assets = self._collect_images(response) if self._should_collect_images(response) else ()
            return FetchResult(
                source_id=source.id,
                requested_url=response.requested_url,
                final_url=response.final_url,
                status_code=response.status_code,
                content_type=response.content_type,
                content=response.content,
                content_hash=sha256_bytes(response.content),
                assets=assets,
            )
        except (CollectionError, httpx.HTTPError) as exc:
            logger.warning("source_collection_failed", source_id=source.id, error=str(exc))
            return FetchResult(
                source_id=source.id,
                requested_url=source.url,
                error=str(exc),
            )

    def _should_collect_images(self, response: DownloadedResponse) -> bool:
        return (
            self._config.download_images
            and self._config.max_images_per_page > 0
            and response.content_type in {"text/html", "application/xhtml+xml"}
        )

    def _collect_images(self, page: DownloadedResponse) -> tuple[Asset, ...]:
        soup = BeautifulSoup(page.content, "html.parser")
        page_url = str(page.final_url)
        page_host = urlparse(page_url).hostname
        assets: list[Asset] = []
        seen_urls: set[str] = set()

        for image in soup.find_all("img", src=True):
            image_url = urljoin(page_url, str(image["src"]))
            parsed = urlparse(image_url)
            if (
                parsed.scheme not in {"http", "https"}
                or parsed.hostname != page_host
                or image_url in seen_urls
            ):
                continue
            seen_urls.add(image_url)
            try:
                downloaded = self._downloader.download(image_url)
                assets.append(
                    Asset(
                        id=sha256_bytes(image_url.encode())[:16],
                        asset_type=AssetType.IMAGE,
                        path=Path("assets/images") / _image_filename(downloaded),
                        source_url=downloaded.final_url,
                        media_type=downloaded.content_type,
                        content_hash=sha256_bytes(downloaded.content),
                        size_bytes=len(downloaded.content),
                        alt_text=(str(image.get("alt")) if image.get("alt") is not None else None),
                        content=downloaded.content,
                    )
                )
            except (CollectionError, httpx.HTTPError) as exc:
                logger.warning("image_collection_failed", url=image_url, error=str(exc))

            if len(assets) >= self._config.max_images_per_page:
                break
        return tuple(assets)


def _image_filename(response: DownloadedResponse) -> str:
    """Create a deterministic, filesystem-safe image filename."""
    final_url = str(response.final_url)
    basename = unquote(Path(urlparse(final_url).path).name)
    safe_basename = _SAFE_FILENAME.sub("-", basename).strip(".-")
    suffix = Path(safe_basename).suffix
    if not suffix:
        suffix = mimetypes.guess_extension(response.content_type or "") or ".bin"
        safe_basename = f"image{suffix}"
    stem = Path(safe_basename).stem[:80] or "image"
    digest_prefix = sha256_bytes(final_url.encode())[:12]
    return f"{digest_prefix}-{stem}{suffix.lower()}"
