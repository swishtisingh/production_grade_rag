"""Validated domain models shared by knowledge base builder stages."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator


class AdapterType(StrEnum):
    """Supported methods for discovering or collecting a source."""

    PDF = "pdf"
    HTTP = "http"
    LLMS_TXT = "llms_txt"
    SITEMAP = "sitemap"
    GITHUB = "github"
    LOCAL = "local"


class DocumentType(StrEnum):
    """Supported source-document categories."""

    PAPER = "paper"
    OFFICIAL_DOCS = "official-docs"
    BLOG = "blog"
    DECISION_GUIDE = "decision-guide"


class AssetType(StrEnum):
    """Kinds of binary assets associated with a document."""

    DOCUMENT = "document"
    IMAGE = "image"
    STYLESHEET = "stylesheet"
    OTHER = "other"


class Source(BaseModel):
    """A validated source entry from ``data/registry/sources.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1)
    pillar: str = Field(pattern=r"^\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
    adapter: AdapterType
    doc_type: DocumentType
    priority: int = Field(default=1, ge=1)
    enabled: bool = True
    multimodal: bool = False
    url: AnyHttpUrl | None = None
    path: Path | None = None
    license: str | None = None
    discover_from: AnyHttpUrl | None = None
    include_url_contains: tuple[str, ...] = ()
    notes: str | None = None

    @model_validator(mode="after")
    def validate_location(self) -> Source:
        """Require exactly the location appropriate for the adapter."""
        if self.adapter is AdapterType.LOCAL:
            if self.path is None:
                raise ValueError("a local source requires 'path'")
            if self.url is not None:
                raise ValueError("a local source cannot define 'url'")
        else:
            if self.url is None:
                raise ValueError(f"adapter '{self.adapter}' requires 'url'")
            if self.path is not None:
                raise ValueError(f"adapter '{self.adapter}' cannot define 'path'")
        return self


class Asset(BaseModel):
    """A downloaded document or linked binary asset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    asset_type: AssetType
    path: Path
    source_url: AnyHttpUrl | None = None
    media_type: str | None = None
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    alt_text: str | None = None
    content: bytes = Field(repr=False)

    @model_validator(mode="after")
    def validate_content_metadata(self) -> Asset:
        """Ensure asset metadata describes the attached content."""
        from knowledge_base.core.hashing import sha256_bytes

        if self.size_bytes != len(self.content):
            raise ValueError("'size_bytes' must match the asset content length")
        if self.content_hash != sha256_bytes(self.content):
            raise ValueError("'content_hash' must match the asset content")
        return self


class FetchResult(BaseModel):
    """Result returned by a collector for one source."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(min_length=1)
    requested_url: AnyHttpUrl | None = None
    final_url: AnyHttpUrl | None = None
    status_code: int | None = Field(default=None, ge=100, le=599)
    content_type: str | None = None
    content: bytes | None = None
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    assets: tuple[Asset, ...] = ()
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    error: str | None = None

    @model_validator(mode="after")
    def validate_outcome(self) -> FetchResult:
        """Prevent ambiguous success/failure results."""
        if self.error is not None and self.content is not None:
            raise ValueError("a failed fetch cannot contain response content")
        if self.content is not None and self.content_hash is None:
            raise ValueError("'content_hash' is required when content is present")
        if self.content_hash is not None and self.content is None:
            raise ValueError("'content' is required when content_hash is present")
        return self

    @property
    def succeeded(self) -> bool:
        """Return whether collection completed without an error."""
        return self.error is None and (self.status_code is None or 200 <= self.status_code < 300)
