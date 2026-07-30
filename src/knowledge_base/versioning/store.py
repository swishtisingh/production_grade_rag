"""Atomically persist raw artifacts and their collection manifests."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from knowledge_base.core.exceptions import StorageError
from knowledge_base.core.models import AdapterType, FetchResult, Source
from knowledge_base.versioning.manifest import RawManifest

MANIFEST_FILENAME = "manifest.json"


class RawArtifactStore:
    """Filesystem-backed store rooted at ``data/raw``."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def save(self, source: Source, result: FetchResult) -> RawManifest:
        """Persist a fetch result and return its manifest."""
        if source.id != result.source_id:
            raise StorageError(f"Source/result mismatch: '{source.id}' != '{result.source_id}'")

        source_dir = self._root / source.id
        try:
            source_dir.mkdir(parents=True, exist_ok=True)
            previous = self.load(source.id)
            artifact_path: Path | None = None
            changed = False

            if result.succeeded and result.content is not None:
                artifact_path = _artifact_path(source, result)
                absolute_artifact = source_dir / artifact_path
                unchanged = (
                    previous is not None
                    and previous.content_hash == result.content_hash
                    and absolute_artifact.is_file()
                )
                if not unchanged:
                    _atomic_write(absolute_artifact, result.content)
                    changed = True

                for asset in result.assets:
                    asset_path = _safe_child(source_dir, asset.path)
                    if not asset_path.is_file() or asset_path.read_bytes() != asset.content:
                        _atomic_write(asset_path, asset.content)
                        changed = True

            manifest = RawManifest.from_fetch(
                source,
                result,
                changed=changed,
                artifact_path=artifact_path,
            )
            manifest_bytes = (
                json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
            ).encode()
            _atomic_write(source_dir / MANIFEST_FILENAME, manifest_bytes)
            return manifest
        except StorageError:
            raise
        except OSError as exc:
            raise StorageError(
                f"Unable to persist source '{source.id}' under '{source_dir}': {exc}"
            ) from exc

    def load(self, source_id: str) -> RawManifest | None:
        """Load an existing manifest, returning ``None`` when absent."""
        path = self._root / source_id / MANIFEST_FILENAME
        if not path.is_file():
            return None
        try:
            raw: Any = json.loads(path.read_text(encoding="utf-8"))
            return RawManifest.model_validate(raw)
        except (OSError, json.JSONDecodeError, ValidationError) as exc:
            raise StorageError(f"Invalid raw manifest '{path}': {exc}") from exc


def _artifact_path(source: Source, result: FetchResult) -> Path:
    if source.adapter is AdapterType.PDF:
        return Path("document.pdf")
    if source.adapter is AdapterType.LLMS_TXT:
        return Path("document.txt")
    if source.adapter is AdapterType.SITEMAP:
        return Path("sitemap.xml")
    if source.adapter is AdapterType.LOCAL and source.path is not None:
        return Path(f"document{source.path.suffix or '.bin'}")
    if result.content_type == "text/markdown":
        return Path("document.md")
    if result.content_type in {"text/html", "application/xhtml+xml"}:
        return Path("document.html")
    return Path("document.bin")


def _safe_child(parent: Path, relative_path: Path) -> Path:
    if relative_path.is_absolute():
        raise StorageError(f"Asset path must be relative: '{relative_path}'")
    resolved = (parent / relative_path).resolve()
    try:
        resolved.relative_to(parent.resolve())
    except ValueError as exc:
        raise StorageError(f"Asset path escapes source directory: '{relative_path}'") from exc
    return resolved


def _atomic_write(path: Path, content: bytes) -> None:
    """Write through a temporary sibling, then atomically replace the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
