"""Serializable manifests describing persisted raw source artifacts."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from knowledge_base.core.models import AdapterType, Asset, FetchResult, Source


class ManifestAsset(BaseModel):
    """Metadata for one persisted linked asset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    path: Path
    source_url: AnyHttpUrl | None = None
    media_type: str | None = None
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    alt_text: str | None = None

    @classmethod
    def from_asset(cls, asset: Asset) -> ManifestAsset:
        """Create manifest metadata without embedding binary content."""
        return cls(
            id=asset.id,
            path=asset.path,
            source_url=asset.source_url,
            media_type=asset.media_type,
            content_hash=asset.content_hash,
            size_bytes=asset.size_bytes,
            alt_text=asset.alt_text,
        )


class RawManifest(BaseModel):
    """Latest collection state for one registered source."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    source_id: str
    title: str
    pillar: str
    adapter: AdapterType
    source_url: AnyHttpUrl | None = None
    source_path: Path | None = None
    status: Literal["success", "failed"]
    changed: bool
    requested_url: AnyHttpUrl | None = None
    final_url: AnyHttpUrl | None = None
    status_code: int | None = None
    content_type: str | None = None
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    artifact_path: Path | None = None
    size_bytes: int | None = Field(default=None, ge=0)
    assets: tuple[ManifestAsset, ...] = ()
    fetched_at: datetime
    saved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    error: str | None = None

    @classmethod
    def from_fetch(
        cls,
        source: Source,
        result: FetchResult,
        *,
        changed: bool,
        artifact_path: Path | None,
    ) -> RawManifest:
        """Build a manifest from a source and its collection result."""
        return cls(
            source_id=source.id,
            title=source.title,
            pillar=source.pillar,
            adapter=source.adapter,
            source_url=source.url,
            source_path=source.path,
            status="success" if result.succeeded else "failed",
            changed=changed,
            requested_url=result.requested_url,
            final_url=result.final_url,
            status_code=result.status_code,
            content_type=result.content_type,
            content_hash=result.content_hash,
            artifact_path=artifact_path,
            size_bytes=len(result.content) if result.content is not None else None,
            assets=tuple(ManifestAsset.from_asset(asset) for asset in result.assets),
            fetched_at=result.fetched_at,
            error=result.error,
        )
