from pathlib import Path

import pytest
from pydantic import ValidationError

from knowledge_base.core.hashing import sha256_bytes
from knowledge_base.core.models import AdapterType, DocumentType, FetchResult, Source


def test_remote_source_requires_url() -> None:
    with pytest.raises(ValidationError, match="requires 'url'"):
        Source(
            id="missing-url",
            title="Missing URL",
            pillar="03-rag",
            adapter=AdapterType.HTTP,
            doc_type=DocumentType.OFFICIAL_DOCS,
        )


def test_local_source_requires_path() -> None:
    source = Source(
        id="local-guide",
        title="Local guide",
        pillar="21-decision-guides",
        adapter=AdapterType.LOCAL,
        doc_type=DocumentType.DECISION_GUIDE,
        path=Path("guide.md"),
    )

    assert source.path == Path("guide.md")
    assert source.url is None


def test_fetch_result_with_content_requires_matching_hash_field() -> None:
    content = b"knowledge"
    result = FetchResult(
        source_id="example",
        status_code=200,
        content=content,
        content_hash=sha256_bytes(content),
    )

    assert result.succeeded

    with pytest.raises(ValidationError, match="'content_hash' is required"):
        FetchResult(source_id="example", content=content)
