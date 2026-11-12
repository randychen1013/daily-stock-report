from django.contrib.auth import views as auth_views
from django.urls import path
from . import chart_views, views, run_views, report_views

urlpatterns = [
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
