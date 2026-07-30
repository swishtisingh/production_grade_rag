from pathlib import Path

import pytest

from knowledge_base.core.config import load_settings
from knowledge_base.core.exceptions import ConfigurationValidationError

CONFIG_YAML = """
paths:
  registry: data/registry/sources.yaml
  pillars: data/registry/pillars.yaml
  raw: data/raw
  processed: data/processed
  decision_guides: data/decision_guides
collection:
  user_agent: test-kb-builder
  request_timeout_seconds: 10
  max_retries: 2
  rate_limit_requests_per_second: 1.0
  download_images: true
normalization:
  output_format: markdown
  extract_images: true
  run_ocr: true
  generate_captions: true
versioning:
  hash_algorithm: sha256
  skip_unchanged: true
"""

PILLARS_YAML = """
pillars:
  - id: 03-rag
    name: RAG
  - id: 21-decision-guides
    name: Decision Guides
"""

SOURCES_YAML = """
sources:
  - id: rag-docs
    title: RAG Docs
    pillar: 03-rag
    url: https://example.com/rag
    adapter: http
    doc_type: official-docs
  - id: local-guide
    title: Local Guide
    pillar: 21-decision-guides
    path: data/decision_guides/local.md
    adapter: local
    doc_type: decision-guide
    priority: 2
"""


def _write_project(project_root: Path, sources_yaml: str = SOURCES_YAML) -> Path:
    config_dir = project_root / "configs"
    registry_dir = project_root / "data" / "registry"
    config_dir.mkdir(parents=True)
    registry_dir.mkdir(parents=True)
    config_path = config_dir / "knowledge_base.yaml"
    config_path.write_text(CONFIG_YAML, encoding="utf-8")
    (registry_dir / "pillars.yaml").write_text(PILLARS_YAML, encoding="utf-8")
    (registry_dir / "sources.yaml").write_text(sources_yaml, encoding="utf-8")
    return config_path


def test_load_settings_validates_and_resolves_paths(tmp_path: Path) -> None:
    config_path = _write_project(tmp_path)

    config, registry = load_settings(config_path)

    assert config.project_root == tmp_path.resolve()
    assert config.paths.raw == (tmp_path / "data" / "raw").resolve()
    assert [source.id for source in registry.enabled_sources] == [
        "rag-docs",
        "local-guide",
    ]
    assert (
        registry.sources[1].path == (tmp_path / "data" / "decision_guides" / "local.md").resolve()
    )


def test_load_settings_rejects_unknown_pillar(tmp_path: Path) -> None:
    sources = SOURCES_YAML.replace("pillar: 03-rag", "pillar: 99-unknown", 1)
    config_path = _write_project(tmp_path, sources)

    with pytest.raises(ConfigurationValidationError, match="unknown pillar ids"):
        load_settings(config_path)
