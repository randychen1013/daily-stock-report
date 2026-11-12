"""Pure report and destination-free projections for Gmail, LINE and Notion."""

from .report import Report, ReportError, build_report
from .formats import gmail_preview, line_batches, notion_batches

__all__ = ["Report", "ReportError", "build_report", "gmail_preview", "line_batches", "notion_batches"]
