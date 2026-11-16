import hashlib
from importlib.metadata import version
from pathlib import Path
from django.conf import settings

_STATIC_WEBAPP_DIR = Path(__file__).resolve().parent / "static" / "webapp"


def _asset_version() -> str:
    digest = hashlib.sha256()
    if _STATIC_WEBAPP_DIR.is_dir():
        for path in sorted(_STATIC_WEBAPP_DIR.iterdir()):
            if path.is_file() and not path.is_symlink():
                digest.update(path.name.encode("utf-8"))
                digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def application_context(request):
    return {
        "environment_label": {"development": "本機開發", "test": "自動測試", "staging": "測試環境", "production": "正式環境"}.get(settings.DEPLOYMENT_ENVIRONMENT, "未指定環境"),
        "source_label": {
            "demo": "合成示範資料 · 非真實行情",
            "finmind-local": "本機研究樣本 · 非正式行情",
            "verification-daily": "本機每日驗證快照 · 股本事件還原價",
        }.get(settings.STOCK_REPORT_SOURCE, "資料來源尚未就緒"),
        "application_version": version("daily-stock-report"), "build_ref": settings.APP_BUILD_REF,
        "asset_version": _asset_version(),
    }
