import hashlib
import io
from pathlib import Path

import pytest

from knowledge_base.core.exceptions import HashingError
from knowledge_base.core.hashing import sha256_bytes, sha256_file, sha256_stream


def test_hash_helpers_return_same_digest(tmp_path: Path) -> None:
    content = b"production-grade-rag" * 100
    file_path = tmp_path / "document.bin"
    file_path.write_bytes(content)
    expected = hashlib.sha256(content).hexdigest()

    assert sha256_bytes(content) == expected
    assert sha256_stream(io.BytesIO(content), chunk_size=7) == expected
    assert sha256_file(file_path, chunk_size=11) == expected


def test_hash_file_wraps_read_errors(tmp_path: Path) -> None:
    missing_file = tmp_path / "missing.pdf"

    with pytest.raises(HashingError, match="Unable to hash file"):
        sha256_file(missing_file)
