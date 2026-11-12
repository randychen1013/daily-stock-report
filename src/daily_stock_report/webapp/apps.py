from django.apps import AppConfig


class WebAppConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "daily_stock_report.webapp"
    label = "stock_web"
