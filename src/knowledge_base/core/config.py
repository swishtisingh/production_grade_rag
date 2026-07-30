"""Load and validate knowledge base configuration and source registries."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from knowledge_base.core.exceptions import (
    ConfigurationFileNotFoundError,
    ConfigurationParseError,
    ConfigurationValidationError,
)
from knowledge_base.core.models import Source

DEFAULT_CONFIG_PATH = Path("configs/knowledge_base.yaml")


class PathsConfig(BaseModel):
    """Filesystem locations used by the KB builder."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    registry: Path
    pillars: Path
    raw: Path
    processed: Path
    decision_guides: Path


class CollectionConfig(BaseModel):
    """Network collection behavior."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user_agent: str = Field(min_length=1)
    request_timeout_seconds: float = Field(gt=0)
    max_retries: int = Field(ge=0)
    rate_limit_requests_per_second: float = Field(gt=0)
    download_images: bool = True
    max_response_size_bytes: int = Field(default=52_428_800, gt=0)
    max_images_per_page: int = Field(default=50, ge=0)


class NormalizationConfig(BaseModel):
    """Document normalization behavior."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    output_format: Literal["markdown"] = "markdown"
    extract_images: bool = True
    run_ocr: bool = True
    generate_captions: bool = True


class VersioningConfig(BaseModel):
    """Incremental corpus-versioning behavior."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hash_algorithm: Literal["sha256"] = "sha256"
    skip_unchanged: bool = True


class KnowledgeBaseConfig(BaseModel):
    """Complete validated KB builder configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    project_root: Path
    paths: PathsConfig
    collection: CollectionConfig
    normalization: NormalizationConfig
    versioning: VersioningConfig


class Pillar(BaseModel):
    """A corpus taxonomy entry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1)


class SourceRegistry(BaseModel):
    """Validated pillars and sources available to the builder."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sources: tuple[Source, ...]
    pillars: tuple[Pillar, ...]

    @model_validator(mode="after")
    def validate_references(self) -> SourceRegistry:
        """Reject duplicate IDs and sources assigned to unknown pillars."""
        source_ids = [source.id for source in self.sources]
        duplicate_sources = _duplicates(source_ids)
        if duplicate_sources:
            raise ValueError(f"duplicate source ids: {', '.join(duplicate_sources)}")

        pillar_ids = [pillar.id for pillar in self.pillars]
        duplicate_pillars = _duplicates(pillar_ids)
        if duplicate_pillars:
            raise ValueError(f"duplicate pillar ids: {', '.join(duplicate_pillars)}")

        known_pillars = set(pillar_ids)
        unknown_pillars = sorted({source.pillar for source in self.sources} - known_pillars)
        if unknown_pillars:
            raise ValueError(f"unknown pillar ids: {', '.join(unknown_pillars)}")
        return self

    @property
    def enabled_sources(self) -> tuple[Source, ...]:
        """Return enabled sources in stable priority/id order."""
        return tuple(
            sorted(
                (source for source in self.sources if source.enabled),
                key=lambda source: (source.priority, source.id),
            )
        )


def load_knowledge_base_config(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    project_root: Path | None = None,
) -> KnowledgeBaseConfig:
    """Load the main YAML config and resolve paths against the project root."""
    resolved_config_path = config_path.expanduser().resolve()
    resolved_root = (
        project_root.expanduser().resolve()
        if project_root is not None
        else resolved_config_path.parent.parent
    )
    raw_config = _read_yaml_mapping(resolved_config_path)
    raw_config["project_root"] = resolved_root

    try:
        config = KnowledgeBaseConfig.model_validate(raw_config)
    except ValidationError as exc:
        raise ConfigurationValidationError(
            f"Invalid knowledge base config '{resolved_config_path}': {exc}"
        ) from exc

    resolved_paths = config.paths.model_copy(
        update={
            field: _resolve_path(getattr(config.paths, field), resolved_root)
            for field in PathsConfig.model_fields
        }
    )
    return config.model_copy(update={"paths": resolved_paths})


def load_source_registry(config: KnowledgeBaseConfig) -> SourceRegistry:
    """Load and validate source and pillar registry YAML files."""
    source_data = _read_yaml_mapping(config.paths.registry)
    pillar_data = _read_yaml_mapping(config.paths.pillars)

    try:
        registry = SourceRegistry.model_validate(
            {
                "sources": source_data.get("sources", []),
                "pillars": pillar_data.get("pillars", []),
            }
        )
    except ValidationError as exc:
        raise ConfigurationValidationError(
            "Invalid knowledge base source registry: "
            f"sources='{config.paths.registry}', pillars='{config.paths.pillars}': {exc}"
        ) from exc

    resolved_sources = tuple(
        source.model_copy(update={"path": _resolve_path(source.path, config.project_root)})
        if source.path is not None
        else source
        for source in registry.sources
    )
    return registry.model_copy(update={"sources": resolved_sources})


def load_settings(
    config_path: Path = DEFAULT_CONFIG_PATH,
    *,
    project_root: Path | None = None,
) -> tuple[KnowledgeBaseConfig, SourceRegistry]:
    """Load the complete KB configuration and source registry."""
    config = load_knowledge_base_config(config_path, project_root=project_root)
    return config, load_source_registry(config)


def _read_yaml_mapping(path: Path) -> dict[str, Any]:
    """Read a YAML file whose root value must be a mapping."""
    if not path.is_file():
        raise ConfigurationFileNotFoundError(
            f"Required configuration file does not exist: '{path}'"
        )
    try:
        with path.open(encoding="utf-8") as file:
            loaded: object = yaml.safe_load(file)
    except yaml.YAMLError as exc:
        raise ConfigurationParseError(f"Unable to parse YAML file '{path}': {exc}") from exc
    except OSError as exc:
        raise ConfigurationParseError(f"Unable to read config file '{path}': {exc}") from exc

    if not isinstance(loaded, Mapping):
        raise ConfigurationValidationError(
            f"YAML root must be a mapping in '{path}', got {type(loaded).__name__}"
        )
    return dict(cast(Mapping[str, Any], loaded))


def _resolve_path(path: Path, project_root: Path) -> Path:
    """Resolve a configured path without requiring it to exist yet."""
    expanded = path.expanduser()
    return expanded.resolve() if expanded.is_absolute() else (project_root / expanded).resolve()


def _duplicates(values: list[str]) -> list[str]:
    """Return sorted duplicate values."""
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return sorted(duplicates)
