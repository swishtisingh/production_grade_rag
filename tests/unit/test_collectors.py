import httpx

from knowledge_base.collection.http_fetcher import HttpDownloader, HttpFetcher
from knowledge_base.collection.pdf_fetcher import PdfFetcher
from knowledge_base.collection.rate_limiter import RateLimiter
from knowledge_base.core.config import CollectionConfig
from knowledge_base.core.models import AdapterType, DocumentType, Source


def _config(**overrides: object) -> CollectionConfig:
    values: dict[str, object] = {
        "user_agent": "test-agent",
        "request_timeout_seconds": 5,
        "max_retries": 0,
        "rate_limit_requests_per_second": 100,
        "download_images": True,
        "max_response_size_bytes": 10_000,
        "max_images_per_page": 5,
    }
    values.update(overrides)
    return CollectionConfig.model_validate(values)


def _limiter() -> RateLimiter:
    return RateLimiter(100, clock=lambda: 0.0, sleep=lambda _: None)


def test_http_fetcher_collects_same_host_images() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/guide":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=b'<html><img src="/diagram.png" alt="Flow"></html>',
                request=request,
            )
        return httpx.Response(
            200,
            headers={"content-type": "image/png"},
            content=b"PNG",
            request=request,
        )

    config = _config()
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        fetcher = HttpFetcher(HttpDownloader(client, config, _limiter()), config)
        result = fetcher.collect(
            Source(
                id="example-guide",
                title="Example",
                pillar="03-rag",
                url="https://example.com/guide",
                adapter=AdapterType.HTTP,
                doc_type=DocumentType.OFFICIAL_DOCS,
                multimodal=True,
            )
        )

    assert result.succeeded
    assert result.content_hash is not None
    assert len(result.assets) == 1
    assert result.assets[0].alt_text == "Flow"
    assert result.assets[0].content == b"PNG"


def test_pdf_fetcher_rejects_non_pdf_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=b"<html>Not a PDF</html>",
            request=request,
        )

    config = _config(download_images=False)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        fetcher = PdfFetcher(HttpDownloader(client, config, _limiter()))
        result = fetcher.collect(
            Source(
                id="example-paper",
                title="Example paper",
                pillar="16-research-papers",
                url="https://example.com/paper.pdf",
                adapter=AdapterType.PDF,
                doc_type=DocumentType.PAPER,
            )
        )

    assert not result.succeeded
    assert result.error is not None
    assert "did not return PDF" in result.error
