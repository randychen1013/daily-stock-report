"""Run Django commands with explicit environment settings."""

import os
import sys
from django.core.management import execute_from_command_line


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "daily_stock_report.webapp.settings.dev")
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
