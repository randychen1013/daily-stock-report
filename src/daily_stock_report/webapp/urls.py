from django.contrib.auth import views as auth_views
from django.urls import path, re_path

from . import api_screener_views, api_watchlist_views, chart_views, mcp_views, momentum_views, screener_views

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="webapp/login.html"), name="login"),
    path("healthz/", screener_views.healthz, name="healthz"),
    re_path(r"^mcp/?$", mcp_views.mcp_endpoint, name="mcp-endpoint"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password/change/", auth_views.PasswordChangeView.as_view(template_name="webapp/password_change.html"), name="password_change"),
    path("password/changed/", auth_views.PasswordChangeDoneView.as_view(template_name="webapp/password_changed.html"), name="password_change_done"),
    path("", screener_views.home_redirect, name="home"),
    path("momentum/", momentum_views.momentum_view, name="momentum"),
    path("screener/", screener_views.screener_view, name="screener"),
    path("screener/version/", screener_views.screener_version, name="screener-version"),
    path("screener/data/", screener_views.screener_data, name="screener-data"),
    path("screener/contraction/", screener_views.screener_contraction, name="screener-contraction"),
    path("screener/lows/", screener_views.screener_lows, name="screener-lows"),
    path("screener/rs-compare/", screener_views.screener_rs_compare, name="screener-rs-compare"),
    path("api/v1/screener/presets/", api_screener_views.screener_presets, name="api-screener-presets"),
    path("api/v1/screener/presets/<uuid:preset_id>/", api_screener_views.screener_preset_detail, name="api-screener-preset-detail"),
    path("api/v1/watchlists/", api_watchlist_views.watchlists, name="api-watchlists"),
    path("api/v1/watchlists/csv/", api_watchlist_views.watchlists_csv, name="api-watchlists-csv"),
    path("api/v1/watchlists/<uuid:watchlist_id>/", api_watchlist_views.watchlist_detail, name="api-watchlist-detail"),
    path("api/v1/watchlists/<uuid:watchlist_id>/csv/", api_watchlist_views.watchlist_detail_csv, name="api-watchlist-detail-csv"),
    path("api/v1/watchlists/<uuid:watchlist_id>/items/", api_watchlist_views.watchlist_items, name="api-watchlist-items"),
    path("api/v1/watchlists/<uuid:watchlist_id>/items/<str:symbol>/", api_watchlist_views.watchlist_item_detail, name="api-watchlist-item-detail"),
    path("watchlists/", screener_views.watchlist_manager_view, name="watchlists"),
    path("sectors/", screener_views.sector_statistics, name="sector-statistics"),
    path("charts/<str:market>/", chart_views.chart_view, name="chart-view"),
    path("charts/<str:market>/data/", chart_views.chart_data, name="chart-data"),
]
