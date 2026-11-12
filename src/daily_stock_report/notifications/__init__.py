"""Pure report and destination-free projections for Gmail, LINE and Notion."""

from .report import Report, ReportError, ReportSection, ReportStock, build_report
from .notion_page import notion_daily_page_plan
from .formats import gmail_preview, line_batches, notion_batches
from .policy import PolicyError, Readiness, RetryPlan, assess_delivery, retry_plan

__all__ = ["Report", "ReportError", "build_report", "gmail_preview", "line_batches", "notion_batches",
           "PolicyError", "Readiness", "RetryPlan", "assess_delivery", "retry_plan",
           "ReportSection", "ReportStock", "notion_daily_page_plan"]
