"""Content hashing helpers for incremental versioning."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO

from knowledge_base.core.exceptions import HashingError

DEFAULT_CHUNK_SIZE = 1024 * 1024


def sha256_bytes(content: bytes) -> str:
    """Return the SHA-256 hex digest for in-memory content."""
    return hashlib.sha256(content).hexdigest()


def sha256_chunks(chunks: Iterable[bytes]) -> str:
    """Return the SHA-256 digest for a stream of byte chunks."""
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(chunk)
    return digest.hexdigest()


def sha256_stream(stream: BinaryIO, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Hash a binary stream without loading it entirely into memory."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")

    def read_chunks() -> Iterable[bytes]:
        while chunk := stream.read(chunk_size):
            yield chunk

    return sha256_chunks(read_chunks())


def sha256_file(path: Path, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Hash a file efficiently and provide a domain-specific read error."""
    try:
        with path.open("rb") as stream:
            return sha256_stream(stream, chunk_size)
    except OSError as exc:
        raise HashingError(f"Unable to hash file '{path}': {exc}") from exc
