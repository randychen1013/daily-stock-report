from django.contrib.auth import views as auth_views
from django.urls import path
from . import chart_views, views, run_views, report_views, api_views, api_write_views

urlpatterns = [
    path("api/v1/strategy-previews/", api_write_views.preview_create, name="api-preview-create"),
    path("api/v1/strategies/<str:strategy_id>/previews/", api_write_views.strategy_preview, name="api-strategy-preview"),
    path("api/v1/previews/<str:preview_id>/", api_write_views.preview_detail, name="api-preview"),
    path("api/v1/previews/<str:preview_id>/confirm/", api_write_views.preview_confirm, name="api-preview-confirm"),
    path("api/v1/strategies/<str:strategy_id>/run/", api_write_views.strategy_run, name="api-strategy-run"),
    path("api/v1/session/", api_views.session, name="api-session"),
    path("api/v1/strategies/", api_views.strategies, name="api-strategies"),
    path("api/v1/strategies/<str:strategy_id>/", api_views.strategy_detail, name="api-strategy"),
    path("api/v1/strategies/<str:strategy_id>/runs/", api_views.strategy_runs, name="api-strategy-runs"),
    path("api/v1/runs/<str:run_id>/", api_views.run_detail, name="api-run"),
    path("api/v1/runs/<str:run_id>/report/", api_views.run_report, name="api-run-report"),
    path("login/", auth_views.LoginView.as_view(template_name="webapp/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password/change/", auth_views.PasswordChangeView.as_view(template_name="webapp/password_change.html"), name="password_change"),
    path("password/changed/", auth_views.PasswordChangeDoneView.as_view(template_name="webapp/password_changed.html"), name="password_change_done"),
    path("", views.strategy_list, name="strategy-list"),
    path("charts/<str:market>/", chart_views.chart_view, name="chart-view"),
    path("charts/<str:market>/data/", chart_views.chart_data, name="chart-data"),
    path("strategies/new/", views.strategy_edit, name="strategy-new"),
    path("strategies/<uuid:strategy_id>/", views.strategy_detail, name="strategy-detail"),
    path("strategies/<uuid:strategy_id>/edit/", views.strategy_edit, name="strategy-edit"),
    path("strategies/<uuid:strategy_id>/run/", run_views.strategy_run, name="strategy-run"),
    path("strategies/<uuid:strategy_id>/runs/", run_views.strategy_runs, name="strategy-runs"),
    path("runs/<uuid:run_id>/notifications/", report_views.run_notifications, name="run-notifications"),
    path("runs/<uuid:run_id>/", run_views.run_detail, name="run-detail"),
    path("previews/<uuid:preview_id>/", views.preview_detail, name="preview-detail"),
    path("previews/<uuid:preview_id>/confirm/", views.preview_confirm, name="preview-confirm"),
]
