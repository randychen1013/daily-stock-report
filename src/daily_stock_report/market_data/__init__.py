"""Bounded local market-data acquisition and normalization adapters."""

from .fetch import DataSourceError, fetch_sample
from .importer import ResearchImport, build_research_snapshot

__all__ = ["DataSourceError", "ResearchImport", "fetch_sample", "build_research_snapshot"]
