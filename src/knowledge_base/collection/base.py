"""Collector protocol shared by source-specific implementations."""

from typing import Protocol

from knowledge_base.core.models import FetchResult, Source


class Collector(Protocol):
    """Collect one configured source without persisting it."""

    def collect(self, source: Source) -> FetchResult:
        """Fetch the source and return its bytes and metadata."""
        ...
