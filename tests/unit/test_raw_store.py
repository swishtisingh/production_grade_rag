from pathlib import Path

from knowledge_base.core.hashing import sha256_bytes
from knowledge_base.core.models import AdapterType, DocumentType, FetchResult, Source
from knowledge_base.versioning.store import RawArtifactStore


def test_store_persists_content_and_skips_unchanged_rewrite(tmp_path: Path) -> None:
    source = Source(
        id="example-doc",
        title="Example",
        pillar="03-rag",
        url="https://example.com/docs",
        adapter=AdapterType.HTTP,
        doc_type=DocumentType.OFFICIAL_DOCS,
    )
    content = b"<html>RAG</html>"
    result = FetchResult(
        source_id=source.id,
        status_code=200,
        content_type="text/html",
        content=content,
        content_hash=sha256_bytes(content),
    )
    store = RawArtifactStore(tmp_path)

    first = store.save(source, result)
    second = store.save(source, result)

    assert first.changed
    assert not second.changed
    assert (tmp_path / source.id / "document.html").read_bytes() == content
    loaded = store.load(source.id)
    assert loaded is not None
    assert loaded.content_hash == result.content_hash
